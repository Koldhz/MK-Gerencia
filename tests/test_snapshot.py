import unittest
from datetime import datetime, timezone
from snapshot import normalize_snapshot,connection_time,preserve_observations

class SnapshotTests(unittest.TestCase):
    def snapshot(self,secrets=None,active=None):
        return normalize_snapshot(secrets or [],active or [],[],[],[],[],{})
    def test_empty_router_stays_empty(self):
        r=self.snapshot()
        self.assertEqual(r['clients'],[])
        self.assertEqual(r['plans'],[])
        self.assertEqual(r['source'],'routeros')
    def test_secret_and_active_are_joined_without_password(self):
        r=self.snapshot([{'name':'test','profile':'fiber','password':'MUST_NOT_LEAK'}],[{'name':'test','service':'pppoe','address':'10.0.0.2','uptime':'1h'}])
        c=r['clients'][0]
        self.assertTrue(c['online']);self.assertEqual(c['plan'],'fiber')
        self.assertNotIn('MUST_NOT_LEAK',str(r))
        self.assertIsNone(c['createdAt']);self.assertIsNotNone(c['connectedAt'])
    def test_disabled_secret_may_still_be_online(self):
        c=self.snapshot([{'name':'test','disabled':'true'}],[{'name':'test','service':'pppoe'}])['clients'][0]
        self.assertEqual(c['status'],'bloqueado');self.assertTrue(c['online'])
    def test_active_without_local_secret_is_included(self):
        c=self.snapshot([], [{'name':'radius-user','service':'pppoe'}])['clients'][0]
        self.assertIn('sem secret local',c['origin']);self.assertIsNone(c['createdAt'])
    def test_other_protocols_excluded(self):
        self.assertEqual(self.snapshot([{'name':'vpn','service':'sstp'}],[{'name':'vpn','service':'sstp'}])['clients'],[])
    def test_uptime_formats(self):
        now=datetime(2026,10,22,12,tzinfo=timezone.utc)
        self.assertEqual(connection_time('1h',now),connection_time('01:00:00',now))
        self.assertIsNone(connection_time('unknown',now))
    def test_observations_are_only_created_on_transition(self):
        before={'clients':[{'id':'*1','online':True,'status':'online'}]}
        after={'fetchedAt':'2026-10-22T12:00:00Z','clients':[{'id':'*1','online':False,'status':'bloqueado'}]}
        c=preserve_observations(before,after)['clients'][0]
        self.assertEqual(c['disconnectedAt'],after['fetchedAt']);self.assertEqual(c['blockedAt'],after['fetchedAt'])

    def test_default_profiles_hidden(self):
        result=normalize_snapshot([],[],[{'name':'default'},{'name':'default-encryption'},{'name':'fiber'}],[],[],[],{})
        self.assertEqual([p['name'] for p in result['plans']],['fiber'])
