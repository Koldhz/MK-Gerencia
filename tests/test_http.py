import http.client
import json
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch
import server

class HTTPBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
        cls.port=cls.http.server_address[1]
        cls.previous_port=server.PORT
        server.PORT=cls.port
        cls.thread=threading.Thread(target=cls.http.serve_forever,daemon=True)
        cls.thread.start()
    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown();cls.http.server_close();cls.thread.join()
        server.PORT=cls.previous_port
    def request(self,path='/',method='GET',body=None,headers=None):
        conn=http.client.HTTPConnection('127.0.0.1',self.port,timeout=3)
        conn.request(method,path,body=body,headers=headers or {})
        response=conn.getresponse()
        result=response.status,dict(response.getheaders()),response.read()
        conn.close()
        return result
    def origin(self):return {'Origin':f'http://127.0.0.1:{self.port}','Content-Type':'application/json'}
    def test_static_assets(self):
        for path in ['/', '/features.js','/mk-logo.png']:
            status,headers,_=self.request(path)
            self.assertEqual(status,200)
            self.assertEqual(headers['Cache-Control'],'no-store')
            self.assertIn("frame-ancestors 'none'",headers['Content-Security-Policy'])
    def test_host_rebinding_denied(self):
        self.assertEqual(self.request(headers={'Host':'attacker.invalid'})[0],403)
    def test_traversal_not_served(self):
        self.assertEqual(self.request('/../server.py')[0],404)
    def test_cross_origin_denied_before_router_query(self):
        with patch('server.test_connection') as query:
            result=self.request('/api/connection/test','POST','{}',{'Origin':'https://attacker.invalid'})
            self.assertEqual(result[0],403);query.assert_not_called()
    def test_missing_origin_denied(self):
        self.assertEqual(self.request('/api/connection/test','POST','{}')[0],403)
    def test_refresh_without_session(self):
        self.assertEqual(self.request('/api/connection/refresh','POST','{}',self.origin())[0],401)
    def test_large_body_rejected(self):
        self.assertEqual(self.request('/api/connection/test','POST','x'*4096,self.origin())[0],400)
    def test_session_cookie_and_disconnect(self):
        synthetic={'host':'10.80.0.2','port':8729,'username':'demo','password':'synthetic-fixture'}
        with patch('server.test_connection',return_value={'ok':True,'sessions':[]}):
            status,headers,body=self.request('/api/connection/connect','POST',json.dumps(synthetic),self.origin())
        self.assertEqual(status,200)
        self.assertNotIn(b'synthetic-fixture',body)
        cookie=headers['Set-Cookie']
        self.assertIn('HttpOnly',cookie);self.assertIn('SameSite=Strict',cookie)
        auth={**self.origin(),'Cookie':cookie.split(';')[0]}
        self.assertEqual(self.request('/api/connection/refresh','POST','{}',auth)[0],200)
        self.assertEqual(self.request('/api/connection/disconnect','POST','{}',auth)[0],200)
        self.assertEqual(self.request('/api/connection/refresh','POST','{}',auth)[0],401)

if __name__=='__main__':unittest.main()
