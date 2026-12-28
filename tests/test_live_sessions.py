import unittest
from live_sessions import LiveSessions, SessionExpired

class LiveSessionTests(unittest.TestCase):
    def setUp(self):
        self.now=0
        self.store=LiveSessions(ttl=60, interval=20, clock=lambda:self.now)
        self.token,self.initial=self.store.start({'password':'synthetic-test-only'},{'ok':True,'sessions':[]})
    def test_token_not_credential(self):
        self.assertGreater(len(self.token),30)
        self.assertNotIn('password',self.initial)
    def test_throttle_without_query(self):
        self.assertEqual(self.store.refresh(self.token,lambda _:self.fail('unexpected query')),self.initial)
    def test_refresh_after_twenty_seconds(self):
        self.now=20
        result=self.store.refresh(self.token,lambda _: {'ok':True,'sessions':[{'login':'demo'}]})
        self.assertEqual(result['sessions'][0]['login'],'demo')
    def test_expiration_removes_credentials(self):
        self.now=60
        with self.assertRaises(SessionExpired):self.store.refresh(self.token,lambda _: {})
        self.assertNotIn(self.token,self.store.entries)
    def test_disconnect_invalidates_token(self):
        self.store.stop(self.token)
        with self.assertRaises(SessionExpired):self.store.refresh(self.token,lambda _: {})
    def test_failure_does_not_advance_freshness(self):
        self.now=20
        def fail(_):raise OSError('synthetic error')
        with self.assertRaises(OSError):self.store.refresh(self.token,fail)
        self.assertEqual(self.store.entries[self.token]['result'],self.initial)
        with self.assertRaisesRegex(ValueError,'desatualizados'):self.store.refresh(self.token,fail)
    def test_replacement_invalidates_previous(self):
        new,_=self.store.start({}, {'ok':True},self.token)
        self.assertNotEqual(new,self.token)
        self.assertNotIn(self.token,self.store.entries)
