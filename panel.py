"""Authenticated deployment entry point. Run one Gunicorn worker with threads behind TLS."""
import base64
import csv
import io
import json
import os
import re
import secrets
import ssl
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken
from flask import Flask, request, jsonify, send_from_directory, redirect, Response
from server import test_connection
from snapshot import preserve_observations
from accounts import Accounts
from domain_config import domain_name
from operations import Operations
import backup

VERSION = '0.8.0'
ADMIN_PATHS = {'/api/settings','/api/users','/api/client/password','/api/interfaces','/api/domain','/api/routers/manage','/api/monitor','/api/audit','/api/operations/settings'}
PAGES = {'app.js', 'features.js', 'management.js', 'operations.js', 'login.js', 'style.css', 'corporate.css', 'mk-logo.png', 'login-background.png'}


def create_app(config_dir=None, state_dir=None, reader=None, writer=None, demo=False):
    config = Path(config_dir or os.environ.get('MK_CONFIG_DIR', '/etc/mk-gerencia'))
    state = Path(state_dir or os.environ.get('MK_STATE_DIR', '/var/lib/mk-gerencia'))
    settings = json.loads((config / 'admin.json').read_text())
    origin = settings['origin']
    # Plain HTTP exists only for the synthetic demonstration, which never leaves loopback.
    if urlsplit(origin).scheme != 'https' and not (demo and urlsplit(origin).hostname == '127.0.0.1'):
        raise ValueError('HTTPS obrigatório.')
    domain = domain_name(settings['domain']) if settings.get('domain') else None
    allowed_hosts = {urlsplit(origin).netloc}
    if domain: allowed_hosts.add(domain)
    domain_status = Path('/var/lib/mk-gerencia-domain/status.json')
    def prefix(): return '/mkgerencia' if domain and request.host == domain else ''
    cipher = Fernet((config / 'credentials.key').read_bytes())
    accounts = Accounts(state / 'accounts.db')
    ops = Operations(state / 'operations.db')
    backups = state / 'backups'
    # The first router keeps the original file, so an older release still opens it after a rollback.
    def router_file(router_id): return state / ('router.enc' if router_id == 1 else f'router-{router_id}.enc')
    if router_file(1).exists() and not ops.router(1):
        ops.save_router(1, 'MikroTik principal')
        ops.set_traffic_interface(1, accounts.traffic_interface())
    app = Flask(__name__, static_folder=None)
    app.config.update(MAX_CONTENT_LENGTH=24576)
    lock = threading.RLock()
    router_locks, caches, restores = {}, {}, {}
    sessions, attempts = {}, []
    read = reader or (lambda data: test_connection(data, topology=True, authorized=True, ca_pem=data.get('ca_pem'), monitor_interface=data.get('traffic_interface')))
    write = writer or (lambda credentials, operation: test_connection(credentials, authorized=True, ca_pem=credentials.get('ca_pem'), operation=operation))
    root = Path(__file__).parent / 'web'

    def error(message, code=400):
        return jsonify(ok=False, error=message), code

    def router_lock(router_id):
        with lock: return router_locks.setdefault(router_id, threading.Lock())

    def router_cache(router_id):
        with lock: return caches.setdefault(router_id, {'snapshot': None, 'next': 0, 'manual_after': 0, 'error': None})

    def load_credentials(router_id):
        return json.loads(cipher.decrypt(router_file(router_id).read_bytes()))

    def store_credentials(router_id, credentials):
        temp = state / ('router.' + secrets.token_hex(8) + '.tmp')
        try:
            with temp.open('xb') as stream:
                os.chmod(temp, 0o600)
                stream.write(cipher.encrypt(json.dumps(credentials).encode())); stream.flush(); os.fsync(stream.fileno())
            os.replace(temp, router_file(router_id))
        finally:
            temp.unlink(missing_ok=True)

    def with_interface(router_id, credentials):
        router = ops.router(router_id)
        return {**credentials, 'traffic_interface': router['traffic_interface'] if router else ''}

    def active_routers():
        return [r for r in ops.routers() if router_file(r['id']).exists()]

    def failure(exc):
        """Public message and status. Internal details never reach the browser."""
        if isinstance(exc, ssl.SSLError):
            return 'Certificado recusado. Confira a CA, validade e SAN com o IP do MikroTik.', 400
        if isinstance(exc, OSError):
            return 'Não foi possível concluir. Confira rota, firewall e API-SSL; se persistir, consulte o administrador.', 502
        return 'Dados inválidos ou API recusou o acesso. Confira IP, porta, usuário, senha, certificado e permissões read/api.', 400

    def accept(router_id, snapshot):
        """Store a successful read in the cache and in the observed history."""
        cache = router_cache(router_id)
        snapshot['fetchedAt'] = datetime.now(timezone.utc).isoformat()
        if cache['snapshot']: snapshot = preserve_observations(cache['snapshot'], snapshot)
        rates = ops.observe(router_id, snapshot)
        previous = {i['name']: i for i in (cache['snapshot'] or {}).get('interfaces', [])}
        for item in snapshot.get('interfaces', []):
            old = previous.get(item['name'], {})
            item.update(rates.get(item['name']) or {'rx_bps': old.get('rx_bps'), 'tx_bps': old.get('tx_bps')})
        now = time.monotonic()
        cache.update(snapshot=snapshot, next=now + 20, manual_after=now + 3, error=None)

    def collect(router_id, force=False, wait=False):
        cache = router_cache(router_id)
        def fresh():
            now = time.monotonic()
            return (cache['snapshot'] is not None or cache['error']) and now < cache['next'] and (not force or now < cache['manual_after'])
        if fresh(): return
        if not router_lock(router_id).acquire(blocking=wait): return
        try:
            if fresh(): return
            try:
                accept(router_id, read(with_interface(router_id, load_credentials(router_id))))
            except (ValueError, TypeError, OSError, InvalidToken) as exc:
                now = time.monotonic()
                cache.update(error=failure(exc), next=now + 20, manual_after=now + 3)
                if ops.router(router_id): ops.fail(router_id, cache['error'][0])
        finally:
            router_lock(router_id).release()

    def merged():
        """Join the latest collection of every router. Ids carry the router: 'r2:*1A'."""
        routers = active_routers()
        many, now = len(routers) > 1, time.time()
        result = {'ok': True, 'source': 'routeros', 'clients': [], 'plans': [], 'logs': [], 'warnings': [], 'resource': {}, 'sessionsCount': 0,
                  'dhcp': {'available': False, 'leases': [], 'servers': [], 'pools': []}, 'routers': [], 'fetchedAt': None,
                  'message': 'Conexão salva. Atualização automática a cada 20 segundos.'}
        loaded = 0
        for router in routers:
            rid, cache = router['id'], router_cache(router['id'])
            snapshot, tag = cache['snapshot'], {'router': rid, 'routerName': router['name']}
            info = {'id': rid, 'name': router['name'], 'site': router['site'], 'silenced': router['silenced_until'] > now, 'silencedUntil': router['silenced_until'],
                    'error': cache['error'][0] if cache['error'] else '', 'fetchedAt': snapshot['fetchedAt'] if snapshot else None}
            result['routers'].append(info)
            if cache['error']: result['warnings'].append((router['name'] + ': ' if many else '') + 'sem coleta atual. ' + cache['error'][0])
            if not snapshot: continue
            loaded += 1
            last = ops.last_disconnections(rid)
            for client in snapshot['clients']:
                row = {**client, **tag, 'id': f"r{rid}:{client['id']}"}
                if not row['online'] and not row['disconnectedAt'] and row['login'] in last:
                    row['disconnectedAt'] = datetime.fromtimestamp(last[row['login']], timezone.utc).isoformat()
                result['clients'].append(row)
            result['plans'] += [{**plan, **tag, 'id': f"r{rid}:{plan.get('id', '')}"} for plan in snapshot['plans']]
            result['logs'] += [{**item, **tag} for item in snapshot['logs']]
            result['warnings'] += [(router['name'] + ': ' if many else '') + text for text in snapshot.get('warnings', [])]
            result['sessionsCount'] += snapshot.get('sessionsCount', 0)
            dhcp = snapshot.get('dhcp') or {}
            result['dhcp']['available'] |= bool(dhcp.get('available'))
            result['dhcp']['leases'] += [{**lease, **tag, 'id': f"r{rid}:{lease['id']}"} for lease in dhcp.get('leases', [])]
            for key in ('servers', 'pools'): result['dhcp'][key] += [{**item, **tag} for item in dhcp.get(key, [])]
            info.update(resource=snapshot.get('resource', {}), health=snapshot.get('health', {}), interfaces=snapshot.get('interfaces', []), traffic=snapshot.get('traffic'),
                        online=sum(c['online'] for c in snapshot['clients']), clients=len(snapshot['clients']))
            if not result['resource']: result.update(resource=info['resource'], traffic=info['traffic'])
            result['fetchedAt'] = min(filter(None, (result['fetchedAt'], snapshot['fetchedAt'])))
        return result, loaded

    def router_target(data):
        """Resolve the router from a prefixed id or the 'router' field; return the bare operation."""
        data = dict(data)
        chosen = data.pop('router', None)
        match = re.fullmatch(r'r(\d{1,9}):(.*)', data['id'], re.S) if isinstance(data.get('id'), str) else None
        if match: chosen, data['id'] = int(match[1]), match[2]
        routers = active_routers()
        if chosen in (None, '') and len(routers) == 1: return routers[0], data
        if isinstance(chosen, str) and chosen.isdigit(): chosen = int(chosen)
        router = next((r for r in routers if r['id'] == chosen), None)
        if routers and not router: raise ValueError('Selecione o MikroTik.')
        return router, data

    def target_name(router, data):
        snapshot = router_cache(router['id'])['snapshot'] or {}
        for row in snapshot.get('clients', []) + snapshot.get('plans', []) + (snapshot.get('dhcp') or {}).get('leases', []):
            if row.get('id') == data.get('id') and data.get('id'): return row.get('login') or row.get('mac') or row.get('name')
        return data.get('name') or data.get('mac') or data.get('id') or ''

    def audit(action, target='', router='', result='ok', detail='', user=None):
        user = user or current()['user']
        ops.log(user['username'], user['role'], router, action, target, result, detail)

    def number(name, default, low, high):
        try: value = int(request.args.get(name, default))
        except ValueError: value = default
        return max(low, min(value, high))

    def current():
        now = time.monotonic()
        with lock:
            for key in list(sessions):
                if sessions[key]['expires'] <= now:
                    sessions.pop(key)
                elif sessions[key].get('pending', {}).get('expires', now + 1) <= now:
                    sessions[key].pop('pending', None)
            session = sessions.get(request.cookies.get('mk_admin', ''))
            if session:
                user = accounts.get(session['user_id'])
                if not user or user['epoch'] != session['epoch']: return None
                session['user'] = user
            return session

    @app.before_request
    def protect():
        if request.host not in allowed_hosts:
            return error('Host inválido.', 403)
        if request.method == 'POST' and (request.headers.get('Origin') != urlsplit(origin).scheme+'://'+request.host or not request.is_json):
            return error('Origem ou formato inválido.', 403)
        if demo and request.path in {'/api/connection/test', '/api/connection/connect', '/api/domain'} and request.method == 'POST':
            return error('Indisponível na demonstração.', 403)
        public = {'/login', '/login.js', '/style.css', '/corporate.css', '/mk-logo.png', '/login-background.png', '/api/login', '/api/bootstrap-status'}
        if request.path not in public and not current():
            return error('Entre no painel novamente.', 401) if request.path.startswith('/api/') else redirect(prefix()+'/login')
        session = current()
        if session and request.path.startswith('/api/') and request.path not in {'/api/login','/api/logout','/api/me','/api/password'}:
            if session['user']['must_change']: return error('Troque a senha antes de continuar.', 403)
            admin_only = request.path in ADMIN_PATHS or request.path.startswith('/api/backup') or (request.path.startswith('/api/connection/') and not request.path.endswith('/refresh'))
            if admin_only and session['user']['role'] != 'admin': return error('Acesso exclusivo do administrador.', 403)

    @app.after_request
    def headers(response):
        response.headers.update({'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
            'Referrer-Policy': 'no-referrer', 'Permissions-Policy': 'camera=(), microphone=(), geolocation=()',
            'Content-Security-Policy': "default-src 'self'; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"})
        return response

    @app.errorhandler(413)
    def too_large(_): return error('Arquivo ou formulário muito grande.', 413)

    @app.get('/api/bootstrap-status')
    def bootstrap_status():
        return jsonify(ok=True, activation_required=accounts.activation_required())

    @app.post('/api/login')
    def login():
        data = request.get_json(silent=True)
        if not isinstance(data, dict): return error('Dados inválidos.')
        user, password = data.get('username'), data.get('password')
        if not isinstance(user, str) or not isinstance(password, str) or len(password) > 512:
            return error('Credenciais inválidas.', 401)
        # Global bound for this single-administrator installation, resistant to IP spoofing.
        with lock:
            now = time.monotonic()
            attempts[:] = [t for t in attempts if now - t < 60]
            if len(attempts) >= 5: return error('Muitas tentativas. Aguarde um minuto.', 429)
            attempts.append(now)
        activation = data.get('activation', '')
        if not isinstance(activation, str) or len(activation) > 256: return error('Credenciais inválidas.', 401)
        account = accounts.authenticate(user, password, activation)
        if not account:
            return error('Credenciais inválidas.', 401)
        token = secrets.token_urlsafe(32)
        with lock:
            current()
            if len(sessions) >= 8: sessions.pop(next(iter(sessions)))
            sessions[token] = {'expires': now + 8 * 3600, 'user_id': account['id'], 'epoch': account['epoch'], 'user': account}
        response = jsonify(ok=True, must_change=bool(account['must_change']))
        response.set_cookie('mk_admin', token, secure=not demo, httponly=True, samesite='Strict', max_age=8*3600, path=prefix() or '/')
        app.logger.info('Administrator login succeeded')
        return response

    @app.post('/api/logout')
    def logout():
        with lock: sessions.pop(request.cookies.get('mk_admin'), None)
        response = jsonify(ok=True)
        response.delete_cookie('mk_admin', secure=not demo, httponly=True, samesite='Strict', path=prefix() or '/')
        return response

    @app.get('/api/settings')
    def info():
        # Never send router credentials or the CA back to the browser.
        return jsonify(ok=True, saved=bool(active_routers()), origin=origin, version=VERSION, deployment=True)

    @app.route('/api/provider', methods=['GET','POST'])
    def provider():
        if request.method == 'GET': return jsonify(ok=True, name=accounts.provider())
        if current()['user']['role'] != 'admin': return error('Acesso exclusivo do administrador.', 403)
        data = request.get_json(silent=True)
        if not isinstance(data, dict): return error('Dados inválidos.')
        try: name = accounts.set_provider(data.get('name'))
        except ValueError as exc: return error(str(exc))
        audit('provedor-nome', name)
        return jsonify(ok=True, name=name)

    @app.route('/api/domain', methods=['GET','POST'])
    def domain_setup():
        if request.method == 'GET':
            status = json.loads(domain_status.read_text()) if domain_status.exists() else {'state':'idle'}
            return jsonify(ok=True, domain=domain, ip=urlsplit(origin).hostname, status=status)
        data=request.get_json(silent=True)
        if not isinstance(data,dict) or data.get('agree') is not True: return error('Confirme o domínio e os termos de emissão do certificado.')
        try: name=domain_name(data.get('domain'))
        except ValueError as exc: return error(str(exc))
        if domain and domain != name: return error('Já existe domínio configurado. Consulte o administrador da VM.')
        if domain_status.exists():
            status=json.loads(domain_status.read_text())
            if status.get('state')=='running' and time.time()-status.get('time',0)<360: return error('Configuração em andamento.',409)
        path=state/'domain-request.json'
        with lock:
            if path.exists():return error('Pedido já enviado. Aguarde.',409)
            temp=state/('domain-'+secrets.token_hex(8)+'.tmp')
            try:
                with temp.open('xb') as stream:
                    os.chmod(temp,0o600);stream.write(json.dumps({'domain':name,'agree':True}).encode());stream.flush();os.fsync(stream.fileno())
                os.replace(temp,path)
            finally:temp.unlink(missing_ok=True)
        app.logger.info('Domain setup requested by account %s', current()['user_id'])
        audit('dominio-configurar', name)
        return jsonify(ok=True, url='https://'+name+'/mkgerencia/', message='Pedido enviado. A configuração pode levar até cinco minutos.')

    @app.route('/api/interfaces', methods=['GET','POST'])
    def interfaces():
        data = request.get_json(silent=True) if request.method == 'POST' else {'router': request.args.get('router')}
        if not isinstance(data, dict): return error('Dados inválidos.')
        try: router, data = router_target(data)
        except ValueError as exc: return error(str(exc))
        if not router: return error('Conecte o MikroTik primeiro.', 409)
        if not router_lock(router['id']).acquire(timeout=5): return error('Consulta em andamento. Tente novamente.', 409)
        try:
            result = write(load_credentials(router['id']), {'action':'interface-list'})
            selected = router['traffic_interface']
            if request.method == 'POST':
                selected = data.get('name')
                if selected != '' and selected not in [i['name'] for i in result['interfaces']]: return error('Selecione uma interface existente.')
                ops.set_traffic_interface(router['id'], selected)
                if router['id'] == 1: accounts.set_traffic_interface(selected)
                router_cache(router['id'])['next'] = 0
                audit('interface-trafego', selected, router['name'])
            return jsonify(ok=True, interfaces=result['interfaces'], selected=selected)
        except ssl.SSLError: return error('Certificado TLS recusado.')
        except (ValueError, TypeError): return error('Não foi possível consultar as interfaces.')
        except (OSError, TimeoutError): return error('Consulta de interfaces indisponível.', 502)
        finally: router_lock(router['id']).release()

    @app.post('/api/client/password')
    def client_password():
        data = request.get_json(silent=True)
        if not isinstance(data, dict): return error('Dados inválidos.')
        try: router, data = router_target(data)
        except ValueError as exc: return error(str(exc))
        if not router: return error('Configure a conexão.', 409)
        if not router_lock(router['id']).acquire(timeout=5): return error('Consulta em andamento. Tente novamente.', 409)
        target, outcome = target_name(router, data), 'erro'
        try:
            result = write(load_credentials(router['id']), {'action':'client-password', 'id':data.get('id')})
            outcome = 'ok'
            app.logger.info('PPPoE password consulted by account %s', current()['user_id'])
            return jsonify(result)
        except ssl.SSLError: return error('Certificado TLS recusado.')
        except (ValueError, TypeError) as exc: return error(str(exc))
        except (OSError, TimeoutError): return error('Não foi possível consultar a senha.', 502)
        finally:
            router_lock(router['id']).release()
            audit('client-password', target, router['name'], outcome)

    @app.get('/api/me')
    def me():
        user = current()['user']
        return jsonify(ok=True, user={key:user[key] for key in ('id','username','role','must_change')})

    @app.post('/api/password')
    def password():
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or not isinstance(data.get('old'), str): return error('Dados inválidos.')
        user = current()['user']
        try: accounts.change_password(user['id'], data['old'], data.get('new'))
        except ValueError as exc: return error(str(exc))
        audit('senha-propria', user=user)
        # Epoch invalidates every session, including this one: reauthenticate with new password.
        response = jsonify(ok=True)
        response.delete_cookie('mk_admin', secure=not demo, httponly=True, samesite='Strict', path=prefix() or '/')
        app.logger.info('Account password changed')
        return response

    @app.route('/api/users', methods=['GET','POST'])
    def users():
        if request.method == 'GET': return jsonify(ok=True, users=accounts.list())
        data = request.get_json(silent=True)
        if not isinstance(data, dict): return error('Dados inválidos.')
        target = data.get('username') or next((u['username'] for u in accounts.list() if u['id'] == data.get('id')), '')
        try: accounts.manage(current()['user_id'], data)
        except (ValueError, TypeError) as exc: return error(str(exc))
        app.logger.info('Account administration action completed')
        audit('usuario-' + str(data.get('action')), target)
        return jsonify(ok=True)

    @app.post('/api/router/action')
    def router_action():
        data = request.get_json(silent=True)
        if not isinstance(data, dict): return error('Dados inválidos.')
        role = current()['user']['role']
        permitted = {'client-create','client-plan','client-disconnect'}
        if role == 'admin': permitted |= {'client-update','client-delete','plan-create','plan-update','plan-delete','dhcp-reserve','dhcp-create','dhcp-update','dhcp-remove'}
        if data.get('action') not in permitted: return error('Operação não permitida para sua conta.', 403)
        try: router, data = router_target(data)
        except ValueError as exc: return error(str(exc))
        if not router: return error('O administrador precisa configurar a conexão.', 409)
        if not router_lock(router['id']).acquire(timeout=5): return error('Consulta em andamento. Tente novamente.', 409)
        cache, target, outcome, detail = router_cache(router['id']), target_name(router, data), 'erro', ''
        try:
            result = write(load_credentials(router['id']), data)
            outcome = 'ok'
            app.logger.info('Router action %s by account %s', data['action'], current()['user_id'])
            return jsonify(result)
        except ssl.SSLError: return error('Certificado TLS recusado. Contate o administrador.')
        except (ValueError, TypeError) as exc:
            detail = str(exc)
            return error(detail)
        except (OSError, TimeoutError):
            outcome = 'não confirmado'
            return error('Resultado não confirmado. Atualize a lista e confira o cadastro antes de repetir.', 502)
        finally:
            cache.update(next=0, manual_after=0)
            router_lock(router['id']).release()
            audit(data['action'], target, router['name'], outcome, detail)

    def snapshot_response(message=None):
        snapshot, _ = merged()
        if message: snapshot['message'] = message
        if current()['user']['role'] != 'admin':
            snapshot['logs'] = []
            snapshot['warnings'] = [w for w in snapshot['warnings'] if 'Logs:' not in w]
        return jsonify(snapshot)

    @app.post('/api/connection/<action>')
    def connection(action):
        if action not in {'test', 'connect', 'refresh', 'disconnect'}: return error('Não encontrado.', 404)
        data = request.get_json(silent=True)
        if not isinstance(data, dict): return error('Dados inválidos.')
        session = current()
        if not session: return error('Sessão expirada.', 401)
        if action == 'refresh': return refresh(data.get('force') is True)
        if action == 'disconnect':
            try: router, _ = router_target({'router': data.get('router')})
            except ValueError as exc: return error(str(exc))
            if router:
                with router_lock(router['id']):
                    router_file(router['id']).unlink(missing_ok=True)
                    ops.remove_router(router['id'])
                    with lock: caches.pop(router['id'], None)
                audit('mikrotik-remover', router['name'], router['name'])
            with lock:
                for active in sessions.values(): active.pop('pending', None)
            app.logger.info('Router configuration removed')
            return jsonify(ok=True)
        try:
            now = time.monotonic()
            if action == 'test':
                session.pop('pending', None)
                credentials = {key: data.get(key, '') for key in ('host', 'username', 'password', 'ca_pem')}
                credentials['port'] = int(data.get('port', 8729))
                if any(not isinstance(value, str) for key, value in credentials.items() if key != 'port'):
                    return error('Dados inválidos.')
                if len(credentials['ca_pem']) > 16384 or 'PRIVATE KEY' in credentials['ca_pem']:
                    return error('Envie somente o certificado público da CA (PEM), sem chave privada.')
                routers = active_routers()
                chosen = data.get('router')
                if isinstance(chosen, str) and chosen.isdigit(): chosen = int(chosen)
                if chosen in (None, ''): chosen = routers[0]['id'] if len(routers) == 1 else 'new'
                known = next((r for r in routers if r['id'] == chosen), None)
                if chosen != 'new' and not known: return error('Selecione o MikroTik.')
                snapshot = read(credentials)
                ticket = secrets.token_urlsafe(32)
                session['pending'] = {'ticket': ticket, 'credentials': credentials, 'router': chosen,
                    'name': data.get('router_name') or (known['name'] if known else 'MikroTik principal' if not routers else 'MikroTik ' + credentials['host']),
                    'site': data.get('router_site', known['site'] if known else ''), 'expires': time.monotonic() + 120}
                return jsonify(ok=True, ticket=ticket, resource=snapshot.get('resource', {}),
                    message='Conexão aprovada: TLS, autenticação e consultas de clientes e planos. Clique em Salvar e usar.')
            pending = session.pop('pending', None)
            if not pending or pending['expires'] <= now or not isinstance(data.get('ticket'), str) or not secrets.compare_digest(data['ticket'], pending['ticket']):
                return error('Teste a conexão novamente antes de salvar.')
            # Confirm availability at save time; failed save preserves previous configuration.
            snapshot = read(pending['credentials'])
        except (ValueError, TypeError, OSError) as exc: return error(*failure(exc))
        try:
            with lock:
                fresh = 1 if not ops.rows('SELECT 1 FROM routers') else None
                router_id = ops.save_router(fresh if pending['router'] == 'new' else pending['router'], pending['name'], pending['site'])
        except ValueError as exc: return error(str(exc))
        with router_lock(router_id):
            store_credentials(router_id, pending['credentials'])
            with lock: caches.pop(router_id, None)
            accept(router_id, snapshot)
        app.logger.info('Router configuration saved after successful test')
        audit('mikrotik-salvar', pending['name'], pending['name'])
        return snapshot_response()

    def refresh(force=False):
        routers = active_routers()
        if not routers: return error('Configure a conexão com o MikroTik.', 404)
        if len(routers) == 1: collect(routers[0]['id'], force)
        else:
            with ThreadPoolExecutor(max_workers=4) as pool: list(pool.map(lambda r: collect(r['id'], force), routers))
        states = [router_cache(r['id']) for r in routers]
        if all(state['error'] for state in states): return error(*states[0]['error'])
        if not any(state['snapshot'] for state in states): return error('Consulta em andamento. Aguarde e tente novamente.', 409)
        return snapshot_response()

    @app.route('/api/routers/manage', methods=['POST'])
    def manage_router():
        data = request.get_json(silent=True)
        if not isinstance(data, dict): return error('Dados inválidos.')
        try:
            router, data = router_target(data)
            if not router: return error('MikroTik não encontrado.', 404)
            if data.get('action') == 'rename':
                ops.save_router(router['id'], data.get('name'), data.get('site', ''))
                audit('mikrotik-renomear', data['name'], router['name'])
            elif data.get('action') == 'silence':
                ops.silence(router['id'], data.get('hours'))
                audit('alertas-silenciar', f"{data['hours']} h", router['name'])
            else: return error('Operação inválida.')
        except ValueError as exc: return error(str(exc))
        return jsonify(ok=True)

    @app.route('/api/monitor', methods=['POST'])
    def monitor():
        data = request.get_json(silent=True)
        if not isinstance(data, dict): return error('Dados inválidos.')
        try:
            router, data = router_target(data)
            if not router: return error('Conecte o MikroTik primeiro.', 409)
            snapshot = router_cache(router['id'])['snapshot'] or {}
            enabled = data.get('enabled') is True
            if enabled and data.get('interface') not in [i['name'] for i in snapshot.get('interfaces', [])]: return error('Selecione uma interface existente.')
            ops.monitor(router['id'], data.get('interface'), enabled, data.get('capacity', 0))
            audit('interface-monitorar' if enabled else 'interface-ignorar', data['interface'], router['name'])
        except ValueError as exc: return error(str(exc))
        return jsonify(ok=True)

    @app.get('/api/monitoring')
    def monitoring():
        return jsonify(ok=True, routers={r['id']: ops.monitoring(r['id']) for r in active_routers()}, limits=ops.settings())

    @app.route('/api/operations/settings', methods=['GET','POST'])
    def operation_settings():
        if request.method == 'POST':
            data = request.get_json(silent=True)
            if not isinstance(data, dict): return error('Dados inválidos.')
            if data.get('backup_hours') and not ops.private('backup_passphrase'): return error('Defina a senha dos backups antes de agendar.')
            try: ops.save_settings(data)
            except ValueError as exc: return error(str(exc))
            audit('limites-alterar', ', '.join(sorted(data)))
        return jsonify(ok=True, settings=ops.settings())

    @app.get('/api/alerts')
    def alerts():
        names = {r['id']: r['name'] for r in ops.rows('SELECT id,name FROM routers')}
        found = ops.alerts(days=number('days', 30, 1, 730))
        for row in found: row['routerName'] = names.get(row['router_id'], '')
        return jsonify(ok=True, alerts=found, open=sum(row['end'] is None and not row['silenced'] for row in found))

    @app.get('/api/history')
    def history():
        names = {r['id']: r['name'] for r in ops.rows('SELECT id,name FROM routers')}
        router, days, page = number('router', 0, 0, 10 ** 9), number('days', 7, 1, 730), number('page', 1, 1, 10000)
        if request.args.get('kind') == 'events': rows = ops.events(router, days, page)
        else: rows = ops.history(router, request.args.get('search', '')[:128], days, page)
        for row in rows: row['routerName'] = names.get(row['router_id'], '')
        gaps = ops.gaps(router, days)
        for row in gaps: row['routerName'] = names.get(row['router_id'], '')
        return jsonify(ok=True, rows=rows, gaps=gaps, more=len(rows) == 50)

    @app.get('/api/audit')
    def audit_list():
        rows = ops.audit(request.args.get('search', '')[:128], number('days', 30, 1, 730), number('page', 1, 1, 10000))
        return jsonify(ok=True, rows=rows, more=len(rows) == 50)

    @app.post('/api/diagnostic')
    def diagnostic():
        data = request.get_json(silent=True)
        if not isinstance(data, dict): return error('Dados inválidos.')
        try: router, data = router_target(data)
        except ValueError as exc: return error(str(exc))
        if not router: return error('Conecte o MikroTik primeiro.', 409)
        snapshot = router_cache(router['id'])['snapshot'] or {}
        client = next((c for c in snapshot.get('clients', []) if c['id'] == data.get('id')), None)
        lease = next((l for l in (snapshot.get('dhcp') or {}).get('leases', []) if l['id'] == data.get('id')), None)
        subject = lease if data.get('kind') == 'dhcp' else client
        if not subject: return error('Cadastro não encontrado. Atualize a lista.', 404)
        # Only an address currently observed for this client can be pinged.
        ping = data.get('ping') is True and subject['online'] and bool(subject['ip'])
        login = subject.get('login', '')
        live = {'queue': None, 'ping': None}
        if ping or (client is subject and subject['online']):
            if not router_lock(router['id']).acquire(timeout=5): return error('Consulta em andamento. Tente novamente.', 409)
            try: live = write(load_credentials(router['id']), {'action': 'diagnose', 'login': login, 'address': subject['ip'], 'ping': ping})
            except (ValueError, TypeError, OSError) as exc: return error(*failure(exc))
            finally: router_lock(router['id']).release()
        session = next((s for s in snapshot.get('sessions', []) if login and s['login'] == login), {})
        plan = next((p for p in snapshot.get('plans', []) if p['name'] == subject.get('plan')), {})
        needles = [text.lower() for text in (login, subject.get('mac', ''), session.get('mac', '')) if text]
        logs = [l for l in snapshot.get('logs', []) if any(n in l.get('message', '').lower() for n in needles)][:20] if current()['user']['role'] == 'admin' else []
        rows = ops.history(router['id'], login, 30, exact=True) if login else []
        return jsonify(ok=True, router=router['name'], site=router['site'], fetchedAt=snapshot.get('fetchedAt'), stale=bool(router_cache(router['id'])['error']),
            mac=subject.get('mac') or session.get('mac', ''), interface=session.get('service') or subject.get('server', ''), planRate=plan.get('rateLimit', ''),
            queue=live.get('queue'), ping=live.get('ping'), logs=logs, sessions=rows[:10], disconnections=sum(r['ended'] is not None for r in rows))

    def csv_cell(value):
        # Neutralize spreadsheet formulas coming from names or comments.
        text = '' if value is None else str(value)
        return "'" + text if text[:1] in ('=', '+', '-', '@', '\t', '\r') else text

    @app.get('/api/reports')
    def reports():
        days = number('days', 7, 1, 730)
        online = [{'mikrotik': r['name'], 'local': r['site'], 'online': r.get('online'), 'offline': r['clients'] - r['online'] if 'clients' in r else None, 'coleta': r['fetchedAt']} for r in merged()[0]['routers']]
        return jsonify(ok=True, acessos=online, desconexoes=ops.report('desconexoes', days)[:20], quedas=ops.report('quedas', days)[:20])

    @app.get('/api/reports/<name>.csv')
    def report_csv(name):
        days = number('days', 7, 1, 730)
        if name == 'operacoes' and current()['user']['role'] != 'admin': return error('Acesso exclusivo do administrador.', 403)
        if name == 'acessos':
            rows = [{'mikrotik': c['routerName'], 'login': c['login'], 'nome': c['name'], 'plano': c['plan'], 'situacao': c['status'], 'ip': c['ip'], 'tempo_conectado': c['uptime']} for c in merged()[0]['clients']]
        else:
            try: rows = ops.report(name, days)
            except ValueError as exc: return error(str(exc), 404)
            for row in rows:
                for key in ('ultima', 'inicio', 'fim', 'horario'):
                    if row.get(key): row[key] = datetime.fromtimestamp(row[key]).astimezone().strftime('%Y-%m-%d %H:%M:%S %z')
        output = io.StringIO()
        if rows:
            writer_ = csv.writer(output, delimiter=';')
            writer_.writerow(rows[0])
            writer_.writerows([csv_cell(value) for value in row.values()] for row in rows)
        else: output.write('Nenhum registro no período.\r\n')
        return Response('\ufeff' + output.getvalue(), mimetype='text/csv; charset=utf-8', headers={'Content-Disposition': f'attachment; filename=mk-gerencia-{name}.csv'})

    # Backup and restore ---------------------------------------------------
    def saved_passphrase():
        token = ops.private('backup_passphrase')
        try: return cipher.decrypt(token.encode()).decode() if token else ''
        except InvalidToken: return ''

    def create_backup(passphrase, kind='mk-gerencia'):
        blob = backup.seal(backup.collect(accounts, ops, {r['id']: load_credentials(r['id']) for r in active_routers()}), passphrase, VERSION)
        backups.mkdir(mode=0o700, exist_ok=True)
        path = backups / f"{kind}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.mkb"
        temp = path.with_suffix('.tmp')
        try:
            with temp.open('wb') as stream:
                os.chmod(temp, 0o600); stream.write(blob); stream.flush(); os.fsync(stream.fileno())
            os.replace(temp, path)
        finally: temp.unlink(missing_ok=True)
        for old in sorted(backups.glob('mk-gerencia-*.mkb'))[:-ops.settings()['backup_keep']]: old.unlink(missing_ok=True)
        return path.name

    def backup_path(name):
        if not isinstance(name, str) or not backup.NAME.fullmatch(name) or not (backups / name).is_file(): raise ValueError('Backup não encontrado.')
        return backups / name

    @app.get('/api/backup')
    def backup_list():
        files = sorted(backups.glob('*.mkb'), key=lambda p: p.stat().st_mtime, reverse=True) if backups.exists() else []
        return jsonify(ok=True, files=[{'name': p.name, 'size': p.stat().st_size, 'time': p.stat().st_mtime} for p in files if backup.NAME.fullmatch(p.name)],
            passphrase=bool(saved_passphrase()), settings=ops.settings())

    @app.get('/api/backup/file/<name>')
    def backup_download(name):
        try: path = backup_path(name)
        except ValueError as exc: return error(str(exc), 404)
        audit('backup-baixar', name)
        return Response(path.read_bytes(), mimetype='application/octet-stream', headers={'Content-Disposition': 'attachment; filename=' + name})

    @app.post('/api/backup/<action>')
    def backup_action(action):
        data = request.get_json(silent=True)
        if not isinstance(data, dict): return error('Dados inválidos.')
        try:
            if action == 'passphrase':
                ops.private('backup_passphrase', cipher.encrypt(backup.check_passphrase(data.get('passphrase')).encode()).decode())
                audit('backup-senha')
                return jsonify(ok=True)
            if action == 'create':
                passphrase = saved_passphrase()
                if not passphrase: return error('Defina a senha dos backups primeiro.')
                name = create_backup(passphrase)
                audit('backup-criar', name)
                return jsonify(ok=True, name=name)
            if action == 'delete':
                backup_path(data.get('name')).unlink()
                audit('backup-apagar', data['name'])
                return jsonify(ok=True)
            if action == 'upload':
                # Small pieces respect the request limit already configured on nginx.
                part, offset = state / 'backup-upload.part', data.get('offset')
                chunk = base64.b64decode(data.get('data', ''), validate=True)
                with lock:
                    if offset == 0: part.unlink(missing_ok=True)
                    size = part.stat().st_size if part.exists() else 0
                    if offset != size or not chunk or size + len(chunk) > backup.MAX_FILE:
                        part.unlink(missing_ok=True)
                        return error('Envio interrompido ou arquivo acima de 32 MB. Envie novamente.')
                    with part.open('ab') as stream: stream.write(chunk)
                    os.chmod(part, 0o600)
                    if data.get('last') is not True: return jsonify(ok=True)
                    backups.mkdir(mode=0o700, exist_ok=True)
                    name = f"enviado-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.mkb"
                    os.replace(part, backups / name)
                audit('backup-enviar', name)
                return jsonify(ok=True, name=name)
            if action == 'check':
                payload = backup.unseal(backup_path(data.get('name')).read_bytes(), data.get('passphrase'))
                return jsonify(ok=True, summary=backup.summary(payload))
            if action == 'restore':
                if data.get('confirmation') != 'RESTAURAR': return error('Digite RESTAURAR para confirmar.')
                payload = backup.unseal(backup_path(data.get('name')).read_bytes(), data.get('passphrase'))
                user = current()['user']
                # The current state is always saved first, with the same passphrase the operator just typed.
                previous = create_backup(data['passphrase'], 'antes-da-restauracao')
                kept = ops.private('backup_passphrase')
                locks = [router_lock(r['id']) for r in active_routers()]
                for item in locks: item.acquire()
                try:
                    backup.restore(payload, accounts, ops)
                    for path in state.glob('router*.enc'): path.unlink()
                    for router_id, credentials in payload['credentials'].items(): store_credentials(int(router_id), credentials)
                    if kept: ops.private('backup_passphrase', kept)
                    with lock: caches.clear(); sessions.clear()
                finally:
                    for item in locks: item.release()
                audit('backup-restaurar', data['name'], detail='Estado anterior: ' + previous, user=user)
                return jsonify(ok=True, previous=previous)
        except ValueError as exc: return error(str(exc))
        except OSError: return error('Não foi possível gravar o arquivo no servidor.', 500)
        return error('Não encontrado.', 404)

    def tick(now=None):
        """One pass of the background work: collections due and the scheduled backup."""
        now = now or time.time()
        config = ops.settings()
        for router in active_routers():
            if now - (router['last_attempt'] or 0) >= config['interval']: collect(router['id'], wait=True)
        if config['backup_hours'] and saved_passphrase():
            last = max((p.stat().st_mtime for p in backups.glob('mk-gerencia-*.mkb')), default=0) if backups.exists() else 0
            if now - last >= config['backup_hours'] * 3600:
                name = create_backup(saved_passphrase())
                ops.log('sistema', 'automático', '', 'backup-criar', name)

    def background():
        while True:
            time.sleep(5)
            try: tick()
            except Exception as exc: app.logger.error('Background collection failed: %s', type(exc).__name__)

    app.extensions['mk'] = {'tick': tick, 'operations': ops}
    # Injected readers mean tests; the demonstration also wants the observed history to grow.
    if reader is None or demo: threading.Thread(target=background, daemon=True).start()

    def html_page(name):
        html=(root/name).read_text(encoding='utf-8-sig')
        if demo: html = html.replace('<html lang="pt-BR">', '<html lang="pt-BR" data-mode="demo">', 1)
        return Response(html.replace('<head>','<head><base href="'+prefix()+'/">',1),mimetype='text/html')

    @app.get('/')
    def home(): return html_page('index.html')

    @app.get('/login')
    def login_page(): return html_page('login.html')

    @app.get('/<name>')
    def assets(name):
        if name not in PAGES:
            return error('Não encontrado.', 404)
        return send_from_directory(root, name)

    return app
