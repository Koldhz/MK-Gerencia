"""Demonstration with synthetic data: loopback only, temporary state, no router or network access."""
import logging
import os
import random
import secrets
import tempfile
import threading
import time
from pathlib import Path
from cryptography.fernet import Fernet
from werkzeug.serving import make_server
from accounts import Accounts
from panel import create_app
from router_actions import execute
from server import collect_snapshot
from simulator import FakeRouter
import json

PORT = int(os.environ.get('MK_DEMO_PORT', '8087'))
ROUTERS = {'192.0.2.1': ('CCR Centro', 'POP Centro', dict(seed=1, name='CCR2004', clients=64, leases=18, network='100.64')),
           '192.0.2.2': ('RB Bairro Novo', 'POP Bairro Novo', dict(seed=2, name='RB5009', clients=28, leases=9, network='100.65'))}


def build(directory, password):
    root = Path(directory)
    config, state = root / 'config', root / 'state'
    config.mkdir(); state.mkdir()
    key = Fernet.generate_key()
    (config / 'credentials.key').write_bytes(key)
    (config / 'admin.json').write_text(json.dumps({'origin': f'http://127.0.0.1:{PORT}'}))
    accounts = Accounts(state / 'accounts.db')
    accounts.bootstrap(secrets.token_urlsafe(24))
    accounts.change_password(1, 'mkgerencia', password)
    accounts.set_provider('Provedor Demonstração')
    routers = {host: FakeRouter(**options) for host, (_, _, options) in ROUTERS.items()}

    def read(credentials):
        router = routers[credentials['host']]
        return collect_snapshot(router, router.command('/system/resource/print')[0], credentials.get('traffic_interface') or 'ether1-uplink')

    def write(credentials, operation):
        return execute(routers[credentials['host']], operation)

    app = create_app(config, state, read, write, demo=True)
    ops = app.extensions['mk']['operations']
    for number, (host, (name, site, _)) in enumerate(ROUTERS.items(), 1):
        ops.save_router(number, name, site)
        ops.set_traffic_interface(number, 'ether1-uplink')
        saved = Fernet(key).encrypt(json.dumps({'host': host, 'port': 8729, 'username': 'demo', 'password': 'demo', 'ca_pem': ''}).encode())
        (state / ('router.enc' if number == 1 else f'router-{number}.enc')).write_bytes(saved)
        ops.monitor(number, 'ether1-uplink', True, 100)
    ops.save_settings({'interval': 30})
    return app, routers


def activity(routers):
    """Occasional connections and one simulated collective outage, so every screen has something to show."""
    centro, dropped = routers['192.0.2.1'], []
    started, step = time.time(), 0
    while True:
        time.sleep(15)
        step += 1
        for router in routers.values():
            router.cpu = random.randint(8, 35)
        if step % 4 == 1:
            login = random.choice([r['name'] for r in centro.tables['/ppp/active']])
            centro.disconnect(login); centro.log('pppoe,ppp,info', f'<pppoe-{login}>: terminating... - peer is not responding')
            centro.connect(login)
        if step % 24 == 6:
            north = {r['user'] for r in centro.tables['/interface/pppoe-server'] if r['service'] == 'norte'}
            dropped = sorted(north)
            for name in dropped: centro.disconnect(name)
        elif step % 24 == 14:
            for name in dropped: centro.connect(name)
            dropped = []


if __name__ == '__main__':
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    password = secrets.token_hex(6) + 'Aa1!'
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        app, routers = build(directory, password)
        threading.Thread(target=activity, args=(routers,), daemon=True).start()
        print(f'Demonstração com dados fictícios: http://127.0.0.1:{PORT}\nUsuário: admin\nSenha desta execução: {password}\nCtrl+C encerra e apaga tudo.', flush=True)
        try: make_server('127.0.0.1', PORT, app, threaded=True).serve_forever()
        except KeyboardInterrupt: pass
