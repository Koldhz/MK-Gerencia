"""Isolated restore rehearsal and representative normalization measurement."""
import json
import secrets
import shutil
import statistics
import tempfile
import time
from pathlib import Path
from accounts import Accounts
from cryptography.fernet import Fernet
from snapshot import normalize_snapshot

with tempfile.TemporaryDirectory() as directory:
    root=Path(directory);source=root/'source';source.mkdir();restored=root/'restored'
    accounts=Accounts(source/'accounts.db');activation=secrets.token_urlsafe(24);accounts.bootstrap(activation)
    password=secrets.token_hex(20)+'Az9!';accounts.change_password(1,'mkgerencia',password)
    accounts.set_provider('Provedor de teste');accounts.set_traffic_interface('ether1')
    key=Fernet.generate_key();(source/'credentials.key').write_bytes(key)
    secret=secrets.token_urlsafe(24);(source/'router.enc').write_bytes(Fernet(key).encrypt(json.dumps({'password':secret}).encode()))
    # All DB contexts are closed, equivalent to a stopped service backup.
    shutil.copytree(source,restored)
    recovered=Accounts(restored/'accounts.db')
    assert recovered.authenticate('admin',password) and not recovered.activation_required()
    assert recovered.provider()=='Provedor de teste' and recovered.traffic_interface()=='ether1'
    assert json.loads(Fernet((restored/'credentials.key').read_bytes()).decrypt((restored/'router.enc').read_bytes()))['password']==secret

clients=[{'.id':'*'+format(i,'X'),'name':'test-'+str(i),'profile':'Fiber','service':'pppoe'} for i in range(900)]
sessions=[{'name':'test-'+str(i),'service':'pppoe','uptime':'1d2h','address':'10.0.0.1'} for i in range(900)]
profiles=[{'name':'Fiber'}];logs=[{'topics':'info','message':'test','time':'12:00'}]*500
for _ in range(10):normalize_snapshot(clients,sessions,profiles,logs,[],[],{})
times=[]
for _ in range(100):
    start=time.perf_counter();snapshot=normalize_snapshot(clients,sessions,profiles,logs,[],[],{});times.append((time.perf_counter()-start)*1000)
assert len(snapshot['clients'])==900 and len(snapshot['logs'])==500
print(json.dumps({'restore':'PASS','workload':'900 local PPPoE, 900 active sessions, 500 logs; 10 warmups, 100 serial runs','median_ms':round(statistics.median(times),2),'p95_ms':round(sorted(times)[94],2),'max_ms':round(max(times),2),'snapshot_bytes':len(json.dumps(snapshot).encode()),'scope':'CPU normalization only, Windows Python; excludes network, TLS, RouterOS load and concurrent browsers'},ensure_ascii=False))
