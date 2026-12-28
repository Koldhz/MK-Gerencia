"""Local-only preview and allowlisted RouterOS TLS connection test. No router writes."""
import ipaddress
import json
import os
import socket
import ssl
import struct
import time
import threading
from http.cookies import SimpleCookie, CookieError
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from snapshot import normalize_snapshot, uptime_seconds
from network import normalize_dhcp, normalize_health, normalize_interfaces, normalize_sessions
from live_sessions import LIVE, SessionExpired, cleanup_loop

ROOT = Path(__file__).parent / 'web'
PORT = int(os.environ.get('MK_PORT', '8086'))

class RouterCommandError(ValueError):
    pass

def encode_length(n):
    if n < 0x80: return bytes([n])
    if n < 0x4000: return struct.pack('!H', n | 0x8000)
    if n < 0x200000: return (n | 0xC00000).to_bytes(3, 'big')
    if n < 0x10000000: return struct.pack('!I', n | 0xE0000000)
    return b'\xf0' + struct.pack('!I', n)

class RouterAPI:
    def __init__(self, sock):
        self.sock = sock
        self.deadline = time.monotonic() + 15
        self.bytes_read = 0

    def read(self, n):
        self.bytes_read += n
        if self.bytes_read > 4 * 1024 * 1024:
            raise ValueError('Resposta excedeu o limite total.')
        out = b''
        while len(out) < n:
            remaining = self.deadline - time.monotonic()
            if remaining <= 0: raise TimeoutError()
            self.sock.settimeout(min(remaining, 5))
            part = self.sock.recv(n - len(out))
            if not part: raise ValueError('Conexão encerrada pelo roteador.')
            out += part
        return out

    def word(self):
        first = self.read(1)[0]
        if first < 0x80: n = first
        elif first < 0xC0: n = ((first & 0x3F) << 8) | int.from_bytes(self.read(1), 'big')
        elif first < 0xE0: n = ((first & 0x1F) << 16) | int.from_bytes(self.read(2), 'big')
        elif first < 0xF0: n = ((first & 0x0F) << 24) | int.from_bytes(self.read(3), 'big')
        elif first == 0xF0: n = int.from_bytes(self.read(4), 'big')
        else: raise ValueError('Resposta API inválida.')
        if n > 65536: raise ValueError('Resposta excedeu o limite.')
        return self.read(n).decode('utf-8', errors='replace') if n else ''

    def command(self, *words):
        payload = b''
        for word in words:
            raw = word.encode()
            payload += encode_length(len(raw)) + raw
        self.sock.sendall(payload + b'\0')
        rows = []
        failed = False
        for _ in range(5001):
            sentence = []
            for _ in range(64):
                word = self.word()
                if not word: break
                sentence.append(word)
            else: raise ValueError('Resposta excedeu o limite.')
            if not sentence: continue
            if sentence[0] == '!fatal': raise OSError('Conexão API encerrada.')
            if sentence[0] == '!trap':
                failed = True
                continue
            if sentence[0] == '!done':
                if failed: raise RouterCommandError('API recusou a operação. Confira usuário e permissões.')
                if any(w.startswith('=ret=') for w in sentence):
                    raise ValueError('Login legado não suportado. Requer RouterOS 6.43 ou posterior.')
                return rows
            if sentence[0] == '!re':
                rows.append(dict(w[1:].split('=', 1) for w in sentence[1:] if w.startswith('=') and '=' in w[1:]))
        raise ValueError('Resposta excedeu o limite.')

def collect_snapshot(api, resource, monitor_interface=None):
    """All reads of one collection. Works on any object with RouterAPI.command."""
    secrets = api.command('/ppp/secret/print', '=.proplist=.id,name,profile,service,disabled,comment')
    sessions = api.command('/ppp/active/print', '=.proplist=name,service,caller-id,address,uptime', '?service=pppoe')
    profiles = api.command('/ppp/profile/print', '=.proplist=.id,name,rate-limit,local-address,remote-address')
    warnings, missing = [], set()
    def optional(path, properties, label, *query):
        try: return api.command(path, '=.proplist=' + properties, *query)
        except RouterCommandError:
            missing.add(label)
            message = label + ': leitura indisponível ou sem permissão.'
            if message not in warnings: warnings.append(message)
            return []
    logs = optional('/log/print', 'time,topics,message', 'Logs')
    leases = optional('/ip/dhcp-server/lease/print', '.id,address,active-address,mac-address,active-mac-address,host-name,server,active-server,status,expires-after,last-seen,dynamic,disabled,comment', 'DHCP')
    dhcp_servers = optional('/ip/dhcp-server/print', 'name,interface,address-pool,lease-time,disabled', 'DHCP')
    pools = optional('/ip/pool/print', 'name,ranges', 'Pools de endereços')
    # Dynamic per-client interfaces are excluded on the router to keep the answer small.
    interfaces = optional('/interface/print', 'name,type,comment,running,disabled,rx-byte,tx-byte,rx-error,tx-error,rx-drop,tx-drop', 'Interfaces', '?type=pppoe-in', '?#!')
    tunnels = optional('/interface/pppoe-server/print', 'user,service', 'Servidores PPPoE')
    pppoe_servers = optional('/interface/pppoe-server/server/print', 'service-name,interface', 'Servidores PPPoE')
    snapshot = normalize_snapshot(secrets,sessions,profiles,logs,[],[],resource,warnings)
    snapshot['dhcp'] = normalize_dhcp(leases, dhcp_servers, pools, sessions, 'DHCP' not in missing)
    snapshot['interfaces'] = normalize_interfaces(interfaces)
    snapshot['health'] = normalize_health(resource)
    snapshot['sessions'] = normalize_sessions(sessions, tunnels, pppoe_servers)
    snapshot['routerUptime'] = uptime_seconds(resource.get('uptime', ''))
    if monitor_interface:
        from router_actions import read_traffic
        try: snapshot['traffic'] = read_traffic(api, monitor_interface)
        except (ValueError, KeyError):
            snapshot['traffic'] = {'interface':monitor_interface, 'rx_bps':None, 'tx_bps':None}
            warnings.append('Tráfego indisponível. Confira a interface em Configurações.')
    return snapshot

def test_connection(data, topology=False, *, authorized=False, ca_pem=None, operation=None, monitor_interface=None):
    host = str(ipaddress.ip_address(data.get('host', '')))
    port = int(data.get('port', 8729))
    allowed = {x.strip() for x in os.environ.get('MK_ALLOWED_TARGETS', '').split(',') if x.strip()}
    address = ipaddress.ip_address(host)
    forbidden = address.is_loopback or address.is_link_local or address.is_multicast or address.is_unspecified or address.is_reserved
    if isinstance(address, ipaddress.IPv6Address):
        forbidden = forbidden or address.ipv4_mapped is not None
    if authorized and forbidden:
        raise ValueError('Endereço de destino não permitido.')
    if not 1 <= port <= 65535:
        raise ValueError('Porta inválida.')
    if not authorized and f'{host}:{port}' not in allowed:
        raise ValueError('Destino não autorizado no servidor. Configure MK_ALLOWED_TARGETS com IP:porta da VPN.')
    user, password = data.get('username', ''), data.get('password', '')
    if not isinstance(user, str) or not isinstance(password, str) or not 1 <= len(user) <= 128 or not 1 <= len(password) <= 512:
        raise ValueError('Informe usuário e senha válidos.')
    context = ssl.create_default_context(cafile=None if authorized else os.environ.get('MK_CA_FILE') or None)
    if ca_pem:
        context.load_verify_locations(cadata=ca_pem)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    with socket.create_connection((host, port), timeout=5) as raw:
        with context.wrap_socket(raw, server_hostname=host) as secure:
            api = RouterAPI(secure)
            api.command('/login', '=name=' + user, '=password=' + password)
            if operation is not None:
                from router_actions import execute
                return execute(api, operation)
            rows = api.command('/system/resource/print', '=.proplist=version,board-name,uptime,cpu-load,free-memory,total-memory')
            if topology:
                return collect_snapshot(api, rows[0] if rows else {}, monitor_interface)
    if not rows: raise ValueError('Sem dados de identificação na resposta.')
    return {'ok': True, 'resource': rows[0], 'message': 'API autenticada com TLS validado. Conecte o monitoramento para carregar o painel.'}

class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, *_): pass

    def reply(self, status, body, content_type='application/json; charset=utf-8', cookie=None):
        raw = json.dumps(body, ensure_ascii=False).encode() if isinstance(body, dict) else body
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(raw)))
        self.send_header('Cache-Control', 'no-store')
        if cookie is not None:
            self.send_header('Set-Cookie', cookie)
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Permissions-Policy', 'camera=(), microphone=(), geolocation=()')
        self.send_header('Content-Security-Policy', "default-src 'self'; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(raw)

    def valid_host(self):
        return self.headers.get('Host') in (f'127.0.0.1:{PORT}', f'localhost:{PORT}')

    def live_token(self):
        try:
            cookies = SimpleCookie(self.headers.get('Cookie', ''))
            return cookies['mk_live'].value if 'mk_live' in cookies else None
        except CookieError:
            return None

    def do_GET(self):
        if not self.valid_host(): return self.reply(403, {'error': 'Host inválido.'})
        files = {'/': ('index.html', 'text/html; charset=utf-8'), '/app.js': ('app.js', 'text/javascript; charset=utf-8'), '/style.css': ('style.css', 'text/css; charset=utf-8')}
        files.update({'/corporate.css': ('corporate.css', 'text/css; charset=utf-8'), '/mk-logo.png': ('mk-logo.png', 'image/png'), '/login-background.png': ('login-background.png', 'image/png')})
        files['/management.js'] = ('management.js', 'text/javascript; charset=utf-8')
        files['/operations.js'] = ('operations.js', 'text/javascript; charset=utf-8')
        files['/features.js'] = ('features.js', 'text/javascript; charset=utf-8')
        item = files.get(self.path.split('?')[0])
        if not item: return self.reply(404, {'error': 'Não encontrado.'})
        self.reply(200, (ROOT / item[0]).read_bytes(), item[1])

    def do_POST(self):
        origin = self.headers.get('Origin')
        if not self.valid_host() or origin not in (f'http://127.0.0.1:{PORT}', f'http://localhost:{PORT}'):
            return self.reply(403, {'error': 'Origem não autorizada.'})
        if self.path not in ('/api/connection/test', '/api/connection/connect', '/api/connection/refresh', '/api/connection/disconnect'): return self.reply(404, {'error': 'Não encontrado.'})
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size < 4096: raise ValueError('Requisição inválida.')
            self.connection.settimeout(5)
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict): raise ValueError('Requisição inválida.')
            if self.path.endswith('/disconnect'):
                LIVE.stop(self.live_token())
                return self.reply(200, {'ok': True}, cookie='mk_live=; HttpOnly; SameSite=Strict; Path=/api/connection; Max-Age=0')
            if self.path.endswith('/refresh'):
                return self.reply(200, LIVE.refresh(self.live_token(), lambda credentials: test_connection(credentials, topology=True)))
            result = test_connection(data, topology=self.path.endswith('/connect'))
            if self.path.endswith('/connect'):
                token, result = LIVE.start(data, result, self.live_token())
                return self.reply(200, result, cookie=f'mk_live={token}; HttpOnly; SameSite=Strict; Path=/api/connection; Max-Age=1800')
            self.reply(200, result)
        except SessionExpired as exc:
            self.reply(401, {'error': str(exc)})
        except ssl.SSLError:
            self.reply(400, {'error': 'Falha TLS. Configure certificado válido no api-ssl, CA confiável e IP no SAN do certificado.'})
        except (ValueError, TypeError) as exc:
            self.reply(400, {'error': str(exc) if isinstance(exc, ValueError) and not isinstance(exc, json.JSONDecodeError) else 'Dados inválidos.'})
        except (OSError, TimeoutError):
            self.reply(502, {'error': 'Não foi possível conectar. Confira VPN, IP, porta e firewall.'})

if __name__ == '__main__':
    threading.Thread(target=cleanup_loop, daemon=True).start()
    print(f'MK Gerência — prévia local: http://127.0.0.1:{PORT}', flush=True)
    ThreadingHTTPServer(('127.0.0.1', PORT), Handler).serve_forever()
