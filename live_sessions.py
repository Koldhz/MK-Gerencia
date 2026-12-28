"""Local preview sessions: credentials only in server RAM, fixed expiry."""
import secrets
import threading
import time
from datetime import datetime, timezone
from snapshot import preserve_observations

class SessionExpired(ValueError):
    pass

class LiveSessions:
    def __init__(self, ttl=1800, interval=20, clock=time.monotonic):
        self.ttl, self.interval, self.clock = ttl, interval, clock
        self.entries = {}
        self.lock = threading.RLock()

    def purge(self):
        with self.lock:
            for token in list(self.entries):
                if self.entries[token]['expires'] <= self.clock():
                    del self.entries[token]

    def start(self, credentials, result, previous=None):
        with self.lock:
            self.purge()
            self.entries.pop(previous, None)
            if len(self.entries) >= 8:
                del self.entries[next(iter(self.entries))]
            token = secrets.token_urlsafe(32)
            result = {**result, 'fetchedAt': datetime.now(timezone.utc).isoformat()}
            self.entries[token] = {'credentials': dict(credentials), 'result': result,
                                   'expires': self.clock() + self.ttl,
                                   'attempt': self.clock(), 'error': False, 'busy': False}
            return token, result

    def stop(self, token):
        with self.lock:
            self.entries.pop(token, None)

    def refresh(self, token, query):
        with self.lock:
            self.purge()
            entry = self.entries.get(token)
            if not entry:
                raise SessionExpired('Sessão expirada ou desconectada. Informe a senha para conectar novamente.')
            if entry['busy'] or self.clock() - entry['attempt'] < self.interval:
                if entry['error']:
                    raise ValueError('Dados desatualizados. Aguardando a próxima tentativa de conexão.')
                return entry['result']
            entry['busy'] = True
            entry['attempt'] = self.clock()
            credentials = dict(entry['credentials'])
        try:
            result = query(credentials)
            result = {**result, 'fetchedAt': datetime.now(timezone.utc).isoformat()}
            with self.lock:
                if self.entries.get(token) is not entry or entry['expires'] <= self.clock():
                    raise SessionExpired('Sessão encerrada. Conecte novamente.')
                result = preserve_observations(entry['result'], result)
                entry['result'], entry['error'] = result, False
            return result
        except Exception:
            with self.lock:
                entry['error'] = True
            raise
        finally:
            credentials.clear()
            with self.lock:
                entry['busy'] = False

LIVE = LiveSessions()

def cleanup_loop():
    while True:
        time.sleep(30)
        LIVE.purge()
