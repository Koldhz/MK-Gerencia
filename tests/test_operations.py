import tempfile
import unittest
from pathlib import Path
from network import normalize_dhcp, normalize_health, normalize_interfaces, normalize_sessions, pool_ranges
from operations import Operations

T = 1_800_000_000


def session(login, seconds, service='ether2', mac='AA'):
    return {'login': login, 'ip': '10.0.0.2', 'mac': mac, 'service': service, 'seconds': seconds}


class OperationsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.ops = Operations(Path(temp.name) / 'operations.db')
        self.ops.save_router(1, 'Centro', 'POP A')

    def observe(self, sessions, now, uptime=100000, **extra):
        return self.ops.observe(1, {'sessions': sessions, 'routerUptime': uptime + now - T, **extra}, now)

    def test_disconnection_and_reconnection_between_polls(self):
        self.observe([session('ana', 3600)], T)
        self.observe([session('ana', 3660)], T + 60)
        self.assertEqual(len(self.ops.history(now=T + 60)), 1)
        self.observe([session('ana', 20)], T + 120)
        rows = self.ops.history(now=T + 120)
        self.assertEqual(len(rows), 2)
        closed = next(r for r in rows if r['ended'])
        self.assertEqual((closed['ended'], closed['certain']), (T + 100, 1))

    def test_failed_collection_is_not_a_disconnection(self):
        logins = [session(f'c{n}', 5000) for n in range(20)]
        self.observe(logins, T)
        for minute in (1, 2): self.ops.fail(1, 'sem rota', T + 60 * minute)
        self.assertTrue(all(r['ended'] is None for r in self.ops.history(now=T + 120)))
        self.assertEqual([a['kind'] for a in self.ops.alerts(True, now=T + 120)], ['coleta'])
        self.observe([session(f'c{n}', 5170) for n in range(20)], T + 170)
        self.assertEqual(self.ops.alerts(True, now=T + 170), [])

    def test_changes_after_a_gap_are_marked_uncertain_and_never_an_outage(self):
        self.observe([session(f'c{n}', 5000) for n in range(20)], T)
        self.observe([], T + 7200)
        rows = self.ops.history(now=T + 7200)
        self.assertTrue(rows and all(r['ended'] and not r['certain'] for r in rows))
        self.assertEqual(len(self.ops.gaps(now=T + 7200)), 1)
        self.assertEqual(self.ops.alerts(now=T + 7200), [])

    def test_collective_outage_scope_and_recovery(self):
        north = [session(f'n{i}', 5000, 'ether2') for i in range(10)]
        south = [session(f's{i}', 5000, 'ether3') for i in range(10)]
        self.observe(north + south, T)
        later = lambda rows, age: [{**r, 'seconds': r['seconds'] + age} for r in rows]
        self.observe(later(south, 60), T + 60)
        alert, = self.ops.alerts(True, now=T + 60)
        self.assertEqual((alert['kind'], alert['scope'], alert['affected']), ('queda', 'ether2', 10))
        self.observe(later(south, 120) + [{**r, 'seconds': 10} for r in north], T + 120)
        alert, = self.ops.alerts(now=T + 120)
        self.assertEqual((alert['recovered'], alert['end']), (10, T + 120))
        self.observe(later(south, 180) + [{**r, 'seconds': 70} for r in north], T + 180)
        self.assertEqual(len(self.ops.alerts(now=T + 180)), 1)

    def test_unrelated_reconnections_do_not_split_or_blur_an_outage(self):
        north = [session(f'n{i}', 5000, 'ether2') for i in range(10)]
        south = [session(f's{i}', 5000, 'ether3') for i in range(30)]
        self.observe(north + south, T)
        for minute in range(1, 5):
            flapped = {f's{i}' for i in range(minute)}
            self.observe([{**r, 'seconds': 5 if r['login'] in flapped else 5000 + 60 * minute} for r in south], T + 60 * minute)
        alert, = self.ops.alerts(now=T + 240)
        self.assertEqual((alert['scope'], alert['affected']), ('ether2', 10))
        self.observe([], T + 300)
        self.assertEqual({(a['scope'], a['affected']) for a in self.ops.alerts(True, now=T + 300)}, {('ether2', 10), ('ether3', 30)})

    def test_few_disconnections_are_not_collective(self):
        rows = [session(f'c{n}', 5000) for n in range(100)]
        self.observe(rows, T)
        self.observe([{**r, 'seconds': 5060} for r in rows[6:]], T + 60)
        self.assertEqual(self.ops.alerts(now=T + 60), [])

    def test_restart_is_reported_without_claiming_physical_cause(self):
        self.observe([session(f'c{n}', 5000) for n in range(10)], T)
        self.ops.observe(1, {'sessions': [], 'routerUptime': 30}, T + 60)
        alert, = self.ops.alerts(True, now=T + 60)
        self.assertIn('reiniciou', alert['detail'])
        self.assertIn('não é determinada', alert['detail'])
        self.assertEqual(self.ops.events(now=T + 60)[0]['kind'], 'reinicio')

    def test_interface_rates_saturation_and_counter_reset(self):
        self.ops.monitor(1, 'wan', True, 100)
        item = {'name': 'wan', 'running': True, 'disabled': False, 'rx': 0, 'tx': 0, 'errors': 0, 'drops': 0}
        self.assertEqual(self.observe([], T, interfaces=[item]), {})
        rates = self.observe([], T + 60, interfaces=[{**item, 'rx': 95_000_000 * 60 // 8, 'errors': 2}])
        self.assertEqual((rates['wan']['rx_bps'], rates['wan']['errors']), (95_000_000, 2))
        self.assertEqual(self.ops.alerts(True, now=T + 60)[0]['kind'], 'interface-saturada')
        self.assertEqual(self.observe([], T + 120, interfaces=[item]), {})
        self.observe([], T + 180, interfaces=[{**item, 'running': False}])
        self.assertIn('interface-inativa', [a['kind'] for a in self.ops.alerts(True, now=T + 180)])

    def test_dhcp_changes_and_pool_alert(self):
        def dhcp(status, address='10.0.0.10'):
            lease = {'.id': '*1', 'address': address, 'mac-address': '02:00:00:00:00:01', 'status': status, 'server': 's', 'dynamic': 'true'}
            return normalize_dhcp([lease], [], [{'name': 'p', 'ranges': '10.0.0.10-10.0.0.11'}], [], True)
        self.ops.save_settings({'dhcp_pct': 50})
        for step, item in enumerate((dhcp('bound'), dhcp('waiting'), dhcp('bound', '10.0.0.11'))):
            self.observe([], T + 60 * step, dhcp=item)
        self.assertCountEqual([e['kind'] for e in self.ops.events(now=T + 120)], ['dhcp-inativo', 'dhcp-ativo', 'dhcp-ip'])
        self.assertEqual(self.ops.alerts(True, now=T + 120)[0]['kind'], 'dhcp-capacidade')

    def test_cpu_needs_three_samples(self):
        for step, expected in enumerate((0, 0, 1)):
            self.observe([], T + 60 * step, health={'cpu': 97, 'memory': 10})
            self.assertEqual(len(self.ops.alerts(True, now=T + 60 * step)), expected)

    def test_retention_and_setting_limits(self):
        self.ops.log('ana', 'admin', '', 'x', now=T - 100 * 86400)
        self.ops.log('ana', 'admin', '', 'y', now=T)
        self.ops.prune(T)
        self.assertEqual([r['action'] for r in self.ops.audit(days=365, now=T)], ['y'])
        for data in ({'interval': 1}, {'interval': True}, {'retention_days': '7'}):
            with self.assertRaises(ValueError): self.ops.save_settings(data)

    def test_search_treats_wildcards_as_text(self):
        self.observe([session('a_b', 10), session('axb', 10, mac='BB')], T)
        self.assertEqual([r['login'] for r in self.ops.history(login='a_b', now=T)], ['a_b'])
        self.assertEqual(self.ops.history(login='%', now=T), [])

    def test_router_names_are_unique_and_removal_keeps_history(self):
        with self.assertRaises(ValueError): self.ops.save_router(None, 'centro')
        self.observe([session('ana', 10)], T)
        self.ops.remove_router(1, T + 5)
        self.assertEqual(self.ops.routers(), [])
        self.assertEqual(self.ops.history(now=T + 5)[0]['certain'], 0)


class NetworkTests(unittest.TestCase):
    def test_pool_ranges(self):
        self.assertEqual([b - a + 1 for a, b in pool_ranges('10.0.0.2-10.0.0.11, 10.1.0.0/30,10.2.0.1,lixo,10.0.0.9-10.0.0.1')], [10, 4, 1])

    def test_unknown_values_are_not_zero(self):
        self.assertEqual(normalize_health({}), {'cpu': None, 'memory': None})
        self.assertIsNone(normalize_interfaces([{'name': 'a'}])[0]['rx'])

    def test_session_interface_only_when_unambiguous(self):
        active = [{'name': 'a', 'service': 'pppoe', 'uptime': '1m'}, {'name': 'b', 'service': 'pppoe'}, {'name': 'c', 'service': 'l2tp'}]
        servers = [{'service-name': 's1', 'interface': 'ether2'}, {'service-name': 's2', 'interface': 'ether3'}, {'service-name': 's2', 'interface': 'ether4'}]
        rows = normalize_sessions(active, [{'user': 'a', 'service': 's1'}, {'user': 'b', 'service': 's2'}], servers)
        self.assertEqual([(r['login'], r['service'], r['seconds']) for r in rows], [('a', 'ether2', 60), ('b', '', None)])


if __name__ == '__main__': unittest.main()
