"""One isolated bakery editor account. No OSK identity or database access."""
import hashlib
import hmac
from http.cookies import SimpleCookie, CookieError
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager

COOKIE = "__Secure-bakery-editor"
LOGIN = re.compile(r"[a-zA-Z0-9._-]{3,48}\Z")
TTL = 8 * 3600

class EditorAuth:
    def __init__(self, path): self.path = Path(path) / "editor-auth.sqlite3"

    @contextmanager
    def db(self):
        # Create with restrictive permissions even when deployed with permissive umask.
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
        except FileExistsError: pass
        db = sqlite3.connect(self.path, timeout=5)
        try:
            with db:
                db.execute("CREATE TABLE IF NOT EXISTS account(id INTEGER PRIMARY KEY CHECK(id=1), login TEXT NOT NULL, salt BLOB NOT NULL, password_hash BLOB NOT NULL)")
                db.execute("CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, csrf TEXT NOT NULL, expiry INTEGER NOT NULL)")
                db.execute("CREATE TABLE IF NOT EXISTS attempts(ip TEXT NOT NULL, ts INTEGER NOT NULL)")
                yield db
        finally: db.close()

    @staticmethod
    def digest(password, salt):
        return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)

    @staticmethod
    def key(token):
        return hashlib.sha256(token.encode()).hexdigest()

    def login_name(self):
        with self.db() as db:
            row = db.execute("SELECT login FROM account").fetchone()
            return row[0] if row else ""

    def provision(self, login, password):
        if not LOGIN.fullmatch(login) or not 8 <= len(password) <= 128:
            raise ValueError("Логин: от 3 до 48 латинских букв, цифр или знаков . _ -. Пароль: от 8 до 128 символов.")
        salt = secrets.token_bytes(16)
        digest = self.digest(password, salt)
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO account VALUES(1,?,?,?)", (login.lower(), salt, digest))
            db.execute("DELETE FROM sessions")
            db.execute("DELETE FROM attempts")

    def disable(self):
        with self.db() as db:
            db.execute("DELETE FROM account")
            db.execute("DELETE FROM sessions")
            db.execute("DELETE FROM attempts")

    def signin(self, login, password, ip):
        now = int(time.time())
        if len(login) > 48 or len(password) > 128: return None
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM attempts WHERE ts < ?", (now - 600,))
            db.execute("DELETE FROM sessions WHERE expiry <= ?", (now,))
            total = db.execute("SELECT count(*) FROM attempts WHERE ts >= ?", (now-600,)).fetchone()[0]
            count = db.execute("SELECT count(*) FROM attempts WHERE ip=? AND ts>=?", (ip, now-600)).fetchone()[0]
            if count >= 8 or total >= 50: return False
            db.execute("INSERT INTO attempts VALUES(?,?)", (ip, now))
            row = db.execute("SELECT login,salt,password_hash FROM account").fetchone()
            digest = self.digest(password, row[1] if row else b'\x00'*16)
            if not row or login.lower()!=row[0] or not hmac.compare_digest(digest,row[2]): return None
            token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
            db.execute("INSERT INTO sessions VALUES(?,?,?)",(self.key(token),csrf,now+TTL))
            db.execute("DELETE FROM attempts WHERE ip=?",(ip,))
            return token

    def session(self, raw):
        try:
            token = SimpleCookie(raw)[COOKIE].value
            if len(token)!=43 or not re.fullmatch(r"[a-zA-Z0-9_-]+",token): return None
        except (KeyError, ValueError, TypeError, CookieError): return None
        with self.db() as db:
            row = db.execute("SELECT csrf FROM sessions WHERE token=? AND expiry>?",(self.key(token),int(time.time()))).fetchone()
            return (token,row[0]) if row else None

    def logout(self, token):
        with self.db() as db: db.execute("DELETE FROM sessions WHERE token=?",(self.key(token),))

    @staticmethod
    def cookie(token=""):
        return f"{COOKIE}={token}; Path=/baking; Secure; HttpOnly; SameSite=Strict; Max-Age={TTL if token else 0}"
