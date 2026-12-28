import unittest
from topology import session_locations

class TopologyTests(unittest.TestCase):
    def setUp(self):
        self.sessions=[{'name':'demo','caller-id':'AA:BB:CC:DD:EE:FF','address':'10.0.0.2'}]
        self.vlans=[{'name':'PON-01','vlan-id':'101','interface':'bridge1'}]
        self.hosts=[{'mac-address':'AA:BB:CC:DD:EE:FF','bridge':'bridge1','vid':'101'}]
    def test_unambiguous_correlation(self):
        self.assertEqual(session_locations(self.sessions,self.vlans,self.hosts)[0]['vlan'],'PON-01')
    def test_same_vlan_other_bridge_not_assigned(self):
        self.hosts[0]['bridge']='other'
        self.assertIsNone(session_locations(self.sessions,self.vlans,self.hosts)[0]['vlan'])
    def test_multiple_domains_not_assigned(self):
        self.hosts.append({**self.hosts[0],'vid':'102'})
        self.assertIsNone(session_locations(self.sessions,self.vlans,self.hosts)[0]['vlan'])
    def test_duplicate_mac_sessions_not_assigned(self):
        self.sessions.append({**self.sessions[0],'name':'another'})
        self.assertTrue(all(x['vlan'] is None for x in session_locations(self.sessions,self.vlans,self.hosts)))
    def test_missing_fdb_not_assigned(self):
        self.assertIsNone(session_locations(self.sessions,self.vlans,[])[0]['vlan'])
    def test_local_host_excluded(self):
        self.hosts[0]['local']='true'
        self.assertIsNone(session_locations(self.sessions,self.vlans,self.hosts)[0]['vlan'])
    def test_duplicate_vlan_configuration_not_assigned(self):
        self.vlans.append({**self.vlans[0],'name':'other'})
        self.assertIsNone(session_locations(self.sessions,self.vlans,self.hosts)[0]['vlan'])

if __name__=='__main__': unittest.main()
