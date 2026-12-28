"""Checks a real installation over HTTPS. For disposable machines only: it creates and restores panel data."""
import base64
import http.cookiejar
import json
import ssl
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

CONFIG = Path('/etc/mk-gerencia')
PASSWORD = 'Teste-Descartavel9!'
PHRASE = 'frase descartavel de teste'
ORIGIN = json.loads((CONFIG / 'admin.json').read_text())['origin']


class Panel:
    def __init__(self):
        context = ssl.create_default_context(cafile=str(CONFIG / 'tls/panel-ca.crt'))
        self.opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=context), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, path, data=None, raw=False):
        body = None if data is None else json.dumps(data).encode()
        request = urllib.request.Request(ORIGIN + path, body, {'Content-Type': 'application/json', 'Origin': ORIGIN})
        with self.opener.open(request, timeout=40) as response:
            content = response.read()
        return content if raw else json.loads(content)

    def login(self, password=PASSWORD, activation=''):
        for _ in range(8):
            try:
                self.call('/api/login', {'username': 'admin', 'password': password, 'activation': activation})
                return self
            except urllib.error.HTTPError as exc:
                if exc.code != 429: raise
                time.sleep(10)  # The panel limits login attempts; wait instead of weakening it.
        raise AssertionError('O limite de tentativas não foi liberado.')


def activate(version):
    code = (CONFIG / 'activation.txt').read_text().strip()
    try: Panel().login('mkgerencia')
    except urllib.error.HTTPError as exc: assert exc.code == 401
    else: raise AssertionError('Entrou sem o código de ativação.')
    Panel().login('mkgerencia', code).call('/api/password', {'old': 'mkgerencia', 'new': PASSWORD})
    Panel().login().call('/api/provider', {'name': 'Provedor de teste'})
    check(version)


def check(version):
    panel = Panel().login()
    installed = Path('/opt/mk-gerencia/current').resolve().name
    assert installed == version, installed
    assert panel.call('/api/provider')['name'] == 'Provedor de teste'


def backup(version):
    panel = Panel().login()
    panel.call('/api/backup/passphrase', {'passphrase': PHRASE})
    blob = panel.call('/api/backup/file/' + panel.call('/api/backup/create', {})['name'], raw=True)
    panel.call('/api/provider', {'name': 'Nome alterado'})
    for offset in range(0, len(blob), 15000):
        result = panel.call('/api/backup/upload', {'offset': offset, 'data': base64.b64encode(blob[offset:offset + 15000]).decode(), 'last': offset + 15000 >= len(blob)})
    panel.call('/api/backup/restore', {'name': result['name'], 'passphrase': PHRASE, 'confirmation': 'RESTAURAR'})
    check(version)


if __name__ == '__main__':
    {'ativar': activate, 'conferir': check, 'backup': backup}[sys.argv[1]](sys.argv[2])
    print(sys.argv[1], sys.argv[2], 'OK')
