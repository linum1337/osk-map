"""Mount the portable baking site at /baking without running it through the CRM."""
from http import HTTPStatus
from io import BytesIO
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import sqlite3
import threading
import tempfile
from contextlib import closing
import time
from urllib.parse import parse_qs

from . import engine

PREFIX = "/baking"
COOKIE = "__Secure-muka-session"
SETUP = f"{PREFIX}/setup/"
CONFIG_NAME = "credentials.json"
CONFIG_LOCK = threading.Lock()
MAIN = Path(__file__).resolve().parent
REWRITE = (('href="/', 'href="/baking/'), ('src="/', 'src="/baking/'), ('action="/', 'action="/baking/'))
CSP = "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"


def shell(title, main):
    return (f'<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width, initial-scale=1"><title>{title} • Мука и магия</title>'
            f'<link rel="icon" href="{PREFIX}/icon.svg"><link rel="stylesheet" href="{PREFIX}/style.css"></head>'
            f'<body><header><nav class="wrap"><a class="brand" href="{PREFIX}/">Мука и магия</a></nav></header>'
            f'<main class="wrap login"><h1>{title}</h1>{main}</main></body></html>')


class Headers:
    def __init__(self, environ):
        self.environ = environ

    def get(self, name, default=""):
        if name == "Content-Length":
            return self.environ.get("CONTENT_LENGTH", default)
        if name == "Content-Type":
            return self.environ.get("CONTENT_TYPE", default)
        return self.environ.get("HTTP_" + name.upper().replace("-", "_"), default)

    def get_content_type(self):
        return self.get("Content-Type").split(";", 1)[0].strip().lower()


class Gateway(engine.Handler):
    def __init__(self, env, owner):
        self.env = env
        self.owner = owner
        self.command = env["REQUEST_METHOD"]
        self.path = env.get("PATH_INFO", "") or "/"
        if env.get("QUERY_STRING"):
            self.path += "?" + env["QUERY_STRING"]
        self.headers = Headers(env)
        self.rfile = env.get("wsgi.input", BytesIO())
        self.output = None
        self.settings = self.load_settings()
        self.same_origin = self.headers.get("Origin") == "https://" + env.get("HTTP_HOST", "")

    @staticmethod
    def load_settings():
        try:
            return json.loads((engine.DATA / CONFIG_NAME).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None

    def authed(self):
        return bool(self.settings and engine.decode_cookie(self.headers.get("Cookie", ""), key=self.settings["key"].encode(), name=COOKIE))

    def send(self, code, body, mime="text/html; charset=utf-8", cookie=None, location=None, download=None):
        data = body.encode() if isinstance(body, str) else body
        headers = [("Content-Type", mime), ("Content-Length", str(len(data))), ("Cache-Control", "no-store"),
                   ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"),
                   ("X-Frame-Options", "DENY"), ("Content-Security-Policy", CSP),
                   ("X-Robots-Tag", "noindex, nofollow")]
        if download:
            headers.append(("Content-Disposition", f'attachment; filename="{download}"'))
        if cookie is not None:
            age = 28800 if cookie else 0
            headers.append(("Set-Cookie", f"{COOKIE}={cookie}; Path={PREFIX}/; HttpOnly; Secure; SameSite=Strict; Max-Age={age}"))
        if location:
            headers.append(("Location", location if location.startswith(("/login?next=", PREFIX+"/")) else PREFIX+location))
        self.output = (f"{code} {HTTPStatus(code).phrase}", headers, data if self.command != "HEAD" else b"")

    def asset(self, filename):
        if filename not in {"index.html", "admin.html", "login.html", *engine.PUBLIC}:
            return self.error(404)
        path = MAIN / "public" / filename
        if filename.endswith(".html"):
            html = self.html(path)
            return self.send(200, html)
        super().asset(filename)

    @staticmethod
    def html(path):
        html = path.read_text(encoding="utf-8")
        for a,b in REWRITE:
            html = html.replace(a,b)
        return html

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/setup", "/setup/"):
            return self.setup_action()
        if path == "/admin/backup.sqlite3":
            if not self.authed():
                return self.error(401)
            with tempfile.TemporaryDirectory(prefix="export-", dir=engine.DATA) as folder:
                backup = Path(folder) / "bakery.sqlite3"
                with closing(engine.connect()) as source, closing(sqlite3.connect(backup)) as target:
                    source.backup(target)
                    target.execute("PRAGMA journal_mode=DELETE")
                    if target.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                        return self.error(500)
                return self.send(200, backup.read_bytes(), "application/vnd.sqlite3", download="bakery.sqlite3")
        if path == "/login":
            if self.authed():
                return self.send(303, "", location="/")
            failed = parse_qs(self.env.get("QUERY_STRING", "")).get("failed") == ["1"]
            html = self.html(MAIN / "public" / "login.html")
            if not self.settings:
                return self.send(200, shell("Первый вход",
                    '<p class="lede">Владелец портала ОСК один раз задаёт отдельный пароль для «Муки и магии».</p>'
                    f'<a class="cta" href="{SETUP}">Задать пароль</a>'))
            message = '<p class="form-error" role="alert">Пароль не подошёл.</p>' if failed else ""
            return self.send(200, html.replace("<!--LOGIN_FEEDBACK-->", message))
        return super().do_GET()

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        if not self.same_origin:
            return self.error(403)
        if path in ("/setup", "/setup/"):
            return self.setup_action()
        if path == "/login":
            if not self.settings or self.headers.get_content_type() != "application/x-www-form-urlencoded":
                return self.error(400)
            return self.login()
        if not self.authed():
            return self.error(401)
        if path == "/logout":
            return self.send(303, "", cookie="", location="/login")
        if path != "/api/admin/items":
            return self.error(404)
        # Reuse the portable JSON editor operation, with origin checked above.
        return self.save_catalog_item()

    def login(self):
        data = self.body()
        if data is None: return
        try:
            password = parse_qs(data.decode(), max_num_fields=4).get("password", [""])[0]
        except (UnicodeError, ValueError):
            return self.error(400)
        with engine.GUARD:
            now = time.monotonic()
            while engine.FAILURES and now - engine.FAILURES[0] > 300:
                engine.FAILURES.popleft()
            if len(engine.FAILURES) >= 20:
                return self.error(429)
            valid = engine.password_ok(password, encoded=self.settings["hash"])
            if valid: engine.FAILURES.clear()
            else: engine.FAILURES.append(now)
        if valid:
            return self.send(303, "", cookie=engine.session_token(key=self.settings["key"].encode()), location="/")
        return self.send(303, "", location="/login?failed=1")

    def setup_action(self):
        status = self.owner(self.env)
        if status != "owner":
            if status == "anonymous" and self.command in ("GET", "HEAD"):
                return self.send(303, "", location=f"/login?next={SETUP}")
            return self.error(403)
        def page(error=""):
            text = ('<p class="lede">Этот пароль открывает сайт о выпечке и его админку. Он не даёт доступ к ОСК. '
                    'При смене пароля текущие сеансы сайта завершатся.</p>'
                    + (f'<p class="form-error" role="alert">{error}</p>' if error else "")
                    + f'<form method="post" action="{SETUP}"><label>Новый пароль (от 14 символов)'
                    '<input name="password" type="password" autocomplete="new-password" minlength="14" maxlength="256" required></label>'
                    '<label>Повтори пароль<input name="confirm" type="password" autocomplete="new-password" minlength="14" maxlength="256" required></label>'
                    '<button type="submit" class="cta">Сохранить и войти</button></form>')
            return self.send(400 if error else 200, shell("Пароль для сайта", text))
        if self.command in ("GET", "HEAD"):
            return page()
        if self.headers.get_content_type() != "application/x-www-form-urlencoded":
            return self.error(400)
        body = self.body()
        if body is None: return
        try:
            parsed = parse_qs(body.decode(), max_num_fields=5)
            password = parsed.get("password", [""])[0]
            confirm = parsed.get("confirm", [""])[0]
        except (UnicodeError, ValueError):
            return page("Не получилось прочитать форму. Обнови страницу.")
        if not 14 <= len(password) <= 256:
            return page("Пароль должен содержать от 14 до 256 символов.")
        if password != confirm:
            return page("Пароли не совпали.")
        salt = secrets.token_bytes(16)
        digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
        record = {"hash": f"scrypt:{salt.hex()}:{digest.hex()}", "key": secrets.token_hex(32)}
        with CONFIG_LOCK:
            tmp = engine.DATA / (".config-" + secrets.token_hex(10))
            try:
                with os.fdopen(os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as out:
                    json.dump(record, out)
                os.replace(tmp, engine.DATA / CONFIG_NAME)
            finally:
                tmp.unlink(missing_ok=True)
        return self.send(303, "", cookie=engine.session_token(key=record["key"].encode()), location="/")


def build(data_dir, owner):
    engine.DATA = Path(data_dir)
    # Lazy initialization: startup and health of the main portal must not depend on bakery state.
    initialized = False
    init_lock = threading.Lock()

    def wsgi(environ, start_response):
        nonlocal initialized
        try:
            access = owner(environ)
            if access != "owner":
                # For the owner, the direct link still works after signing in to OSK.
                # A non-owner never sees the bakery shell, catalog, assets or health response.
                if (access == "anonymous" and environ.get("REQUEST_METHOD") in ("GET", "HEAD")
                        and environ.get("PATH_INFO", "") in ("", "/")):
                    start_response("303 See Other", [("Location", "/login?next=/baking/"),
                                                        ("Cache-Control", "no-store"), ("Content-Length", "0")])
                    return [b""]
                start_response("404 Not Found", [("Content-Type", "text/plain; charset=utf-8"),
                                                  ("Cache-Control", "no-store"), ("X-Robots-Tag", "noindex")])
                return [b"" if environ.get("REQUEST_METHOD") == "HEAD" else "Страница не найдена.".encode()]
            if not initialized:
                with init_lock:
                    if not initialized:
                        engine.init()
                        initialized = True
            handler = Gateway(environ, lambda _env: access)
            if not environ.get("PATH_INFO") and handler.command in ("GET", "HEAD"):
                handler.send(308, "", location=PREFIX + "/")
            elif handler.command in ("GET", "HEAD"):
                handler.do_GET()
            elif handler.command == "POST":
                handler.do_POST()
            else:
                handler.send(405, "Метод не поддерживается.")
            status, headers, body = handler.output
        except Exception as exc:
            # Print no request body, password or content to portal logs.
            print(f"bakery request failed: {type(exc).__name__}", file=environ["wsgi.errors"])
            return ResponseError(start_response)
        start_response(status, headers)
        return [body]
    return wsgi


def ResponseError(start_response):
    payload = "Временно не получается открыть сайт о выпечке.".encode()
    start_response("500 Internal Server Error", [("Content-Type", "text/plain; charset=utf-8"),
                                                  ("Cache-Control", "no-store")])
    return [payload]

