"""Conservative FDB inference; never claim this is physical OLT discovery."""
from collections import Counter, defaultdict

def session_locations(sessions, vlans, hosts):
    by_mac = defaultdict(list)
    for host in hosts:
        if host.get('local') == 'true':
            continue
        by_mac[host.get('mac-address', '').upper()].append(host)
    vlan_index = defaultdict(list)
    for vlan in vlans:
        if vlan.get('disabled') == 'true':
            continue
        vlan_index[(vlan.get('interface'), vlan.get('vlan-id'))].append(vlan)
    mac_count = Counter(s.get('caller-id', '').upper() for s in sessions)
    result = []
    for session in sessions:
        mac = session.get('caller-id', '').upper()
        observations = by_mac.get(mac, [])
        domains = {(h.get('bridge'), h.get('vid')) for h in observations}
        candidates = []
        if mac and mac_count[mac] == 1 and len(domains) == 1:
            candidates = vlan_index.get(next(iter(domains)), [])
        located = len(candidates) == 1
        result.append({
            'login': session.get('name', ''),
            'ip': session.get('address', ''),
            'vlan': candidates[0].get('name') if located else None,
            'vlan_id': candidates[0].get('vlan-id') if located else None,
            'source': 'Inferida por MAC + bridge + VID' if located else 'Não identificada',
        })
    return result
