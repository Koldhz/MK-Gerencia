"""Authenticated deployment entry point. Run one Gunicorn worker with threads behind TLS."""
import json
import os
import secrets
import ssl
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.fernet import Fernet
from flask import Flask, request, jsonify, send_from_directory, redirect, Response
from server import test_connection
from snapshot import preserve_observations
from accounts import Accounts
from domain_config import domain_name


def create_app(config_dir=None, state_dir=None, reader=None, writer=None):
    config = Path(config_dir or os.environ.get('MK_CONFIG_DIR', '/etc/mk-gerencia'))
    state = Path(state_dir or os.environ.get('MK_STATE_DIR', '/var/lib/mk-gerencia'))
    settings = json.loads((config / 'admin.json').read_text())
    origin = settings['origin']
    if urlsplit(origin).scheme != 'https':
        raise ValueError('HTTPS obrigatório.')
    domain = domain_name(settings['domain']) if settings.get('domain') else None
    allowed_hosts = {urlsplit(origin).netloc}
    if domain: allowed_hosts.add(domain)
    domain_status = Path('/var/lib/mk-gerencia-domain/status.json')
    def prefix(): return '/mkgerencia' if domain and request.host == domain else ''
    cipher = Fernet((config / 'credentials.key').read_bytes())
    saved = state / 'router.enc'
    accounts = Accounts(state / 'accounts.db')
    app = Flask(__name__, static_folder=None)
    app.config.update(MAX_CONTENT_LENGTH=24576)
    lock = threading.RLock()
    router_lock = threading.Lock()
    sessions, attempts = {}, []
    cache = {'snapshot': None, 'next': 0}
    read = reader or (lambda data: test_connection(data, topology=True, authorized=True, ca_pem=data.get('ca_pem'), monitor_interface=accounts.traffic_interface()))
    write = writer or (lambda credentials, operation: test_connection(credentials, authorized=True, ca_pem=credentials.get('ca_pem'), operation=operation))
    root = Path(__file__).parent / 'web'

    def error(message, code=400):
        return jsonify(ok=False, error=message), code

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
        if request.method == 'POST' and (request.headers.get('Origin') != 'https://'+request.host or not request.is_json):
            return error('Origem ou formato inválido.', 403)
        public = {'/login', '/login.js', '/style.css', '/corporate.css', '/mk-logo.png', '/login-background.png', '/api/login', '/api/bootstrap-status'}
        if request.path not in public and not current():
            return error('Entre no painel novamente.', 401) if request.path.startswith('/api/') else redirect(prefix()+'/login')
        session = current()
        if session and request.path.startswith('/api/') and request.path not in {'/api/login','/api/logout','/api/me','/api/password'}:
            if session['user']['must_change']: return error('Troque a senha antes de continuar.', 403)
            admin_only = request.path in {'/api/settings','/api/users','/api/client/password','/api/interfaces','/api/domain'} or (request.path.startswith('/api/connection/') and not request.path.endswith('/refresh'))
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
        response.set_cookie('mk_admin', token, secure=True, httponly=True, samesite='Strict', max_age=8*3600, path=prefix() or '/')
        app.logger.info('Administrator login succeeded')
        return response

    @app.post('/api/logout')
    def logout():
        with lock: sessions.pop(request.cookies.get('mk_admin'), None)
        response = jsonify(ok=True)
        response.delete_cookie('mk_admin', secure=True, httponly=True, samesite='Strict', path=prefix() or '/')
        return response

    @app.get('/api/settings')
    def info():
        # Never send router credentials or the CA back to the browser.
        return jsonify(ok=True, saved=saved.exists(), origin=origin, deployment=True)

    @app.route('/api/provider', methods=['GET','POST'])
    def provider():
        if request.method == 'GET': return jsonify(ok=True, name=accounts.provider())
        if current()['user']['role'] != 'admin': return error('Acesso exclusivo do administrador.', 403)
        data = request.get_json(silent=True)
        if not isinstance(data, dict): return error('Dados inválidos.')
        try: return jsonify(ok=True, name=accounts.set_provider(data.get('name')))
        except ValueError as exc: return error(str(exc))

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
        return jsonify(ok=True, url='https://'+name+'/mkgerencia/', message='Pedido enviado. A configuração pode levar até cinco minutos.')

    @app.route('/api/interfaces', methods=['GET','POST'])
    def interfaces():
        if not saved.exists(): return error('Conecte o MikroTik primeiro.', 409)
        if not router_lock.acquire(blocking=False): return error('Consulta em andamento. Tente novamente.', 409)
        try:
            result = write(json.loads(cipher.decrypt(saved.read_bytes())), {'action':'interface-list'})
            if request.method == 'POST':
                data = request.get_json(silent=True)
                if not isinstance(data, dict): return error('Dados inválidos.')
                name = data.get('name')
                if name != '' and name not in [i['name'] for i in result['interfaces']]: return error('Selecione uma interface existente.')
                accounts.set_traffic_interface(name)
                cache['next'] = 0
            return jsonify(ok=True, interfaces=result['interfaces'], selected=accounts.traffic_interface())
        except ssl.SSLError: return error('Certificado TLS recusado.')
        except (ValueError, TypeError): return error('Não foi possível consultar as interfaces.')
        except (OSError, TimeoutError): return error('Consulta de interfaces indisponível.', 502)
        finally: router_lock.release()

    @app.post('/api/client/password')
    def client_password():
        data = request.get_json(silent=True)
        if not isinstance(data, dict): return error('Dados inválidos.')
        if not saved.exists(): return error('Configure a conexão.', 409)
        if not router_lock.acquire(blocking=False): return error('Consulta em andamento. Tente novamente.', 409)
        try:
            result = write(json.loads(cipher.decrypt(saved.read_bytes())), {'action':'client-password', 'id':data.get('id')})
            app.logger.info('PPPoE password consulted by account %s', current()['user_id'])
            return jsonify(result)
        except ssl.SSLError: return error('Certificado TLS recusado.')
        except (ValueError, TypeError) as exc: return error(str(exc))
        except (OSError, TimeoutError): return error('Não foi possível consultar a senha.', 502)
        finally: router_lock.release()

    @app.get('/api/me')
    def me():
        user = current()['user']
        return jsonify(ok=True, user={key:user[key] for key in ('id','username','role','must_change')})

    @app.post('/api/password')
    def password():
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or not isinstance(data.get('old'), str): return error('Dados inválidos.')
        try: accounts.change_password(current()['user_id'], data['old'], data.get('new'))
        except ValueError as exc: return error(str(exc))
        # Epoch invalidates every session, including this one: reauthenticate with new password.
        response = jsonify(ok=True)
        response.delete_cookie('mk_admin', secure=True, httponly=True, samesite='Strict', path=prefix() or '/')
        app.logger.info('Account password changed')
        return response

    @app.route('/api/users', methods=['GET','POST'])
    def users():
        if request.method == 'GET': return jsonify(ok=True, users=accounts.list())
        data = request.get_json(silent=True)
        if not isinstance(data, dict): return error('Dados inválidos.')
        try: accounts.manage(current()['user_id'], data)
        except (ValueError, TypeError) as exc: return error(str(exc))
        app.logger.info('Account administration action completed')
        return jsonify(ok=True)

    @app.post('/api/router/action')
    def router_action():
        data = request.get_json(silent=True)
        if not isinstance(data, dict): return error('Dados inválidos.')
        role = current()['user']['role']
        permitted = {'client-create','client-plan','client-disconnect'} if role == 'technician' else {'client-create','client-plan','client-disconnect','client-update','client-delete','plan-create','plan-update','plan-delete'}
        if data.get('action') not in permitted: return error('Operação não permitida para sua conta.', 403)
        if not saved.exists(): return error('O administrador precisa configurar a conexão.', 409)
        if not router_lock.acquire(blocking=False): return error('Consulta em andamento. Tente novamente.', 409)
        try:
            result = write(json.loads(cipher.decrypt(saved.read_bytes())), data)
            cache['next'] = 0
            app.logger.info('Router action %s by account %s', data['action'], current()['user_id'])
            return jsonify(result)
        except ssl.SSLError: return error('Certificado TLS recusado. Contate o administrador.')
        except (ValueError, TypeError) as exc:
            cache['next'] = 0
            return error(str(exc))
        except (OSError, TimeoutError):
            cache['next'] = 0
            return error('Resultado não confirmado. Atualize a lista e confira o cadastro antes de repetir.', 502)
        finally: router_lock.release()

    def snapshot_response(snapshot):
        if current()['user']['role'] != 'admin':
            snapshot = dict(snapshot)
            snapshot['logs'] = []
            snapshot['warnings'] = [w for w in snapshot.get('warnings',[]) if not w.startswith('Logs')]
        return jsonify(snapshot)

    @app.post('/api/connection/<action>')
    def connection(action):
        if action not in {'test', 'connect', 'refresh', 'disconnect'}: return error('Não encontrado.', 404)
        data = request.get_json(silent=True)
        if not isinstance(data, dict): return error('Dados inválidos.')
        session = current()
        if not session: return error('Sessão expirada.', 401)
        # Serializes tests/config replacement and polling; never overlapping router requests.
        if not router_lock.acquire(blocking=False): return error('Consulta em andamento. Aguarde e tente novamente.', 409)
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
                snapshot = read(credentials)
                ticket = secrets.token_urlsafe(32)
                session['pending'] = {'ticket': ticket, 'credentials': credentials,
                    'expires': time.monotonic() + 120}
                return jsonify(ok=True, ticket=ticket, resource=snapshot.get('resource', {}),
                    message='Conexão aprovada: TLS, autenticação e consultas de clientes e planos. Clique em Salvar e usar.')
            if action == 'connect':
                pending = session.pop('pending', None)
                if not pending or pending['expires'] <= now or not isinstance(data.get('ticket'), str) or not secrets.compare_digest(data['ticket'], pending['ticket']):
                    return error('Teste a conexão novamente antes de salvar.')
                # Confirm availability at save time; failed save preserves previous configuration.
                snapshot = read(pending['credentials'])
                encrypted = cipher.encrypt(json.dumps(pending['credentials']).encode())
                temp = state / ('router.' + secrets.token_hex(8) + '.tmp')
                try:
                    with temp.open('xb') as stream:
                        os.chmod(temp, 0o600)
                        stream.write(encrypted); stream.flush(); os.fsync(stream.fileno())
                    os.replace(temp, saved)
                finally:
                    temp.unlink(missing_ok=True)
                app.logger.info('Router configuration saved after successful test')
                cache['snapshot'] = None
            elif action == 'disconnect':
                saved.unlink(missing_ok=True)
                cache.update(snapshot=None, next=0)
                with lock:
                    for active in sessions.values(): active.pop('pending', None)
                app.logger.info('Router configuration removed')
                return jsonify(ok=True)
            else:
                if not saved.exists(): return error('Configure a conexão com o MikroTik.', 404)
                force = data.get('force') is True
                if now < cache['next'] and cache['snapshot'] is not None and (not force or now < cache.get('manual_after',0)): return snapshot_response(cache['snapshot'])
                snapshot = read(json.loads(cipher.decrypt(saved.read_bytes())))
            snapshot['fetchedAt'] = datetime.now(timezone.utc).isoformat()
            snapshot = preserve_observations(cache['snapshot'], snapshot) if cache['snapshot'] else snapshot
            snapshot['message'] = 'Conexão salva. Atualização automática a cada 20 segundos.'
            cache.update(snapshot=snapshot, next=time.monotonic() + 20, manual_after=time.monotonic() + 3)
            return snapshot_response(snapshot)
        except ssl.SSLError:
            return error('Certificado recusado. Confira a CA, validade e SAN com o IP do MikroTik.')
        except (ValueError, TypeError):
            return error('Dados inválidos ou API recusou o acesso. Confira IP, porta, usuário, senha, certificado e permissões read/api.')
        except (OSError, TimeoutError):
            return error('Não foi possível concluir. Confira rota, firewall e API-SSL; se persistir, consulte o administrador.', 502)
        finally:
            router_lock.release()

    def html_page(name):
        html=(root/name).read_text(encoding='utf-8-sig')
        return Response(html.replace('<head>','<head><base href="'+prefix()+'/">',1),mimetype='text/html')

    @app.get('/')
    def home(): return html_page('index.html')

    @app.get('/login')
    def login_page(): return html_page('login.html')

    @app.get('/<name>')
    def assets(name):
        if name not in {'app.js', 'features.js', 'management.js', 'login.js', 'style.css', 'corporate.css', 'mk-logo.png', 'login-background.png'}:
            return error('Não encontrado.', 404)
        return send_from_directory(root, name)

    return app
