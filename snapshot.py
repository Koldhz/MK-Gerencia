"""Normalize real RouterOS reads. Never seed data or infer missing history."""
import re
from datetime import datetime, timedelta, timezone
from topology import session_locations

def uptime_seconds(uptime):
    if not uptime: return None
    match = re.fullmatch(r'(?:(\d+)w)?(?:(\d+)d)?(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?', uptime)
    if match and any(match.groups()):
        values = [int(v or 0) for v in match.groups()]
        seconds = sum(a*b for a,b in zip(values,[604800,86400,3600,60,1]))
    else:
        match = re.fullmatch(r'(?:(\d+)w)?(?:(\d+)d)?(\d+):(\d{2}):(\d{2})',uptime)
        if not match:return None
        values = [int(v or 0) for v in match.groups()]
        seconds=sum(a*b for a,b in zip(values,[604800,86400,3600,60,1]))
    return seconds

def connection_time(uptime, now):
    seconds = uptime_seconds(uptime)
    if seconds is None: return None
    try:return (now-timedelta(seconds=seconds)).isoformat()
    except OverflowError:return None

def normalize_snapshot(secrets, active, profiles, logs, vlans, hosts, resource, warnings=None):
    now=datetime.now(timezone.utc)
    sessions=[s for s in active if s.get('service')=='pppoe']
    locations=session_locations(sessions,vlans,hosts)
    by_login={}
    for session,location in zip(sessions,locations):
        by_login.setdefault(session.get('name',''),[]).append((session,location))
    clients=[]
    for secret in secrets:
        if secret.get('service','any') not in ('any','pppoe'):continue
        login=secret.get('name','')
        matches=by_login.pop(login,[])
        disabled=secret.get('disabled')=='true'
        clients.append(client_row(login,secret,matches,disabled,now))
    for login,matches in by_login.items():
        clients.append(client_row(login,{},matches,False,now))
    return {'ok':True,'source':'routeros','clients':clients,
            'plans':[{'id':p.get('.id',''), 'name':p.get('name',''), 'rateLimit':p.get('rate-limit',''),
                      'localAddress':p.get('local-address',''), 'remoteAddress':p.get('remote-address','')} for p in profiles if p.get('name') not in {'default', 'default-encryption'}],
            'logs':[{'time':l.get('time',''), 'type':l.get('topics',''), 'message':l.get('message','')} for l in reversed(logs)],
            'resource':resource,'warnings':warnings or [], 'sessionsCount':len(sessions),
            'message':'Dados reais do RouterOS. Acesso somente de leitura.'}

def client_row(login,secret,matches,disabled,now):
    session=matches[0][0] if matches else {}
    pon=matches[0][1] if len(matches)==1 else {}
    starts=[connection_time(s.get('uptime',''),now) for s,_ in matches]
    return {'id':secret.get('.id','active:'+login),'name':secret.get('comment') or login,'login':login,
            'plan':secret.get('profile',''), 'status':'bloqueado' if disabled else 'online' if matches else 'offline',
            'online':bool(matches),'sessionCount':len(matches),'ip':session.get('address',''),
            'uptime':session.get('uptime',''),'pon':pon.get('vlan'),'vlanId':pon.get('vlan_id'),
            'ponSource':pon.get('source','Não identificada'), 'createdAt':None,'blockedAt':None,'disconnectedAt':None,
            'connectedAt':max((s for s in starts if s),default=None),
            'origin':'Cadastro local' if secret else 'Sessão sem secret local (possível RADIUS)'}

def preserve_observations(previous,current):
    """Record transitions observed by this session, not claimed router timestamps."""
    old={c['id']:c for c in previous.get('clients',[])}
    for client in current.get('clients',[]):
        prior=old.get(client['id'])
        if not prior:continue
        for key in ('blockedAt','disconnectedAt'):
            client[key]=prior.get(key)
        if prior.get('online') and not client['online']:
            client['disconnectedAt']=current['fetchedAt']
        if prior.get('status')!='bloqueado' and client['status']=='bloqueado':
            client['blockedAt']=current['fetchedAt']
    return current
