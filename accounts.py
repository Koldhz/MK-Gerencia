"""SQLite account store: password policy, bootstrap and last-admin protection."""
import re
import sqlite3
from contextlib import contextmanager
from werkzeug.security import generate_password_hash, check_password_hash


def password_policy(password):
    if not isinstance(password, str) or not 12 <= len(password) <= 512 or not all((
        re.search('[A-Z]', password), re.search('[a-z]', password),
        re.search('[0-9]', password), re.search(r'[^\w\s]', password))):
        raise ValueError('Use no mínimo 12 caracteres, com maiúscula, minúscula, número e símbolo.')


class Accounts:
    def __init__(self, path):
        self.path = str(path)
        with self.db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL, role TEXT NOT NULL, must_change INTEGER NOT NULL DEFAULT 1, enabled INTEGER NOT NULL DEFAULT 1, epoch INTEGER NOT NULL DEFAULT 0)')
            db.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
            db.execute('PRAGMA user_version=1')

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def bootstrap(self, activation):
        with self.db() as db:
            if db.execute('SELECT count(*) FROM users').fetchone()[0]: raise ValueError('Contas já inicializadas.')
            db.execute('INSERT INTO users(username,password_hash,role) VALUES(?,?,?)', ('admin', generate_password_hash('mkgerencia'), 'admin'))
            db.execute('INSERT INTO settings VALUES(?,?)', ('activation', generate_password_hash(activation)))

    def get(self, user_id):
        with self.db() as db:
            row = db.execute('SELECT * FROM users WHERE id=? AND enabled=1', (user_id,)).fetchone()
            return dict(row) if row else None

    def authenticate(self, username, password, activation=''):
        with self.db() as db:
            row = db.execute('SELECT * FROM users WHERE username=?', (username,)).fetchone()
            active = db.execute("SELECT value FROM settings WHERE key='activation'").fetchone()
        # Always perform a password hash verification, including unknown accounts.
        digest = row['password_hash'] if row else self.dummy_hash
        valid = check_password_hash(digest, password)
        if not row or not row['enabled'] or not valid: return None
        if active and row['username'] == 'admin' and not check_password_hash(active[0], activation): return None
        return dict(row)

    @property
    def dummy_hash(self):
        if not hasattr(self, '_dummy'): self._dummy = generate_password_hash('not-a-real-account-7!')
        return self._dummy

    def change_password(self, user_id, old, new):
        password_policy(new)
        if old == new: raise ValueError('Escolha uma senha diferente da atual.')
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM users WHERE id=? AND enabled=1', (user_id,)).fetchone()
            if not row or not check_password_hash(row['password_hash'], old): raise ValueError('Senha atual incorreta.')
            db.execute('UPDATE users SET password_hash=?,must_change=0,epoch=epoch+1 WHERE id=?', (generate_password_hash(new), user_id))
            if row['username'] == 'admin': db.execute("DELETE FROM settings WHERE key='activation'")

    def list(self):
        with self.db() as db:
            return [dict(row) for row in db.execute('SELECT id,username,role,must_change,enabled FROM users ORDER BY username')]

    def activation_required(self):
        with self.db() as db:
            return db.execute("SELECT 1 FROM settings WHERE key='activation'").fetchone() is not None

    def provider(self):
        with self.db() as db:
            row = db.execute("SELECT value FROM settings WHERE key='provider_name'").fetchone()
            return row[0] if row else 'Meu provedor'

    def set_provider(self, name):
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60 or any(ord(c) < 32 for c in name):
            raise ValueError('Use um nome entre 1 e 60 caracteres.')
        with self.db() as db:
            db.execute("INSERT INTO settings(key,value) VALUES('provider_name',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (name.strip(),))
        return name.strip()

    def traffic_interface(self):
        with self.db() as db:
            row = db.execute("SELECT value FROM settings WHERE key='traffic_interface'").fetchone()
            return row[0] if row else ''

    def set_traffic_interface(self, name):
        if not isinstance(name, str) or len(name) > 128 or any(ord(c) < 32 for c in name):
            raise ValueError('Interface inválida.')
        with self.db() as db:
            db.execute("INSERT INTO settings(key,value) VALUES('traffic_interface',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (name,))

    def manage(self, actor_id, data):
        action = data.get('action')
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if action == 'create':
                username, role, password = data.get('username', ''), data.get('role'), data.get('password')
                if not isinstance(username, str) or not re.fullmatch(r'[A-Za-z0-9_.-]{3,64}', username): raise ValueError('Usuário: 3 a 64 letras, números, ponto, traço ou sublinhado.')
                if role not in {'admin', 'technician'}: raise ValueError('Perfil inválido.')
                password_policy(password)
                try: db.execute('INSERT INTO users(username,password_hash,role) VALUES(?,?,?)', (username, generate_password_hash(password), role))
                except sqlite3.IntegrityError: raise ValueError('Usuário já existe.') from None
                return
            target = int(data.get('id', 0))
            if target == actor_id: raise ValueError('Não altere sua própria conta por esta tela.')
            if action == 'delete': db.execute('DELETE FROM users WHERE id=?', (target,))
            elif action == 'update':
                role, enabled = data.get('role'), data.get('enabled')
                if role not in {'admin', 'technician'} or not isinstance(enabled, bool): raise ValueError('Perfil ou situação inválidos.')
                db.execute('UPDATE users SET role=?,enabled=?,epoch=epoch+1 WHERE id=?', (role, int(enabled), target))
                if data.get('password'):
                    password_policy(data['password'])
                    db.execute('UPDATE users SET password_hash=?,must_change=1 WHERE id=?', (generate_password_hash(data['password']), target))
            else: raise ValueError('Operação inválida.')
            if not db.execute("SELECT count(*) FROM users WHERE role='admin' AND enabled=1").fetchone()[0]:
                raise ValueError('Mantenha pelo menos um administrador ativo.')
