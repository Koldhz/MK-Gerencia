"""Operational store: routers, observed sessions, alerts, samples and audit.

A failed collection is never recorded as a client disconnection. Passwords are never stored here.
"""
import json
import sqlite3
import time
from contextlib import contextmanager

SCHEMA = 1
DEFAULTS = {
    'interval': 60, 'retention_days': 90,
    'outage_min': 5, 'outage_pct': 20,
    'dhcp_pct': 90, 'cpu_pct': 90, 'interface_pct': 90,
    'backup_hours': 0, 'backup_keep': 7,
}
LIMITS = {
    'interval': (30, 900), 'retention_days': (1, 730),
    'outage_min': (2, 1000), 'outage_pct': (1, 100),
    'dhcp_pct': (50, 100), 'cpu_pct': (50, 100), 'interface_pct': (50, 100),
    'backup_hours': (0, 720), 'backup_keep': (1, 60),
}
# Fixed columns: also used by backup.py to export and restore only known data.
TABLES = {
    'routers': ('id', 'name', 'site', 'silenced_until', 'removed', 'traffic_interface'),
    'monitored': ('router_id', 'interface', 'capacity_mbps'),
    'sessions': ('id', 'router_id', 'login', 'ip', 'mac', 'service', 'started', 'first_seen', 'last_seen', 'ended', 'certain'),
    'events': ('id', 'router_id', 'time', 'kind', 'subject', 'detail'),
    'alerts': ('id', 'router_id', 'kind', 'scope', 'start', 'end', 'affected', 'recovered', 'members', 'detail', 'silenced'),
    'gaps': ('id', 'router_id', 'start', 'end'),
    'audit': ('id', 'time', 'username', 'role', 'router', 'action', 'target', 'result', 'detail'),
}
DDL = '''
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS routers (id INTEGER PRIMARY KEY, name TEXT NOT NULL, site TEXT NOT NULL DEFAULT '', silenced_until REAL NOT NULL DEFAULT 0, removed INTEGER NOT NULL DEFAULT 0, traffic_interface TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS collection (router_id INTEGER PRIMARY KEY, last_ok REAL, last_attempt REAL, failures INTEGER NOT NULL DEFAULT 0, failing_since REAL, error TEXT NOT NULL DEFAULT '', router_uptime REAL);
CREATE TABLE IF NOT EXISTS monitored (router_id INTEGER, interface TEXT, capacity_mbps REAL NOT NULL DEFAULT 0, PRIMARY KEY(router_id, interface));
CREATE TABLE IF NOT EXISTS sessions (id INTEGER PRIMARY KEY, router_id INTEGER NOT NULL, login TEXT NOT NULL, ip TEXT NOT NULL, mac TEXT NOT NULL, service TEXT NOT NULL, started REAL NOT NULL, first_seen REAL NOT NULL, last_seen REAL NOT NULL, ended REAL, certain INTEGER NOT NULL DEFAULT 1);
CREATE INDEX IF NOT EXISTS sessions_open ON sessions(router_id, ended);
CREATE INDEX IF NOT EXISTS sessions_login ON sessions(login, started);
CREATE TABLE IF NOT EXISTS leases (router_id INTEGER, key TEXT, ip TEXT NOT NULL, hostname TEXT NOT NULL, online INTEGER NOT NULL, PRIMARY KEY(router_id, key));
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, router_id INTEGER NOT NULL, time REAL NOT NULL, kind TEXT NOT NULL, subject TEXT NOT NULL, detail TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS events_time ON events(time);
CREATE TABLE IF NOT EXISTS alerts (id INTEGER PRIMARY KEY, router_id INTEGER NOT NULL, kind TEXT NOT NULL, scope TEXT NOT NULL, start REAL NOT NULL, end REAL, affected INTEGER NOT NULL DEFAULT 0, recovered INTEGER NOT NULL DEFAULT 0, members TEXT NOT NULL DEFAULT '[]', detail TEXT NOT NULL DEFAULT '', silenced INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS gaps (id INTEGER PRIMARY KEY, router_id INTEGER NOT NULL, start REAL NOT NULL, end REAL NOT NULL);
CREATE TABLE IF NOT EXISTS counters (router_id INTEGER, interface TEXT, time REAL, rx INTEGER, tx INTEGER, errors INTEGER, drops INTEGER, PRIMARY KEY(router_id, interface));
CREATE TABLE IF NOT EXISTS samples (router_id INTEGER, time REAL, interface TEXT, rx_bps REAL, tx_bps REAL, errors INTEGER, drops INTEGER);
CREATE INDEX IF NOT EXISTS samples_time ON samples(router_id, time);
CREATE TABLE IF NOT EXISTS resources (router_id INTEGER, time REAL, cpu REAL, memory REAL);
CREATE INDEX IF NOT EXISTS resources_time ON resources(router_id, time);
CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY, time REAL NOT NULL, username TEXT NOT NULL, role TEXT NOT NULL, router TEXT NOT NULL, action TEXT NOT NULL, target TEXT NOT NULL, result TEXT NOT NULL, detail TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS audit_time ON audit(time);
'''
WINDOW = 300  # seconds in which disconnections count as contemporaneous
TOLERANCE = 90  # accepted drift between two uptime-derived start times


def label(value, name, maximum=60, required=True):
    if not isinstance(value, str) or len(value.strip()) > maximum or any(ord(c) < 32 for c in value) or (required and not value.strip()):
        raise ValueError(f'{name}: use até {maximum} caracteres.')
    return value.strip()


class Operations:
    def __init__(self, path):
        self.path = str(path)
        with self.db() as db:
            found = db.execute('PRAGMA user_version').fetchone()[0]
            if found > SCHEMA:
                raise ValueError('Histórico criado por uma versão mais nova do painel.')
            db.executescript(DDL)
            db.execute(f'PRAGMA user_version={SCHEMA}')
        self.pruned = 0

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def rows(self, sql, args=()):
        with self.db() as db:
            return [dict(row) for row in db.execute(sql, args)]

    # Settings -------------------------------------------------------------
    def settings(self):
        saved = {row['key']: row['value'] for row in self.rows('SELECT key,value FROM settings')}
        return {key: int(saved.get(key, default)) for key, default in DEFAULTS.items()}

    def save_settings(self, data):
        values = {}
        for key, (low, high) in LIMITS.items():
            if key not in data:
                continue
            value = data[key]
            if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
                raise ValueError(f'Valor fora do limite: {key} aceita de {low} a {high}.')
            values[key] = value
        with self.db() as db:
            for key, value in values.items():
                self._set(db, key, str(value))
        return self.settings()

    @staticmethod
    def _set(db, key, value):
        db.execute('INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (key, value))

    def private(self, key, value=None):
        """Small internal values. Callers must encrypt anything sensitive before saving."""
        with self.db() as db:
            if value is not None:
                self._set(db, key, value)
            row = db.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
            return row[0] if row else ''

    # Routers --------------------------------------------------------------
    def routers(self):
        return self.rows('''SELECT r.*, c.last_ok, c.last_attempt, c.failures, c.failing_since, c.error
            FROM routers r LEFT JOIN collection c ON c.router_id=r.id WHERE r.removed=0 ORDER BY r.id''')

    def router(self, router_id):
        return next((r for r in self.routers() if r['id'] == router_id), None)

    def save_router(self, router_id, name, site=''):
        name, site = label(name, 'Nome do MikroTik'), label(site, 'Local/POP', required=False)
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT 1 FROM routers WHERE removed=0 AND name=? COLLATE NOCASE AND id IS NOT ?', (name, router_id)).fetchone():
                raise ValueError('Já existe um MikroTik com este nome.')
            if router_id is None:
                if db.execute('SELECT count(*) FROM routers WHERE removed=0').fetchone()[0] >= 20:
                    raise ValueError('Limite de 20 MikroTiks atingido.')
                return db.execute('INSERT INTO routers(name,site) VALUES(?,?)', (name, site)).lastrowid
            db.execute('''INSERT INTO routers(id,name,site) VALUES(?,?,?)
                ON CONFLICT(id) DO UPDATE SET name=excluded.name,site=excluded.site,removed=0''', (router_id, name, site))
            return router_id

    def remove_router(self, router_id, now=None):
        now = now or time.time()
        with self.db() as db:
            db.execute('UPDATE routers SET removed=1 WHERE id=?', (router_id,))
            db.execute('UPDATE sessions SET ended=last_seen,certain=0 WHERE router_id=? AND ended IS NULL', (router_id,))
            db.execute('UPDATE alerts SET end=? WHERE router_id=? AND end IS NULL', (now, router_id))
            for table in ('collection', 'counters', 'leases', 'monitored'):
                db.execute(f'DELETE FROM {table} WHERE router_id=?', (router_id,))

    def silence(self, router_id, hours, now=None):
        now = now or time.time()
        if isinstance(hours, bool) or not isinstance(hours, int) or not 0 <= hours <= 168:
            raise ValueError('Silencie por 0 a 168 horas.')
        with self.db() as db:
            db.execute('UPDATE routers SET silenced_until=? WHERE id=?', (now + hours * 3600 if hours else 0, router_id))
            db.execute('UPDATE alerts SET silenced=? WHERE router_id=? AND end IS NULL', (int(hours > 0), router_id))

    def set_traffic_interface(self, router_id, name):
        label(name, 'Interface', 128, False)
        with self.db() as db:
            db.execute('UPDATE routers SET traffic_interface=? WHERE id=?', (name, router_id))

    def monitor(self, router_id, interface, enabled, capacity=0):
        label(interface, 'Interface', 128)
        if isinstance(capacity, bool) or not isinstance(capacity, (int, float)) or not 0 <= capacity <= 1000000:
            raise ValueError('Capacidade em Mbps inválida.')
        with self.db() as db:
            if not enabled:
                db.execute('DELETE FROM monitored WHERE router_id=? AND interface=?', (router_id, interface))
                db.execute("UPDATE alerts SET end=? WHERE router_id=? AND scope=? AND end IS NULL AND kind LIKE 'interface-%'", (time.time(), router_id, interface))
                return
            if db.execute('SELECT count(*) FROM monitored WHERE router_id=? AND interface<>?', (router_id, interface)).fetchone()[0] >= 32:
                raise ValueError('Limite de 32 interfaces monitoradas por MikroTik.')
            db.execute('INSERT INTO monitored VALUES(?,?,?) ON CONFLICT(router_id,interface) DO UPDATE SET capacity_mbps=excluded.capacity_mbps', (router_id, interface, capacity))

    # Observation ----------------------------------------------------------
    def fail(self, router_id, error, now=None):
        """The router could not be read. Client state stays unknown, never 'offline'."""
        now = now or time.time()
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('INSERT OR IGNORE INTO collection(router_id) VALUES(?)', (router_id,))
            db.execute('UPDATE collection SET last_attempt=?,failures=failures+1,failing_since=coalesce(failing_since,?),error=? WHERE router_id=?', (now, now, error[:200], router_id))
            state = db.execute('SELECT failures,failing_since FROM collection WHERE router_id=?', (router_id,)).fetchone()
            if state['failures'] >= 2:
                self._condition(db, router_id, 'coleta', '', True, 'Sem resposta do MikroTik. A situação dos clientes é desconhecida neste período.', now, state['failing_since'])

    def observe(self, router_id, snapshot, now=None):
        """Record one successful collection and return interface rates computed from it."""
        now = now or time.time()
        config = self.settings()
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            before = db.execute('SELECT * FROM collection WHERE router_id=?', (router_id,)).fetchone()
            last_ok = before['last_ok'] if before else None
            gap = bool(last_ok) and now - last_ok > max(3 * config['interval'], 180)
            if gap:
                db.execute('INSERT INTO gaps(router_id,start,end) VALUES(?,?,?)', (router_id, last_ok, now))
            uptime = snapshot.get('routerUptime')
            rebooted = bool(before and before['router_uptime'] is not None and uptime is not None and uptime + TOLERANCE < before['router_uptime'])
            if rebooted:
                self._event(db, router_id, now, 'reinicio', 'MikroTik', 'Uptime menor que o da coleta anterior.')
            db.execute('''INSERT INTO collection(router_id,last_ok,last_attempt,router_uptime) VALUES(?,?,?,?)
                ON CONFLICT(router_id) DO UPDATE SET last_ok=excluded.last_ok,last_attempt=excluded.last_attempt,failures=0,failing_since=NULL,error='',router_uptime=excluded.router_uptime''',
                (router_id, now, now, uptime))
            self._condition(db, router_id, 'coleta', '', False, '', now)
            self._sessions(db, router_id, snapshot.get('sessions', []), now, gap)
            self._outages(db, router_id, config, now, rebooted)
            if snapshot.get('dhcp', {}).get('available'):
                self._leases(db, router_id, snapshot['dhcp']['leases'], now, first=last_ok is None)
                for pool in snapshot['dhcp']['pools']:
                    used = pool['used'] / pool['total'] * 100 if pool['total'] else 0
                    self._condition(db, router_id, 'dhcp-capacidade', pool['name'], used >= config['dhcp_pct'], f"{pool['used']} de {pool['total']} endereços em uso.", now)
            self._resources(db, router_id, snapshot.get('health', {}), config, now)
            rates = self._interfaces(db, router_id, snapshot.get('interfaces', []), config, now)
        if now - self.pruned > 3600:
            self.pruned = now
            self.prune(now)
        return rates

    def _event(self, db, router_id, now, kind, subject, detail):
        db.execute('INSERT INTO events(router_id,time,kind,subject,detail) VALUES(?,?,?,?,?)', (router_id, now, kind, subject, detail))

    def _sessions(self, db, router_id, sessions, now, gap):
        current = {}
        for item in sessions:
            current.setdefault((item['login'], item['mac']), []).append({**item, 'started': now - item['seconds'] if item['seconds'] is not None else None})
        for row in db.execute('SELECT * FROM sessions WHERE router_id=? AND ended IS NULL', (router_id,)).fetchall():
            candidates = current.get((row['login'], row['mac']), [])
            match = next((c for c in candidates if c['started'] is None or abs(c['started'] - row['started']) <= TOLERANCE), None)
            if match:
                candidates.remove(match)
                db.execute('UPDATE sessions SET last_seen=?,ip=?,service=? WHERE id=?', (now, match['ip'], match['service'] or row['service'], row['id']))
                continue
            # A replacement session bounds the end more precisely than the collection time.
            newer = [c['started'] for c in candidates if c['started'] is not None and c['started'] > row['started']]
            ended = max(row['last_seen'], min(min(newer), now)) if newer else now
            db.execute('UPDATE sessions SET ended=?,certain=? WHERE id=?', (ended, int(not gap), row['id']))
        for items in current.values():
            for item in items:
                db.execute('INSERT INTO sessions(router_id,login,ip,mac,service,started,first_seen,last_seen) VALUES(?,?,?,?,?,?,?,?)',
                           (router_id, item['login'], item['ip'], item['mac'], item['service'], item['started'] if item['started'] is not None else now, now, now))

    def _outages(self, db, router_id, config, now, rebooted):
        online = {row[0] for row in db.execute('SELECT DISTINCT login FROM sessions WHERE router_id=? AND ended IS NULL', (router_id,))}
        active = db.execute("SELECT * FROM alerts WHERE router_id=? AND kind='queda' AND end IS NULL", (router_id,)).fetchall()
        last_end = db.execute("SELECT max(end) FROM alerts WHERE router_id=? AND kind='queda'", (router_id,)).fetchone()[0] or 0
        closed = db.execute('SELECT login,service,ended FROM sessions WHERE router_id=? AND certain=1 AND ended>? AND ended>=?', (router_id, last_end, now - WINDOW)).fetchall()
        groups = {}
        for row in closed:
            groups.setdefault(row['service'], {})[row['login']] = row['ended']
        base = {}
        for row in db.execute('SELECT service,login FROM sessions WHERE router_id=? AND ended IS NULL', (router_id,)):
            base.setdefault(row['service'], set()).add(row['login'])

        def collective(logins, others):
            total = len(set(logins) | others)
            return len(logins) >= config['outage_min'] and len(logins) * 100 >= config['outage_pct'] * total

        # An interface already under alert keeps its own members; only the rest can open another alert.
        for row in [a for a in active if a['scope']]:
            members = set(json.loads(row['members'])) | set(groups.pop(row['scope'], {}))
            db.execute('UPDATE alerts SET affected=?,members=? WHERE id=?', (len(members), json.dumps(sorted(members)), row['id']))
        everyone = {login: ended for group in groups.values() for login, ended in group.items()}
        hit = [name for name, logins in groups.items() if name and collective(logins, base.get(name, set()))]
        found = []
        rest = {login: ended for login, ended in everyone.items() if hit and login not in groups[hit[0]]}
        if len(hit) == 1 and not collective(rest, online):
            found = [(hit[0], groups[hit[0]])]
        elif hit or collective(everyone, online):
            found = [('', everyone)]
        for scope, logins in found:
            row = next((a for a in active if not a['scope']), None)
            if row:
                members = sorted(set(json.loads(row['members'])) | set(logins))
                db.execute('UPDATE alerts SET affected=?,members=? WHERE id=?', (len(members), json.dumps(members), row['id']))
                continue
            detail = f'Ponto em comum: servidor PPPoE em {scope}.' if scope else 'Sem uma interface única em comum.'
            if rebooted:
                detail += ' O MikroTik reiniciou no mesmo período.'
            self._open(db, router_id, 'queda', scope, min(logins.values()), detail + ' A causa física não é determinada pelo painel.', sorted(logins))
        for row in db.execute("SELECT * FROM alerts WHERE router_id=? AND kind='queda' AND end IS NULL", (router_id,)).fetchall():
            members = json.loads(row['members'])
            recovered = sum(login in online for login in members)
            db.execute('UPDATE alerts SET recovered=?,end=? WHERE id=?', (recovered, now if recovered >= 0.8 * len(members) else None, row['id']))

    def _open(self, db, router_id, kind, scope, start, detail, members=()):
        silenced = db.execute('SELECT silenced_until FROM routers WHERE id=?', (router_id,)).fetchone()
        db.execute('INSERT INTO alerts(router_id,kind,scope,start,affected,members,detail,silenced) VALUES(?,?,?,?,?,?,?,?)',
                   (router_id, kind, scope, start, len(members), json.dumps(list(members)), detail, int(bool(silenced) and silenced[0] > time.time())))

    def _condition(self, db, router_id, kind, scope, active, detail, now, start=None):
        row = db.execute('SELECT id FROM alerts WHERE router_id=? AND kind=? AND scope=? AND end IS NULL', (router_id, kind, scope)).fetchone()
        if active and not row:
            self._open(db, router_id, kind, scope, start or now, detail)
        elif active:
            db.execute('UPDATE alerts SET detail=? WHERE id=?', (detail, row['id']))
        elif row:
            db.execute('UPDATE alerts SET end=? WHERE id=?', (now, row['id']))

    def _leases(self, db, router_id, leases, now, first):
        known = {row['key']: row for row in db.execute('SELECT * FROM leases WHERE router_id=?', (router_id,))}
        seen = set()
        for lease in leases:
            if not lease['mac']:
                continue
            key = lease['server'] + '|' + lease['mac']
            if key in seen:
                continue
            seen.add(key)
            old, online = known.get(key), int(lease['online'])
            subject = lease['hostname'] or lease['comment'] or lease['mac']
            if old is None:
                if online and not first:
                    self._event(db, router_id, now, 'dhcp-novo', subject, f"{lease['ip']} · {lease['mac']}")
            else:
                if online != old['online']:
                    self._event(db, router_id, now, 'dhcp-ativo' if online else 'dhcp-inativo', subject, f"{lease['ip']} · {lease['mac']}")
                if lease['ip'] and old['ip'] and lease['ip'] != old['ip']:
                    self._event(db, router_id, now, 'dhcp-ip', subject, f"{old['ip']} para {lease['ip']} · {lease['mac']}")
            db.execute('INSERT INTO leases VALUES(?,?,?,?,?) ON CONFLICT(router_id,key) DO UPDATE SET ip=excluded.ip,hostname=excluded.hostname,online=excluded.online',
                       (router_id, key, lease['ip'], subject, online))
        for key, old in known.items():
            if key not in seen:
                if old['online']:
                    self._event(db, router_id, now, 'dhcp-inativo', old['hostname'], f"{old['ip']} · concessão removida")
                db.execute('DELETE FROM leases WHERE router_id=? AND key=?', (router_id, key))

    def _resources(self, db, router_id, health, config, now):
        if health.get('cpu') is None:
            return
        db.execute('INSERT INTO resources VALUES(?,?,?,?)', (router_id, now, health['cpu'], health.get('memory')))
        recent = [row[0] for row in db.execute('SELECT cpu FROM resources WHERE router_id=? ORDER BY time DESC LIMIT 3', (router_id,))]
        # Three consecutive samples avoid alerting on a momentary spike.
        self._condition(db, router_id, 'cpu', '', len(recent) == 3 and min(recent) >= config['cpu_pct'], f"CPU em {health['cpu']:.0f}%.", now)

    def _interfaces(self, db, router_id, interfaces, config, now):
        monitored = {row['interface']: row['capacity_mbps'] for row in db.execute('SELECT * FROM monitored WHERE router_id=?', (router_id,))}
        rates = {}
        for item in interfaces:
            name = item['name']
            old = db.execute('SELECT * FROM counters WHERE router_id=? AND interface=?', (router_id, name)).fetchone()
            values = [item[key] for key in ('rx', 'tx', 'errors', 'drops')]
            if None in values:
                continue
            if old and now - old['time'] < 5:
                continue
            db.execute('INSERT OR REPLACE INTO counters VALUES(?,?,?,?,?,?,?)', (router_id, name, now, *values))
            delta = [new - old[key] for new, key in zip(values, ('rx', 'tx', 'errors', 'drops'))] if old else None
            # A reset counter gives no valid rate; report it as unknown instead of zero.
            if delta and min(delta) >= 0:
                elapsed = now - old['time']
                rates[name] = {'rx_bps': delta[0] * 8 / elapsed, 'tx_bps': delta[1] * 8 / elapsed, 'errors': delta[2], 'drops': delta[3]}
            if name not in monitored:
                continue
            self._condition(db, router_id, 'interface-inativa', name, not item['running'] and not item['disabled'], 'Interface sem link.', now)
            if name in rates:
                rate = rates[name]
                db.execute('INSERT INTO samples VALUES(?,?,?,?,?,?,?)', (router_id, now, name, rate['rx_bps'], rate['tx_bps'], rate['errors'], rate['drops']))
                capacity = monitored[name] * 1e6
                if capacity:
                    load = max(rate['rx_bps'], rate['tx_bps']) / capacity * 100
                    self._condition(db, router_id, 'interface-saturada', name, load >= config['interface_pct'], f'{load:.0f}% da capacidade informada.', now)
        return rates

    def prune(self, now=None):
        now = now or time.time()
        limit = now - self.settings()['retention_days'] * 86400
        with self.db() as db:
            for table, column in (('sessions', 'ended'), ('events', 'time'), ('alerts', 'end'), ('gaps', 'end'), ('samples', 'time'), ('resources', 'time'), ('audit', 'time')):
                db.execute(f'DELETE FROM {table} WHERE {column} IS NOT NULL AND {column}<?', (limit,))

    # Queries --------------------------------------------------------------
    def last_disconnections(self, router_id):
        return {row['login']: row['ended'] for row in self.rows('SELECT login,max(ended) AS ended FROM sessions WHERE router_id=? AND ended IS NOT NULL GROUP BY login', (router_id,))}

    @staticmethod
    def _page(page):
        return 50, 50 * (max(1, min(int(page or 1), 10000)) - 1)

    def history(self, router_id=0, login='', days=7, page=1, exact=False, now=None):
        since = (now or time.time()) - days * 86400
        where, args = ['(ended IS NULL OR ended>=?)'], [since]
        if router_id:
            where.append('router_id=?'); args.append(router_id)
        if login:
            if exact:
                where.append('login=?'); args.append(login)
            else:
                where.append("(login LIKE ? ESCAPE '\\' OR ip=? OR mac=? COLLATE NOCASE)")
                args += ['%' + login.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%', login, login]
        size, offset = self._page(page)
        return self.rows(f"SELECT * FROM sessions WHERE {' AND '.join(where)} ORDER BY coalesce(ended,started) DESC,id DESC LIMIT ? OFFSET ?", (*args, size, offset))

    def events(self, router_id=0, days=7, page=1, now=None):
        since = (now or time.time()) - days * 86400
        size, offset = self._page(page)
        return self.rows('SELECT * FROM events WHERE time>=? AND (?=0 OR router_id=?) ORDER BY time DESC,id DESC LIMIT ? OFFSET ?', (since, router_id, router_id, size, offset))

    def gaps(self, router_id=0, days=7, now=None):
        since = (now or time.time()) - days * 86400
        return self.rows('SELECT * FROM gaps WHERE end>=? AND (?=0 OR router_id=?) ORDER BY start DESC LIMIT 50', (since, router_id, router_id))

    def alerts(self, only_open=False, days=30, now=None):
        since = (now or time.time()) - days * 86400
        found = self.rows('SELECT * FROM alerts WHERE end IS NULL OR (?=0 AND end>=?) ORDER BY end IS NOT NULL,start DESC LIMIT 200', (int(only_open), since))
        for row in found:
            row['members'] = json.loads(row['members'])
        return found

    def monitoring(self, router_id, now=None):
        since = (now or time.time()) - 86400
        peaks = self.rows('SELECT interface,max(rx_bps) AS rx_peak,max(tx_bps) AS tx_peak,sum(errors) AS errors,sum(drops) AS drops FROM samples WHERE router_id=? AND time>=? GROUP BY interface', (router_id, since))
        usage = self.rows('SELECT max(cpu) AS cpu_peak,avg(cpu) AS cpu_avg,max(memory) AS memory_peak FROM resources WHERE router_id=? AND time>=?', (router_id, since))
        return {'monitored': {row['interface']: row['capacity_mbps'] for row in self.rows('SELECT * FROM monitored WHERE router_id=?', (router_id,))},
                'peaks': {row['interface']: row for row in peaks}, 'usage': usage[0]}

    def log(self, username, role, router, action, target='', result='ok', detail='', now=None):
        with self.db() as db:
            db.execute('INSERT INTO audit(time,username,role,router,action,target,result,detail) VALUES(?,?,?,?,?,?,?,?)',
                       (now or time.time(), username, role, router, action, str(target)[:200], result, str(detail)[:200]))

    def audit(self, search='', days=30, page=1, now=None):
        since = (now or time.time()) - days * 86400
        size, offset = self._page(page)
        like = '%' + search.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
        return self.rows("SELECT * FROM audit WHERE time>=? AND (username LIKE ? ESCAPE '\\' OR action LIKE ? ESCAPE '\\' OR target LIKE ? ESCAPE '\\' OR router LIKE ? ESCAPE '\\') ORDER BY time DESC,id DESC LIMIT ? OFFSET ?",
                         (since, like, like, like, like, size, offset))

    def report(self, name, days=7, now=None):
        now = now or time.time()
        since = now - days * 86400
        if name == 'desconexoes':
            return self.rows('''SELECT r.name AS mikrotik,s.login,count(*) AS desconexoes,sum(s.certain=0) AS em_periodo_sem_coleta,max(s.ended) AS ultima
                FROM sessions s LEFT JOIN routers r ON r.id=s.router_id WHERE s.ended>=? GROUP BY s.router_id,s.login ORDER BY desconexoes DESC,s.login LIMIT 1000''', (since,))
        if name == 'quedas':
            return self.rows('''SELECT r.name AS mikrotik,a.kind AS tipo,a.scope AS ponto_comum,a.start AS inicio,a.end AS fim,a.affected AS afetados,a.recovered AS recuperados,a.silenced AS silenciado,a.detail AS detalhe
                FROM alerts a LEFT JOIN routers r ON r.id=a.router_id WHERE a.end IS NULL OR a.end>=? ORDER BY a.start DESC LIMIT 1000''', (since,))
        if name == 'operacoes':
            return self.rows('SELECT time AS horario,username AS operador,role AS perfil,router AS mikrotik,action AS operacao,target AS alvo,result AS resultado,detail AS detalhe FROM audit WHERE time>=? ORDER BY time DESC LIMIT 10000', (since,))
        raise ValueError('Relatório inválido.')
