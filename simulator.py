"""In-memory RouterOS used by the demonstration and by the tests. All data is synthetic."""
import random
import time
from server import RouterCommandError


def uptime(seconds):
    seconds = int(max(0, seconds))
    parts = [(604800, 'w'), (86400, 'd'), (3600, 'h'), (60, 'm'), (1, 's')]
    text = ''
    for size, unit in parts:
        amount, seconds = divmod(seconds, size)
        if amount: text += f'{amount}{unit}'
    return text or '0s'


class FakeRouter:
    def __init__(self, seed=1, name='CCR-DEMO', clients=60, leases=18, network='100.64', clock=time.time):
        self.clock, self.network, self.random = clock, network, random.Random(seed)
        self.booted = clock() - 40 * 86400
        self.version, self.board, self.cpu = '7.16 (stable)', name, 12
        self.denied = set()
        self.ids = 0
        self.tables = {path: [] for path in ('/ppp/secret', '/ppp/profile', '/ppp/active', '/log', '/ip/pool', '/ip/address', '/interface', '/ip/dhcp-server',
                                             '/ip/dhcp-server/lease', '/ip/dhcp-server/network', '/interface/pppoe-server', '/interface/pppoe-server/server', '/queue/simple')}
        self._seed(clients, leases)

    def add(self, path, **fields):
        self.ids += 1
        row = {'.id': f'*{self.ids:X}', **{key.replace('_', '-'): value for key, value in fields.items()}}
        self.tables[path].append(row)
        return row

    def _seed(self, clients, leases):
        for name, rate in (('default', ''), ('100M', '100M/100M'), ('300M', '150M/300M'), ('500M', '250M/500M')):
            self.add('/ppp/profile', name=name, rate_limit=rate, local_address=f'{self.network}.0.1', remote_address='pool-pppoe')
        self.add('/ip/pool', name='pool-pppoe', ranges=f'{self.network}.1.2-{self.network}.1.254')
        self.add('/ip/pool', name='pool-dhcp', ranges=f'{self.network}.8.10-{self.network}.8.39')
        self.add('/ip/address', address=f'{self.network}.8.1/24', interface='ether4')
        for port, kind in (('ether1-uplink', 'ether'), ('ether2-norte', 'ether'), ('ether3-sul', 'ether'), ('ether4', 'ether')):
            self.add('/interface', name=port, type=kind, running='true', disabled='false', rate=self.random.randint(5, 60) * 1000000)
        for service, port in (('norte', 'ether2-norte'), ('sul', 'ether3-sul')):
            self.add('/interface/pppoe-server/server', service_name=service, interface=port, default_profile='default')
        self.add('/ip/dhcp-server', name='dhcp-escritorio', interface='ether4', address_pool='pool-dhcp', lease_time='10m', disabled='false')
        self.add('/ip/dhcp-server/network', address=f'{self.network}.8.0/24', gateway=f'{self.network}.8.1')
        for number in range(1, clients + 1):
            login = f'cliente{number:03d}'
            self.add('/ppp/secret', name=login, password=f'demo-{number:03d}', profile=self.random.choice(('100M', '300M', '500M')), service='pppoe',
                     disabled='true' if number % 29 == 0 else 'false', comment=f'Cliente Demonstração {number:03d}')
            if number % 29 and number % 11:
                self.connect(login, self.random.randint(600, 20 * 86400))
        for number in range(leases):
            self.add('/ip/dhcp-server/lease', address=f'{self.network}.8.{10 + number}', active_address=f'{self.network}.8.{10 + number}', mac_address=f'02:00:00:00:08:{number:02X}',
                     host_name=f'equipamento-{number + 1:02d}', server='dhcp-escritorio', status='bound', expires_after='8m', last_seen='2m', dynamic='true', disabled='false')
        self.log('system,info', 'Ambiente de demonstração iniciado')

    def log(self, topics, message):
        self.add('/log', time=time.strftime('%H:%M:%S', time.localtime(self.clock())), topics=topics, message=message)

    def connect(self, login, age=0):
        number = int(''.join(c for c in login if c.isdigit()) or 0)
        row = self.add('/ppp/active', name=login, service='pppoe', caller_id=f'02:00:00:01:{number // 256:02X}:{number % 256:02X}', address=f'{self.network}.1.{2 + number % 250}', started=self.clock() - age)
        service = 'norte' if number % 2 else 'sul'
        self.add('/interface/pppoe-server', user=login, service=service)
        self.add('/interface', name=f'<pppoe-{login}>', type='pppoe-in', running='true', disabled='false', rate=0)
        self.add('/queue/simple', name=f'<pppoe-{login}>', max_limit='100M/100M')
        return row

    def disconnect(self, login):
        name = f'<pppoe-{login}>'
        for path, key, wanted in (('/ppp/active', 'name', login), ('/interface/pppoe-server', 'user', login), ('/interface', 'name', name), ('/queue/simple', 'name', name)):
            self.tables[path] = [row for row in self.tables[path] if row.get(key) != wanted]

    def _view(self, path, row):
        row = {key: value for key, value in row.items() if value != ''}
        if path == '/ppp/active':
            row['uptime'] = uptime(self.clock() - row.pop('started'))
        if path == '/interface':
            volume = int(row.pop('rate') / 8 * (self.clock() - self.booted))
            row.update({'rx-byte': str(volume), 'tx-byte': str(volume // 6), 'rx-error': '0', 'tx-error': '0', 'rx-drop': '0', 'tx-drop': '0'})
        return row

    def command(self, *words):
        path, words = words[0], words[1:]
        if path in self.denied:
            raise RouterCommandError('API recusou a operação. Confira usuário e permissões.')
        fields = dict(word[1:].split('=', 1) for word in words if word.startswith('='))
        if path == '/login':
            return []
        if path == '/system/resource/print':
            return [{'version': self.version, 'board-name': self.board, 'uptime': uptime(self.clock() - self.booted), 'cpu-load': str(self.cpu), 'free-memory': '700000000', 'total-memory': '1000000000'}]
        if path == '/ping':
            online = any(row['address'] == fields['address'] for row in self.tables['/ppp/active'])
            return [{'seq': str(n), 'host': fields['address'], **({'time': '4ms'} if online else {'status': 'timeout'})} for n in range(3)]
        if path == '/interface/monitor-traffic':
            row = next(r for r in self.tables['/interface'] if r['.id'] == fields['interface'])
            rate = int(row['rate'] * self.random.uniform(0.8, 1.2))
            return [{'rx-bits-per-second': str(rate), 'tx-bits-per-second': str(rate // 6)}]
        table, _, verb = path.rpartition('/')
        if table not in self.tables:
            raise RouterCommandError('API recusou a operação. Confira usuário e permissões.')
        rows = self.tables[table]
        if verb == 'print':
            return self._print(table, rows, words, fields)
        if verb == 'add':
            self.add(table, **{'disabled': 'false', **({'dynamic': 'false', 'status': 'waiting'} if table.endswith('/lease') else {}), **fields})
            return []
        row = next((r for r in rows if r['.id'] == fields.get('.id')), None)
        if row is None:
            raise RouterCommandError('API recusou a operação. Confira usuário e permissões.')
        if verb == 'set':
            row.update({key: value for key, value in fields.items() if key != '.id'})
        elif verb == 'make-static':
            row['dynamic'] = 'false'
        elif verb == 'remove' and table == '/ppp/active':
            self.disconnect(row['name'])
        elif verb == 'remove':
            rows.remove(row)
        else:
            raise RouterCommandError('API recusou a operação. Confira usuário e permissões.')
        return []

    def _print(self, table, rows, words, fields):
        tests = []
        for word in words:
            if word == '?#!':
                previous = tests.pop()
                tests.append(lambda row, previous=previous: not previous(row))
            elif word.startswith('?'):
                key, _, wanted = word[1:].partition('=')
                tests.append(lambda row, key=key, wanted=wanted: row.get(key) == wanted)
        found = [view for view in (self._view(table, row) for row in rows) if all(test(view) for test in tests)]
        wanted = fields.get('.proplist')
        return [{key: row[key] for key in wanted.split(',') if key in row} for row in found] if wanted else found
