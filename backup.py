"""Portable panel backup: authenticated encryption with a passphrase, known data only.

Router credentials travel inside the encrypted payload and are encrypted again with the
destination key, so a backup can be restored on another VM.
"""
import base64
import gzip
import io
import json
import os
import re
import time
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from operations import DEFAULTS, LIMITS, TABLES

FORMAT = 'mk-gerencia-backup'
VERSION = 1
MAX_FILE = 32 * 1024 * 1024
MAX_PAYLOAD = 256 * 1024 * 1024
MAX_ROWS = 50000
USERS = ('id', 'username', 'password_hash', 'role', 'must_change', 'enabled', 'epoch')
CREDENTIALS = ('host', 'port', 'username', 'password', 'ca_pem')
NAME = re.compile(r'(?:mk-gerencia|enviado|antes-da-restauracao)-\d{8}T\d{6}Z\.mkb')


def check_passphrase(value):
    if not isinstance(value, str) or not 12 <= len(value) <= 256:
        raise ValueError('A senha do backup precisa ter de 12 a 256 caracteres.')
    return value


def _key(passphrase, salt):
    return base64.urlsafe_b64encode(Scrypt(salt=salt, length=32, n=2 ** 15, r=8, p=1).derive(passphrase.encode()))


def seal(payload, passphrase, app_version, now=None):
    salt = os.urandom(16)
    header = {'format': FORMAT, 'version': VERSION, 'app': app_version, 'created': int(now or time.time()), 'salt': salt.hex()}
    body = gzip.compress(json.dumps({'header': header, **payload}, ensure_ascii=False).encode())
    blob = json.dumps(header).encode() + b'\n' + Fernet(_key(check_passphrase(passphrase), salt)).encrypt(body)
    if len(blob) > MAX_FILE:
        raise ValueError('Backup acima de 32 MB. Reduza a retenção do histórico.')
    return blob


def unseal(blob, passphrase):
    try:
        first, body = blob.split(b'\n', 1)
        header = json.loads(first[:1024])
        assert header['format'] == FORMAT
        salt = bytes.fromhex(header['salt'])
        assert len(salt) == 16
        version = int(header['version'])
    except (ValueError, KeyError, TypeError, AssertionError):
        raise ValueError('O arquivo não é um backup do MK Gerência.') from None
    if version > VERSION:
        raise ValueError('Backup de uma versão mais nova. Atualize o painel antes de restaurar.')
    try:
        raw = Fernet(_key(check_passphrase(passphrase), salt)).decrypt(body)
    except InvalidToken:
        raise ValueError('Senha do backup incorreta ou arquivo danificado.') from None
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
        data = stream.read(MAX_PAYLOAD + 1)
    if len(data) > MAX_PAYLOAD:
        raise ValueError('Conteúdo do backup excede o limite.')
    payload = json.loads(data)
    if payload.get('header') != header:
        raise ValueError('Cabeçalho do backup foi alterado.')
    validate(payload)
    return payload


def validate(payload):
    """Reject a payload before anything in the running panel is touched."""
    users, tables, routers = payload.get('users'), payload.get('tables'), payload.get('credentials')
    if not isinstance(users, list) or not isinstance(tables, dict) or not isinstance(routers, dict) or not isinstance(payload.get('accounts'), dict) or not isinstance(payload.get('settings'), dict):
        raise ValueError('Backup incompleto.')
    for user in users:
        if len(user) != len(USERS):
            raise ValueError('Contas inválidas no backup.')
        row = dict(zip(USERS, user))
        if not isinstance(row['username'], str) or not re.fullmatch(r'[A-Za-z0-9_.-]{3,64}', row['username']) or row['role'] not in {'admin', 'technician'} or not isinstance(row['password_hash'], str):
            raise ValueError('Contas inválidas no backup.')
    if not any(user[3] == 'admin' and user[5] == 1 for user in users):
        raise ValueError('O backup não contém um administrador ativo.')
    for name, columns in TABLES.items():
        rows = tables.get(name)
        if not isinstance(rows, list) or len(rows) > MAX_ROWS or any(not isinstance(row, list) or len(row) != len(columns) for row in rows):
            raise ValueError('Histórico inválido no backup.')
    known = {str(row[0]) for row in tables['routers'] if not row[4]}
    for router_id, item in routers.items():
        if router_id not in known or not isinstance(item, dict) or set(item) != set(CREDENTIALS) or not isinstance(item['port'], int) or any(not isinstance(item[key], str) for key in CREDENTIALS if key != 'port'):
            raise ValueError('Conexões inválidas no backup.')


def collect(accounts, operations, credentials):
    with accounts.db() as db:
        users = [list(row) for row in db.execute(f"SELECT {','.join(USERS)} FROM users")]
        settings = {row[0]: row[1] for row in db.execute("SELECT key,value FROM settings WHERE key<>'activation'")}
    tables = {}
    with operations.db() as db:
        for name, columns in TABLES.items():
            quoted = ','.join(f'"{column}"' for column in columns)
            tables[name] = [list(row) for row in db.execute(f'SELECT {quoted} FROM {name} ORDER BY rowid DESC LIMIT {MAX_ROWS}')]
    return {'users': users, 'accounts': settings, 'tables': tables, 'settings': operations.settings(),
            'credentials': {str(key): {name: item.get(name, 8729 if name == 'port' else '') for name in CREDENTIALS} for key, item in credentials.items()}}


def summary(payload):
    return {'created': payload['header']['created'], 'app': payload['header']['app'], 'users': len(payload['users']),
            'routers': [row[1] for row in payload['tables']['routers'] if not row[4]], 'sessions': len(payload['tables']['sessions']), 'audit': len(payload['tables']['audit'])}


def restore(payload, accounts, operations):
    """Replace accounts and history. Caller saves the previous state and the credentials."""
    validate(payload)
    with operations.db() as db:
        db.execute('BEGIN IMMEDIATE')
        for table in ('collection', 'counters', 'leases', 'samples', 'resources', *TABLES):
            db.execute(f'DELETE FROM {table}')
        for name, columns in TABLES.items():
            quoted, marks = ','.join(f'"{column}"' for column in columns), ','.join('?' * len(columns))
            db.executemany(f'INSERT INTO {name}({quoted}) VALUES({marks})', payload['tables'][name])
        for key in DEFAULTS:
            value = payload['settings'].get(key)
            if isinstance(value, int) and LIMITS[key][0] <= value <= LIMITS[key][1]:
                operations._set(db, key, str(value))
        # Sessions left open in the backup cannot be continued as if they had been observed since.
        db.execute('UPDATE sessions SET ended=last_seen,certain=0 WHERE ended IS NULL')
        db.execute('UPDATE alerts SET end=start WHERE end IS NULL')
    with accounts.db() as db:
        db.execute('BEGIN IMMEDIATE')
        top = db.execute('SELECT coalesce(max(epoch),0) FROM users').fetchone()[0]
        db.execute('DELETE FROM users')
        db.execute('DELETE FROM settings')
        for user in payload['users']:
            row = dict(zip(USERS, user))
            row['epoch'] = max(int(row['epoch']), top) + 1
            db.execute(f"INSERT INTO users({','.join(USERS)}) VALUES({','.join('?' * len(USERS))})", [row[key] for key in USERS])
        for key in ('provider_name', 'traffic_interface'):
            if isinstance(payload['accounts'].get(key), str):
                db.execute('INSERT INTO settings VALUES(?,?)', (key, payload['accounts'][key]))
