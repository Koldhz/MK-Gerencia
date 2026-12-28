import copy
import json
import ssl
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from cryptography.fernet import Fernet
from accounts import Accounts, password_policy
from panel import create_app

ORIGIN = 'https://10.80.0.1'
PASSWORD = 'Synthetic-Admin9!'
SNAPSHOT = {'ok':True,'source':'routeros','clients':[],'plans':[],'logs':[{'message':'synthetic confidential log'}], 'warnings':[], 'resource':{}}


class PanelTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.config = root/'config'; self.config.mkdir()
        self.state = root/'state'; self.state.mkdir()
        self.key = Fernet.generate_key()
        (self.config/'credentials.key').write_bytes(self.key)
        (self.config/'admin.json').write_text(json.dumps({'origin':ORIGIN}))
        self.accounts = Accounts(self.state/'accounts.db')
        self.accounts.bootstrap('synthetic-activation')
        self.reader = Mock(side_effect=lambda _:copy.deepcopy(SNAPSHOT))
        self.writer = Mock(return_value={'ok':True})
        self.app = create_app(self.config,self.state,self.reader,self.writer)
        self.client = self.app.test_client()

    def post(self,path,data=None,client=None,origin=ORIGIN):
        return (client or self.client).post(path,base_url=ORIGIN,json=data or {},headers={'Origin':origin})

    def login(self,username='admin',password='mkgerencia',activation='synthetic-activation',client=None):
        return self.post('/api/login',{'username':username,'password':password,'activation':activation},client)

    def admin(self):
        self.accounts.change_password(1,'mkgerencia',PASSWORD)
        self.assertEqual(self.login(password=PASSWORD,activation='').status_code,200)

    def saved_router(self):
        result=self.post('/api/connection/test',{'host':'10.80.0.2','port':8729,'username':'synthetic','password':'fixture-secret'})
        self.assertEqual(result.status_code,200)
        return self.post('/api/connection/connect',{'ticket':result.json['ticket']})

    def technician(self):
        self.accounts.manage(1,{'action':'create','username':'tech','password':PASSWORD,'role':'technician'})
        user=next(u for u in self.accounts.list() if u['username']=='tech')
        self.accounts.change_password(user['id'],PASSWORD,'Different-Tech8!')
        client=self.app.test_client()
        self.assertEqual(self.login('tech','Different-Tech8!','',client).status_code,200)
        return client

    def test_anonymous_no_data(self):
        self.assertEqual(self.post('/api/connection/refresh').status_code,401)
        self.assertEqual(self.client.get('/',base_url=ORIGIN).status_code,302)
        self.reader.assert_not_called()

    def test_default_password_requires_activation(self):
        self.assertEqual(self.login(activation='').status_code,401)
        self.assertEqual(self.login().status_code,200)
        self.assertEqual(self.post('/api/connection/test').status_code,403)
        self.assertEqual(self.post('/api/users').status_code,403)

    def test_password_change_invalidates_cookie_and_bootstrap(self):
        response=self.login()
        self.assertIn('Secure',response.headers['Set-Cookie'])
        self.assertIn('HttpOnly',response.headers['Set-Cookie'])
        self.assertIn('SameSite=Strict',response.headers['Set-Cookie'])
        self.assertEqual(self.post('/api/password',{'old':'mkgerencia','new':PASSWORD}).status_code,200)
        self.assertEqual(self.post('/api/connection/refresh').status_code,401)
        self.assertEqual(self.login().status_code,401)
        self.assertEqual(self.login(password=PASSWORD,activation='').status_code,200)

    def test_weak_passwords_rejected(self):
        for password in ['short-A9!','alllowercase9!','ALLUPPERCASE9!','MissingSymbols99','MissingNumbers!','lowercase12345!']:
            with self.assertRaises(ValueError):password_policy(password)
        password_policy(PASSWORD)

    def test_cross_origin_host_and_content_type(self):
        self.admin()
        self.assertEqual(self.post('/api/connection/test',origin='https://evil.invalid').status_code,403)
        self.assertEqual(self.client.get('/api/me',base_url='https://evil.invalid').status_code,403)
        self.assertEqual(self.client.post('/api/logout',base_url=ORIGIN,data='{}',headers={'Origin':ORIGIN}).status_code,403)

    def test_save_requires_successful_test_and_single_use_ticket(self):
        self.admin()
        self.assertEqual(self.post('/api/connection/connect',{'ticket':'bad'}).status_code,400)
        result=self.post('/api/connection/test',{'host':'10.80.0.2','username':'u','password':'p'})
        ticket=result.json['ticket']
        self.assertEqual(self.post('/api/connection/connect',{'ticket':ticket}).status_code,200)
        self.assertEqual(self.post('/api/connection/connect',{'ticket':ticket}).status_code,400)

    def test_save_encrypted_and_restore_after_restart(self):
        self.admin(); self.assertEqual(self.saved_router().status_code,200)
        encrypted=(self.state/'router.enc').read_bytes()
        self.assertNotIn(b'fixture-secret',encrypted)
        self.assertEqual(json.loads(Fernet(self.key).decrypt(encrypted))['password'],'fixture-secret')
        app=create_app(self.config,self.state,self.reader,self.writer)
        client=app.test_client()
        self.login(password=PASSWORD,activation='',client=client)
        self.assertEqual(self.post('/api/connection/refresh',client=client).status_code,200)

    def test_tls_failure_does_not_create_ticket_or_save(self):
        self.admin();self.reader.side_effect=ssl.SSLError('private internal message')
        response=self.post('/api/connection/test',{'host':'10.80.0.2','password':'secret'})
        self.assertEqual(response.status_code,400)
        self.assertNotIn('private internal',response.text)
        self.assertNotIn('ticket',response.json)
        self.assertFalse((self.state/'router.enc').exists())

    def test_failed_replacement_preserves_previous_config(self):
        self.admin();self.saved_router();old=(self.state/'router.enc').read_bytes()
        result=self.post('/api/connection/test',{'host':'10.80.0.3','password':'new'})
        self.reader.side_effect=OSError()
        self.assertEqual(self.post('/api/connection/connect',{'ticket':result.json['ticket']}).status_code,502)
        self.assertEqual((self.state/'router.enc').read_bytes(),old)

    def test_private_key_upload_rejected(self):
        self.admin()
        self.assertEqual(self.post('/api/connection/test',{'ca_pem':'-----BEGIN PRIVATE KEY-----'}).status_code,400)
        self.reader.assert_not_called()

    def test_technician_denied_admin_routes_and_writes(self):
        self.admin(); self.saved_router();tech=self.technician()
        for route in ['/api/users','/api/settings']:
            self.assertEqual(tech.get(route,base_url=ORIGIN).status_code,403)
        for action in ['test','connect','disconnect']:
            self.assertEqual(self.post('/api/connection/'+action,client=tech).status_code,403)
        for action in ['client-update','client-delete','plan-create','plan-update','plan-delete']:
            self.assertEqual(self.post('/api/router/action',{'action':action},tech).status_code,403)
        self.writer.assert_not_called()

    def test_technician_has_no_log_data_but_can_create_and_change_client_plan(self):
        self.admin();self.saved_router();tech=self.technician()
        result=self.post('/api/connection/refresh',client=tech)
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.json['logs'],[])
        for action in ['client-create','client-plan']:
            self.assertEqual(self.post('/api/router/action',{'action':action},tech).status_code,200)
        self.assertEqual(self.writer.call_count,2)
        self.assertTrue(self.post('/api/connection/refresh').json['logs'])

    def test_account_disable_revokes_existing_sessions(self):
        self.admin();tech=self.technician()
        user=next(u for u in self.accounts.list() if u['username']=='tech')
        self.accounts.manage(1,{'action':'update','id':user['id'],'role':'technician','enabled':False})
        self.assertEqual(self.post('/api/connection/refresh',client=tech).status_code,401)

    def test_cannot_delete_self_or_last_admin(self):
        with self.assertRaises(ValueError):self.accounts.manage(1,{'action':'delete','id':1})
        with self.assertRaises(ValueError):self.accounts.manage(999,{'action':'delete','id':1})
        self.assertIsNotNone(self.accounts.get(1))

    def test_refresh_cache_and_remove(self):
        self.admin();self.saved_router();self.reader.reset_mock()
        self.post('/api/connection/refresh');self.post('/api/connection/refresh')
        self.reader.assert_not_called()
        self.assertEqual(self.post('/api/connection/disconnect').status_code,200)
        self.assertFalse((self.state/'router.enc').exists())
        self.assertEqual(self.post('/api/connection/refresh').status_code,404)

    def test_logout_revokes_session(self):
        self.admin();self.assertEqual(self.post('/api/logout').status_code,200)
        self.assertEqual(self.post('/api/connection/refresh').status_code,401)

    def test_login_throttled(self):
        for _ in range(5):self.assertEqual(self.login(password='invalid').status_code,401)
        self.assertEqual(self.login().status_code,429)

    def test_bootstrap_status_changes_after_password(self):
        self.assertTrue(self.client.get('/api/bootstrap-status',base_url=ORIGIN).json['activation_required'])
        self.admin()
        self.assertFalse(self.client.get('/api/bootstrap-status',base_url=ORIGIN).json['activation_required'])

    def test_provider_persists_and_technician_cannot_change_it(self):
        self.admin()
        self.assertEqual(self.post('/api/provider',{'name':'Provedor de teste'}).status_code,200)
        self.assertEqual(Accounts(self.state/'accounts.db').provider(),'Provedor de teste')
        tech=self.technician()
        self.assertEqual(tech.get('/api/provider',base_url=ORIGIN).json['name'],'Provedor de teste')
        self.assertEqual(self.post('/api/provider',{'name':'Alterado'},tech).status_code,403)
        self.assertEqual(self.post('/api/provider',{'name':''}).status_code,400)

    def test_password_read_is_admin_only_uncached_and_not_generic_action(self):
        self.admin();self.saved_router();tech=self.technician()
        self.writer.return_value={'ok':True,'password':'Synthetic PPP secret'}
        self.assertEqual(self.post('/api/client/password',{'id':'*1'},tech).status_code,403)
        self.assertEqual(self.post('/api/router/action',{'action':'client-password','id':'*1'}).status_code,403)
        self.writer.assert_not_called()
        result=self.post('/api/client/password',{'id':'*1','action':'plan-delete'})
        self.assertEqual(result.json['password'],'Synthetic PPP secret')
        self.assertEqual(result.headers['Cache-Control'],'no-store')
        self.assertEqual(self.writer.call_args.args[1],{'action':'client-password','id':'*1'})
        self.assertNotIn('Synthetic PPP secret',self.post('/api/connection/refresh').text)
        self.assertNotIn(b'Synthetic PPP secret',(self.state/'accounts.db').read_bytes())

    def test_interface_selection_restricted_and_persistent(self):
        self.admin();self.saved_router();tech=self.technician()
        self.writer.return_value={'ok':True,'interfaces':[{'name':'ether1','type':'ether','running':True}]}
        self.assertEqual(tech.get('/api/interfaces',base_url=ORIGIN).status_code,403)
        self.assertEqual(self.post('/api/interfaces',{'name':'ether2'}).status_code,400)
        self.assertEqual(self.post('/api/interfaces',{'name':'ether1'}).status_code,200)
        self.assertEqual(Accounts(self.state/'accounts.db').traffic_interface(),'ether1')

    def test_force_refresh_respects_short_throttle(self):
        from unittest.mock import patch
        self.admin();self.saved_router();self.reader.reset_mock()
        self.post('/api/connection/refresh',{'force':True});self.reader.assert_not_called()
        import time
        with patch('panel.time.monotonic',return_value=time.monotonic()+4):
            self.post('/api/connection/refresh',{'force':True})
        self.reader.assert_called_once()

    def test_domain_host_subpath_and_origin_boundaries(self):
        (self.config/'admin.json').write_text(json.dumps({'origin':ORIGIN,'domain':'example.com'}))
        app=create_app(self.config,self.state,self.reader,self.writer);client=app.test_client()
        response=client.get('/login',base_url='https://example.com')
        self.assertIn('<base href="/mkgerencia/">',response.text)
        self.assertIn("base-uri 'self'",response.headers['Content-Security-Policy'])
        self.assertIn('<form method="post"',response.text)
        self.assertIn('<base href="/">',client.get('/login',base_url=ORIGIN).text)
        self.assertEqual(client.get('/',base_url='https://example.com').headers['Location'],'/mkgerencia/login')
        self.accounts.change_password(1,'mkgerencia',PASSWORD)
        response=client.post('/api/login',base_url='https://example.com',headers={'Origin':'https://example.com'},json={'username':'admin','password':PASSWORD})
        self.assertEqual(response.status_code,200)
        self.assertIn('Path=/mkgerencia',response.headers['Set-Cookie'])
        self.assertEqual(client.post('/api/login',base_url='https://example.com',headers={'Origin':ORIGIN},json={}).status_code,403)

    def test_domain_job_is_admin_only_and_requires_terms(self):
        self.admin();tech=self.technician()
        self.assertEqual(self.post('/api/domain',{'domain':'example.com','agree':True},tech).status_code,403)
        self.assertEqual(self.post('/api/domain',{'domain':'example.com'}).status_code,400)
        self.assertEqual(self.post('/api/domain',{'domain':'example.com;id','agree':True}).status_code,400)
        response=self.post('/api/domain',{'domain':'example.com','agree':True})
        self.assertEqual(response.status_code,200)
        self.assertEqual(json.loads((self.state/'domain-request.json').read_text()),{'domain':'example.com','agree':True})
        self.assertEqual(self.post('/api/domain',{'domain':'example.com','agree':True}).status_code,409)

    def test_technician_can_disconnect_but_still_cannot_read_password_or_delete(self):
        self.admin();self.saved_router();tech=self.technician()
        operation={'action':'client-disconnect','id':'*1','confirmed':True}
        self.assertEqual(self.post('/api/router/action',operation,tech).status_code,200)
        self.assertEqual(self.writer.call_args.args[1],operation)
        self.assertEqual(self.post('/api/client/password',{'id':'*1'},tech).status_code,403)
        self.assertEqual(self.post('/api/router/action',{'action':'client-delete','id':'*1'},tech).status_code,403)


if __name__=='__main__':unittest.main()
