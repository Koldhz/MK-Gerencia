"""Normalize DHCP, interface and health reads. Unknown values stay None, never zero."""
import ipaddress
from snapshot import uptime_seconds


def number(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def pool_ranges(text):
    """RouterOS ranges: 'a-b', a single address or a prefix, separated by commas."""
    ranges = []
    for part in (text or '').split(','):
        part = part.strip()
        if not part:
            continue
        try:
            if '/' in part:
                net = ipaddress.ip_network(part, strict=False)
                ranges.append((int(net[0]), int(net[-1])))
            else:
                first, _, last = part.partition('-')
                low = int(ipaddress.IPv4Address(first.strip()))
                ranges.append((low, int(ipaddress.IPv4Address(last.strip())) if last else low))
        except ValueError:
            continue
    return [(low, high) for low, high in ranges if low <= high]


def normalize_dhcp(leases, servers, pools, active, available):
    rows = []
    for lease in leases:
        rows.append({
            'id': lease.get('.id', ''),
            'ip': lease.get('active-address') or lease.get('address', ''),
            'reservedIp': lease.get('address', '') if lease.get('dynamic') != 'true' else '',
            'mac': (lease.get('active-mac-address') or lease.get('mac-address', '')).upper(),
            'hostname': lease.get('host-name', ''), 'comment': lease.get('comment', ''),
            'server': lease.get('active-server') or lease.get('server', ''),
            'status': lease.get('status', ''), 'online': lease.get('status') == 'bound',
            'expires': lease.get('expires-after', ''), 'lastSeen': lease.get('last-seen', ''),
            'dynamic': lease.get('dynamic') == 'true', 'disabled': lease.get('disabled') == 'true'})
    used = set()
    for address in [row['ip'] for row in rows if row['online'] or not row['dynamic']] + [s.get('address', '') for s in active]:
        try:
            used.add(int(ipaddress.IPv4Address(address)))
        except ValueError:
            continue
    capacity = []
    for pool in pools:
        ranges = pool_ranges(pool.get('ranges'))
        if ranges:
            capacity.append({'name': pool.get('name', ''), 'ranges': pool.get('ranges', ''), 'total': sum(high - low + 1 for low, high in ranges),
                             'used': sum(any(low <= address <= high for low, high in ranges) for address in used)})
    return {'available': available, 'leases': rows, 'pools': capacity,
            'servers': [{'name': s.get('name', ''), 'interface': s.get('interface', ''), 'pool': s.get('address-pool', ''),
                         'leaseTime': s.get('lease-time', ''), 'disabled': s.get('disabled') == 'true'} for s in servers]}


def normalize_interfaces(rows):
    def total(row, *keys):
        values = [number(row.get(key)) for key in keys]
        return None if all(value is None for value in values) else sum(value or 0 for value in values)
    return [{'name': row.get('name', ''), 'type': row.get('type', ''), 'comment': row.get('comment', ''),
             'running': row.get('running') == 'true', 'disabled': row.get('disabled') == 'true',
             'rx': number(row.get('rx-byte')), 'tx': number(row.get('tx-byte')),
             'errors': total(row, 'rx-error', 'tx-error') or 0, 'drops': total(row, 'rx-drop', 'tx-drop') or 0}
            for row in rows if row.get('type') != 'pppoe-in']


def normalize_health(resource):
    cpu, free, total = (number(resource.get(key)) for key in ('cpu-load', 'free-memory', 'total-memory'))
    return {'cpu': cpu, 'memory': round((1 - free / total) * 100, 1) if total and free is not None else None}


def normalize_sessions(active, tunnels, servers):
    """Associate each PPPoE session with the interface of its server, when RouterOS reports it."""
    by_service = {}
    for server in servers:
        by_service.setdefault(server.get('service-name', ''), set()).add(server.get('interface', ''))
    service_of = {}
    for tunnel in tunnels:
        service_of.setdefault(tunnel.get('user', ''), set()).add(tunnel.get('service', ''))
    rows = []
    for session in active:
        if session.get('service') != 'pppoe':
            continue
        login = session.get('name', '')
        services = service_of.get(login, set())
        interfaces = by_service.get(next(iter(services)), set()) if len(services) == 1 else set()
        rows.append({'login': login, 'ip': session.get('address', ''), 'mac': session.get('caller-id', '').upper(),
                     'service': next(iter(interfaces)) if len(interfaces) == 1 else '', 'seconds': uptime_seconds(session.get('uptime', ''))})
    return rows
