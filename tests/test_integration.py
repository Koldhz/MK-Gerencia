"""Panel over the simulated RouterOS, including the real protocol over TLS. No external network."""
import base64
import ipaddress
import json
import os
import socket
import ssl
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from cryptography import x509
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
import backup
from accounts import Accounts
from panel import create_app
from router_actions import execute
from server import RouterAPI, RouterCommandError, collect_snapshot, encode_length, test_connection as connect_router
from simulator import FakeRouter

ORIGIN = 'https://10.80.0.1'
PASSWORD = 'Synthetic-Admin9!'
PHRASE = 'frase sintetica de backup'


class PanelIntegration(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.routers = {'10.80.0.2': FakeRouter(seed=1, clients=30), '10.80.0.3': FakeRouter(seed=2, clients=12, leases=5, network='100.65')}
        self.down = set()
        self.app, self.state = self.build('a')
        self.client = self.app.test_client()
        self.login(self.client)

    def build(self, name):
        config, state = self.root / name / 'config', self.root / name / 'state'
        config.mkdir(parents=True); state.mkdir()
        (config / 'credentials.key').write_bytes(Fernet.generate_key())
        (config / 'admin.json').write_text(json.dumps({'origin': ORIGIN}))
        accounts = Accounts(state / 'accounts.db'); accounts.bootstrap('synthetic'); accounts.change_password(1, 'mkgerencia', PASSWORD)
        return create_app(config, state, self.read, lambda c, op: execute(self.reach(c), op)), state

    def reach(self, credentials):
        if credentials['host'] in self.down: raise OSError('unreachable')
        return self.routers[credentials['host']]

    def read(self, credentials):
        router = self.reach(credentials)
        return collect_snapshot(router, router.command('/system/resource/print')[0], credentials.get('traffic_interface'))

    def post(self, path, data=None, client=None):
        return (client or self.client).post(path, base_url=ORIGIN, json=data or {}, headers={'Origin': ORIGIN})

    def get(self, path, client=None): return (client or self.client).get(path, base_url=ORIGIN)

    def login(self, client, username='admin', password=PASSWORD):
        self.assertEqual(self.post('/api/login', {'username': username, 'password': password}, client).status_code, 200)

    def connect(self, host, name, router='new'):
        result = self.post('/api/connection/test', {'host': host, 'username': 'mk', 'password': 'router-secret', 'router': router, 'router_name': name, 'router_site': 'POP ' + name})
        self.assertEqual(result.status_code, 200, result.text)
        result = self.post('/api/connection/connect', {'ticket': result.json['ticket']})
        self.assertEqual(result.status_code, 200, result.text)
        return result.json

    def refresh(self): return self.post('/api/connection/refresh', {'force': True})

    def technician(self):
        accounts = Accounts(self.state / 'accounts.db')
        accounts.manage(1, {'action': 'create', 'username': 'tech', 'password': PASSWORD, 'role': 'technician'})
        accounts.change_password(next(u['id'] for u in accounts.list() if u['username'] == 'tech'), PASSWORD, 'Different-Tech8!')
        client = self.app.test_client(); self.login(client, 'tech', 'Different-Tech8!')
        return client

    def test_two_routers_are_merged_and_actions_reach_only_the_right_one(self):
        self.connect('10.80.0.2', 'Centro'); data = self.connect('10.80.0.3', 'Bairro')
        self.assertEqual([r['name'] for r in data['routers']], ['Centro', 'Bairro'])
        self.assertEqual(len(data['clients']), 42)
        self.assertNotIn('sessions', data)
        self.assertEqual({p.name for p in self.state.glob('router*.enc')}, {'router.enc', 'router-2.enc'})
        target = next(c for c in data['clients'] if c['router'] == 2 and c['login'] == 'cliente001')
        self.assertEqual(self.post('/api/router/action', {'action': 'client-plan', 'id': target['id'], 'profile': '500M'}).status_code, 200)
        plan = lambda host: next(s['profile'] for s in self.routers[host].tables['/ppp/secret'] if s['name'] == 'cliente001')
        self.assertEqual(plan('10.80.0.3'), '500M')
        create = {'action': 'client-create', 'name': 'novo', 'password': 'segredo-novo', 'profile': '100M'}
        self.assertEqual(self.post('/api/router/action', create).status_code, 400)
        self.assertEqual(self.post('/api/router/action', {**create, 'router': '1'}).status_code, 200)
        self.assertEqual(len(self.routers['10.80.0.3'].tables['/ppp/secret']), 12)
        self.assertEqual(self.post('/api/router/action', {**create, 'router': '9'}).status_code, 400)

    def test_one_unreachable_router_does_not_hide_the_other(self):
        self.connect('10.80.0.2', 'Centro'); self.connect('10.80.0.3', 'Bairro')
        self.down.add('10.80.0.3')
        import time
        later = time.monotonic() + 60
        with patch('panel.time.monotonic', side_effect=lambda: later): result = self.refresh()
        self.assertEqual(result.status_code, 200)
        self.assertEqual([bool(r['error']) for r in result.json['routers']], [False, True])
        self.assertTrue(any('Bairro' in w for w in result.json['warnings']))
        self.assertTrue(any(c['online'] for c in result.json['clients'] if c['router'] == 2))

    def test_audit_records_operations_without_passwords(self):
        data = self.connect('10.80.0.2', 'Centro')
        client = next(c for c in data['clients'] if c['login'] == 'cliente002')
        self.post('/api/router/action', {'action': 'client-create', 'name': 'novo', 'password': 'segredo-novo', 'profile': '100M'})
        self.post('/api/router/action', {'action': 'client-create', 'name': 'novo', 'password': 'segredo-novo', 'profile': '100M'})
        self.assertEqual(self.post('/api/client/password', {'id': client['id']}).json['password'], 'demo-002')
        self.down.add('10.80.0.2')
        self.assertEqual(self.post('/api/router/action', {'action': 'client-delete', 'id': client['id']}).status_code, 502)
        rows = self.get('/api/audit').json['rows']
        self.assertEqual([(r['action'], r['target'], r['result']) for r in rows[:4]],
                         [('client-delete', 'cliente002', 'não confirmado'), ('client-password', 'cliente002', 'ok'), ('client-create', 'novo', 'erro'), ('client-create', 'novo', 'ok')])
        raw = b''.join(p.read_bytes() for p in self.state.glob('operations.db*'))
        for secret in (b'segredo-novo', b'router-secret', b'demo-002'): self.assertNotIn(secret, raw)

    def test_technician_limits(self):
        data = self.connect('10.80.0.2', 'Centro'); tech = self.technician()
        for path in ('/api/audit', '/api/backup', '/api/operations/settings', '/api/reports/operacoes.csv'): self.assertEqual(self.get(path, tech).status_code, 403, path)
        for path in ('/api/routers/manage', '/api/monitor', '/api/backup/create', '/api/backup/restore'): self.assertEqual(self.post(path, client=tech).status_code, 403, path)
        self.assertEqual(self.post('/api/router/action', {'action': 'dhcp-reserve', 'id': data['dhcp']['leases'][0]['id']}, tech).status_code, 403)
        for path in ('/api/history', '/api/alerts', '/api/reports', '/api/monitoring'): self.assertEqual(self.get(path, tech).status_code, 200, path)
        client = next(c for c in data['clients'] if c['online'])
        self.assertEqual(self.post('/api/diagnostic', {'id': client['id']}, tech).json['logs'], [])
        anonymous = self.app.test_client()
        for path in ('/api/history', '/api/backup', '/api/audit'): self.assertEqual(self.get(path, anonymous).status_code, 401)

    def test_dhcp_reservation_flow_and_conflicts(self):
        data = self.connect('10.80.0.2', 'Centro'); lease = data['dhcp']['leases'][0]
        act = lambda **op: self.post('/api/router/action', op)
        edit = {'action': 'dhcp-update', 'id': lease['id'], 'comment': 'Impressora'}
        self.assertEqual(act(**edit, address='100.64.8.30').status_code, 400)
        self.assertEqual(act(action='dhcp-reserve', id=lease['id']).status_code, 200)
        for address in ('100.64.8.11', '100.64.8.1', '100.64.8.0', '100.64.8.255', '10.9.9.9', 'x;reboot'): self.assertEqual(act(**edit, address=address).status_code, 400, address)
        self.assertEqual(act(**edit, address='100.64.8.30').status_code, 200)
        create = {'action': 'dhcp-create', 'server': 'dhcp-escritorio', 'mac': '02-00-00-00-99-01', 'address': '100.64.8.31'}
        self.assertEqual(act(**{**create, 'mac': 'lixo'}).status_code, 400)
        self.assertEqual(act(**create).status_code, 200)
        self.assertEqual(act(**create).status_code, 400)
        self.assertEqual(act(action='dhcp-remove', id=lease['id']).status_code, 400)
        self.assertEqual(act(action='dhcp-remove', id=lease['id'], confirmed=True).status_code, 200)

    def test_diagnosis_pings_only_the_observed_address(self):
        data = self.connect('10.80.0.2', 'Centro'); router = self.routers['10.80.0.2']
        client = next(c for c in data['clients'] if c['online'])
        result = self.post('/api/diagnostic', {'id': client['id'], 'ping': True, 'address': '8.8.8.8'}).json
        self.assertEqual((result['ping']['received'], result['queue'], result['interface'][:5]), (3, '100M/100M', 'ether'))
        router.denied.add('/ping')
        self.assertFalse(self.post('/api/diagnostic', {'id': client['id'], 'ping': True}).json['ping']['available'])
        self.assertEqual(self.post('/api/diagnostic', {'id': 'r1:*FFFF'}).status_code, 404)

    def test_missing_dhcp_permission_is_reported_not_empty(self):
        self.routers['10.80.0.2'].denied.add('/ip/dhcp-server/lease/print')
        data = self.connect('10.80.0.2', 'Centro')
        self.assertFalse(data['dhcp']['available'])
        self.assertTrue(any('DHCP' in w for w in data['warnings']))

    def test_background_pass_collects_and_schedules_backup(self):
        self.connect('10.80.0.2', 'Centro')
        import time
        tick, now = self.app.extensions['mk']['tick'], time.time()
        self.assertEqual(self.post('/api/operations/settings', {'backup_hours': 24}).status_code, 400)
        self.post('/api/backup/passphrase', {'passphrase': PHRASE})
        self.assertEqual(self.post('/api/operations/settings', {'backup_hours': 24}).status_code, 200)
        before = self.app.extensions['mk']['operations'].routers()[0]['last_ok']
        later = time.monotonic() + 100
        with patch('panel.time.monotonic', side_effect=lambda: later): tick(now + 100)
        self.assertGreaterEqual(self.app.extensions['mk']['operations'].routers()[0]['last_ok'], before)
        self.assertEqual(len(list((self.state / 'backups').glob('mk-gerencia-*.mkb'))), 1)
        tick(now + 100)
        self.assertEqual(len(list((self.state / 'backups').glob('mk-gerencia-*.mkb'))), 1)

    def test_backup_restores_on_another_installation(self):
        self.connect('10.80.0.2', 'Centro'); self.connect('10.80.0.3', 'Bairro')
        self.post('/api/provider', {'name': 'Provedor de teste'})
        self.post('/api/backup/passphrase', {'passphrase': PHRASE})
        name = self.post('/api/backup/create').json['name']
        blob = self.get('/api/backup/file/' + name).data
        for secret in (b'router-secret', b'cliente001', b'scrypt:'): self.assertNotIn(secret, blob)
        self.app, self.state = self.build('b'); self.client = self.app.test_client(); self.login(self.client)
        for offset in range(0, len(blob), 15000):
            result = self.post('/api/backup/upload', {'offset': offset, 'data': base64.b64encode(blob[offset:offset + 15000]).decode(), 'last': offset + 15000 >= len(blob)})
            self.assertEqual(result.status_code, 200, result.text)
        name = result.json['name']
        self.assertEqual(self.post('/api/backup/check', {'name': name, 'passphrase': 'senha errada 123'}).status_code, 400)
        self.assertEqual(self.post('/api/backup/check', {'name': name, 'passphrase': PHRASE}).json['summary']['routers'], ['Bairro', 'Centro'])
        self.assertEqual(self.post('/api/backup/restore', {'name': name, 'passphrase': PHRASE}).status_code, 400)
        self.assertEqual(self.post('/api/backup/restore', {'name': name, 'passphrase': PHRASE, 'confirmation': 'RESTAURAR'}).status_code, 200)
        self.assertEqual(self.get('/api/me').status_code, 401)
        self.login(self.client)
        self.assertEqual(self.get('/api/provider').json['name'], 'Provedor de teste')
        self.assertEqual(len(self.refresh().json['clients']), 42)
        self.assertTrue(list((self.state / 'backups').glob('antes-da-restauracao-*.mkb')))

    def test_backup_paths_and_damaged_files_are_rejected(self):
        for name in ('../accounts.db', 'accounts.db', 'mk-gerencia-20260101T000000Z.mkb', None):
            self.assertEqual(self.post('/api/backup/delete', {'name': name}).status_code, 400)
        self.assertEqual(self.post('/api/backup/upload', {'offset': 10, 'data': 'AAAA'}).status_code, 400)
        payload = backup.collect(Accounts(self.state / 'accounts.db'), self.app.extensions['mk']['operations'], {})
        blob = backup.seal(payload, PHRASE, '0')
        backup.unseal(blob, PHRASE)
        for bad in (b'', b'{}\nx', blob[:-9] + b'AAAAAAAA=', blob.replace(b'"app": "0"', b'"app": "9"')):
            with self.assertRaises(ValueError): backup.unseal(bad, PHRASE)
        for broken in ({**payload, 'users': []}, {**payload, 'tables': {}}, {**payload, 'credentials': {'7': {}}}):
            with self.assertRaises(ValueError): backup.unseal(backup.seal(broken, PHRASE, '0'), PHRASE)

    def test_reports_neutralize_spreadsheet_formulas(self):
        self.routers['10.80.0.2'].tables['/ppp/secret'][0]['comment'] = '=HYPERLINK("http://evil.invalid")'
        self.connect('10.80.0.2', 'Centro')
        text = self.get('/api/reports/acessos.csv').text
        self.assertIn("'=HYPERLINK", text)
        for name in ('desconexoes', 'quedas', 'operacoes'): self.assertEqual(self.get(f'/api/reports/{name}.csv').status_code, 200)
        self.assertEqual(self.get('/api/reports/outro.csv').status_code, 404)

    def test_existing_single_router_installation_is_kept(self):
        self.connect('10.80.0.2', 'Centro')
        (self.state / 'operations.db').unlink()
        app = create_app(self.state.parent / 'config', self.state, self.read, None)
        self.assertEqual([(r['id'], r['name']) for r in app.extensions['mk']['operations'].routers()], [(1, 'MikroTik principal')])

    def test_plain_http_is_exclusive_to_the_demonstration(self):
        config = self.state.parent / 'config'
        for origin, demo in (('http://127.0.0.1:8087', False), ('http://10.0.0.1', True)):
            (config / 'admin.json').write_text(json.dumps({'origin': origin}))
            with self.assertRaises(ValueError): create_app(config, self.state, self.read, None, demo=demo)


class ProtocolOverTls(unittest.TestCase):
    """RouterAPI against a TLS socket that speaks the RouterOS API."""
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(); root = Path(cls.temp.name)
        key, name, now = ec.generate_private_key(ec.SECP256R1()), x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'teste')]), datetime.now(timezone.utc)
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1).not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=1))
                .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address('127.0.0.1'))]), False).add_extension(x509.BasicConstraints(True, None), True).sign(key, hashes.SHA256()))
        cls.ca = cert.public_bytes(serialization.Encoding.PEM).decode()
        (root / 'c.pem').write_text(cls.ca)
        (root / 'k.pem').write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        cls.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); cls.context.load_cert_chain(root / 'c.pem', root / 'k.pem')
        cls.router, cls.listener = FakeRouter(clients=300), socket.create_server(('127.0.0.1', 0))
        cls.port = cls.listener.getsockname()[1]
        threading.Thread(target=cls.serve, daemon=True).start()

    @classmethod
    def tearDownClass(cls): cls.listener.close(); cls.temp.cleanup()

    @classmethod
    def serve(cls):
        while True:
            try: raw, _ = cls.listener.accept()
            except OSError: return
            try:
                with cls.context.wrap_socket(raw, server_side=True) as sock:
                    api = RouterAPI(sock)
                    while True:
                        words = []
                        while word := api.word(): words.append(word)
                        try: rows, end = cls.router.command(*words), [['!done']]
                        except RouterCommandError: rows, end = [], [['!trap', '=message=x'], ['!done']]
                        sock.sendall(b''.join(b''.join(encode_length(len(w.encode())) + w.encode() for w in s) + b'\0' for s in [['!re', *(f'={k}={v}' for k, v in r.items())] for r in rows] + end))
            except (OSError, ValueError): pass

    def call(self, **options):
        with patch.dict(os.environ, {'MK_ALLOWED_TARGETS': f'127.0.0.1:{self.port}'}):
            return connect_router({'host': '127.0.0.1', 'port': self.port, 'username': 'u', 'password': 'p'}, **options)

    def test_full_collection_over_the_wire(self):
        snapshot = self.call(topology=True, ca_pem=self.ca, monitor_interface='ether1-uplink')
        self.assertEqual((len(snapshot['clients']), len(snapshot['interfaces']), snapshot['warnings']), (300, 4, []))
        self.assertTrue(snapshot['dhcp']['leases'] and snapshot['traffic']['rx_bps'])

    def test_untrusted_certificate_is_refused(self):
        with self.assertRaises(ssl.SSLError): self.call(topology=True)

    def test_permission_error_keeps_the_connection_in_sync(self):
        self.router.denied.add('/log/print')
        try: snapshot = self.call(topology=True, ca_pem=self.ca)
        finally: self.router.denied.clear()
        self.assertEqual((snapshot['logs'], len(snapshot['dhcp']['pools'])), ([], 2))


if __name__ == '__main__': unittest.main()
