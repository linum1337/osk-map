"""Mount the portable baking site at /baking without running it through the CRM."""
from http import HTTPStatus
from io import BytesIO
import json
import html as escaping
import hmac
from urllib.parse import parse_qs
import re
from pathlib import Path
import sqlite3
import threading
import tempfile
from contextlib import closing

from . import engine
from .editor_auth import EditorAuth

PREFIX = "/baking"
ADMIN = PREFIX + "/admin/"
MAIN = Path(__file__).resolve().parent
REWRITE = (('href="/', 'href="/baking/'), ('src="/', 'src="/baking/'), ('action="/', 'action="/baking/'))
CSP = "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"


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
    def __init__(self, env, owner, editor_auth):
        self.env = env
        self.owner = owner
        self.editor_auth = editor_auth
        self.limited_editor = False
        self.command = env["REQUEST_METHOD"]
        self.path = env.get("PATH_INFO", "") or "/"
        if env.get("QUERY_STRING"):
            self.path += "?" + env["QUERY_STRING"]
        self.headers = Headers(env)
        self.rfile = env.get("wsgi.input", BytesIO())
        self.output = None
        self._owner_status = None
        self.same_origin = self.headers.get("Origin") == "https://" + env.get("HTTP_HOST", "")

    def owner_status(self):
        if self._owner_status is None:
            self._owner_status = self.owner(self.env)
        return self._owner_status

    def authed(self):
        return self.owner_status() == "owner"

    def private(self, *, page=False):
        status = self.owner_status()
        if status == "owner":
            return True
        if status == "anonymous" and page:
            self.send(303, "", location="/login?next=" + ADMIN)
        else:
            self.error(401 if status == "anonymous" else 403)
        return False

    def send(self, code, body, mime="text/html; charset=utf-8", location=None, download=None, cache="no-store", cookie=None):
        data = body.encode() if isinstance(body, str) else body
        headers = [("Content-Type", mime), ("Content-Length", str(len(data))), ("Cache-Control", cache),
                   ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "same-origin"),
                   ("X-Frame-Options", "DENY"), ("Content-Security-Policy", CSP),
                   ("X-Robots-Tag", "noindex, nofollow")]
        if cookie is not None:
            headers.append(("Set-Cookie", cookie))
        if download:
            headers.append(("Content-Disposition", f'attachment; filename="{download}"'))
        if location:
            headers.append(("Location", location if location.startswith(("/login?next=", PREFIX+"/")) else PREFIX+location))
        self.output = (f"{code} {HTTPStatus(code).phrase}", headers, data if self.command != "HEAD" else b"")

    def asset(self, filename):
        if filename not in {"index.html", "admin.html", "editorial.css", *engine.PUBLIC}:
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
        return html.replace("<!-- OSK_ADMIN_LINK -->", '<a href="/admin/">В админку ОСК</a> <a href="/baking/admin/editor-account/">Доступ редактора</a>')

    def editor_session(self, *, page=False):
        session = self.editor_auth.session(self.headers.get("Cookie", ""))
        if not session:
            if page:
                self.send(303, "", location=PREFIX + "/editor/login")
            else:
                self.error(401)
        return session

    def editor_page(self, csrf):
        # Shared visual editor, but no owner navigation or privileged controls.
        content = self.html(MAIN / "public" / "admin.html")
        content = content.replace('class="bakery-admin"', 'class="bakery-admin bakery-simple-editor"')
        content = content.replace('/baking/admin.js', '/baking/editor.js')
        content = content.replace('</head>', f'<meta name="bakery-csrf" content="{csrf}"></head>')
        start = content.index('<div class="navlinks">')
        end = content.index('</div>', start) + len('</div>')
        nav = f'<div class="navlinks"><a href="/baking/">На сайт</a><form method="post" action="/baking/editor/logout"><input type="hidden" name="csrf" value="{csrf}"><button type="submit" class="pill">Выйти</button></form></div>'
        content = content[:start] + nav + content[end:]
        return self.send(200, content)

    def form_data(self):
        if self.headers.get_content_type() != "application/x-www-form-urlencoded":
            self.error(400); return None
        raw = self.body(3000)
        if raw is None: return None
        try:
            values = parse_qs(raw.decode("utf-8"), max_num_fields=8, strict_parsing=True)
            if any(len(v)!=1 for v in values.values()): raise ValueError
            return {k:v[0] for k,v in values.items()}
        except (ValueError, UnicodeError):
            self.error(400); return None

    def auth_page(self, filename, message="", code=200):
        content = self.html(MAIN / "public" / filename)
        alert = f'<p class="form-error" role="status">{escaping.escape(message)}</p>' if message else ""
        content = content.replace("<!-- AUTH_ERROR -->", alert)
        if filename == "editor-account.html":
            login = self.editor_auth.login_name()
            content = content.replace("<!-- ACCOUNT_STATUS -->", "Текущий логин: " + escaping.escape(login) if login else "Доступ редактора ещё не настроен.")
        return self.send(code, content)

    def editor_post(self, path):
        if path == "/editor/login":
            data = self.form_data()
            if data is None: return
            result = self.editor_auth.signin(data.get("login","").strip(), data.get("password",""), self.env.get("REMOTE_ADDR","unknown"))
            if result is False:
                return self.auth_page("editor-login.html", "Слишком много попыток. Попробуй через 10 минут.", 429)
            if not result:
                return self.auth_page("editor-login.html", "Неверный логин или пароль.", 401)
            return self.send(303, "", location=PREFIX + "/editor/", cookie=self.editor_auth.cookie(result))
        session = self.editor_session()
        if not session: return
        if path == "/editor/logout":
            data = self.form_data()
            if data is None: return
            if not hmac.compare_digest(data.get("csrf","").encode(),session[1].encode()): return self.error(403)
            self.editor_auth.logout(session[0])
            return self.send(303,"",location=PREFIX + "/editor/login",cookie=self.editor_auth.cookie())
        if path != "/editor/api/items": return self.error(404)
        if not hmac.compare_digest(self.headers.get("X-Bakery-CSRF").encode(),session[1].encode()): return self.error(403)
        self.limited_editor = True
        return self.save_catalog_item()

    def owner_editor_account(self):
        if not self.private(): return
        data = self.form_data()
        if data is None: return
        try:
            if data.get("action") == "disable":
                self.editor_auth.disable()
                return self.auth_page("editor-account.html","Доступ редактора отключён.")
            if data.get("action") != "save" or data.get("password") != data.get("repeat"):
                raise ValueError("Пароли должны совпадать.")
            self.editor_auth.provision(data.get("login","").strip(),data.get("password",""))
            return self.auth_page("editor-account.html","Доступ редактора настроен.")
        except ValueError as exc:
            return self.auth_page("editor-account.html",str(exc),400)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/editor/login":
            if self.editor_auth.session(self.headers.get("Cookie", "")):
                return self.send(303,"",location=PREFIX + "/editor/")
            return self.auth_page("editor-login.html")
        if path in ("/editor","/editor/"):
            session = self.editor_session(page=True)
            if session:
                return self.editor_page(session[1])
            return
        if path == "/editor.js":
            if self.editor_session():
                return self.asset("admin.js")
            return
        if path == "/editor/api/items":
            if not self.editor_session(): return
            with closing(engine.connect()) as db:
                items = [engine.row_item(row) for row in engine.ordered_rows(db)]
            return self.answer(200, {"items":items})
        if path == "/admin/editor-account/":
            if self.private():
                return self.auth_page("editor-account.html")
            return
        if path == "/":
            return self.asset("index.html")
        if path == "/api/catalog":
            # Never include drafts, edit revisions or credential information in the public API.
            with closing(engine.connect()) as db:
                rows = db.execute("SELECT id,payload FROM items WHERE status=? ORDER BY position", ("published",))
                items = [dict(json.loads(row["payload"]), id=row["id"]) for row in rows]
                settings = engine.catalog_settings(db)
            return self.answer(200, {"items": items, "settings": settings})
        uploaded = re.fullmatch(r"/(photos/uploaded|admin/photos|editor/photos)/([0-9a-f]{64})[.]jpg", path)
        if uploaded:
            area, photo_id = uploaded.groups()
            is_admin = area in ("admin/photos", "editor/photos")
            if area == "editor/photos" and not self.editor_session(): return
            if area == "admin/photos" and not self.private():
                return
            with closing(engine.connect()) as db:
                if not engine.media_referenced(db, photo_id, published_only=not is_admin):
                    return self.error(404)
                row = db.execute("SELECT jpeg FROM media WHERE id=?", (photo_id,)).fetchone()
            if row is None:
                return self.error(404)
            return self.send(200, bytes(row["jpeg"]), "image/jpeg", cache="no-store")
        if re.fullmatch(r"/photos/v1/[a-z0-9-]+[.]webp", path):
            asset = MAIN / "public" / path.lstrip("/")
            if asset.is_file():
                return self.send(200, asset.read_bytes(), "image/webp", cache="public, max-age=86400")
            return self.error(404)
        if path in ("/app.js", "/editorial.css", "/style.css", "/icon.svg", "/tart.svg"):
            return self.asset(path[1:])
        if path in ("/admin", "/login"):
            return self.send(303, "", location=ADMIN)
        if path == "/admin/":
            if self.private(page=True):
                return self.asset("admin.html")
            return
        if path == "/admin.js":
            if self.private():
                return self.asset("admin.js")
            return
        if path == "/admin/backup.sqlite3":
            if not self.private():
                return
            with tempfile.TemporaryDirectory(prefix="export-", dir=engine.DATA) as folder:
                backup = Path(folder) / "bakery.sqlite3"
                with closing(engine.connect()) as source, closing(sqlite3.connect(backup)) as target:
                    source.backup(target)
                    target.execute("PRAGMA journal_mode=DELETE")
                    if target.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                        return self.error(500)
                return self.send(200, backup.read_bytes(), "application/vnd.sqlite3", download="bakery.sqlite3")
        if path == "/api/admin/items":
            if self.private():
                return self.admin_list()
            return
        if path == "/healthz":
            return super().do_GET()
        return self.error(404)

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        if not self.same_origin:
            return self.error(403)
        if path in ("/editor/login", "/editor/logout", "/editor/api/items"):
            return self.editor_post(path)
        if path == "/admin/editor-account/":
            return self.owner_editor_account()
        if path not in ("/api/admin/items", "/api/admin/action"):
            return self.error(404)
        if self.private():
            return self.admin_action() if path == "/api/admin/action" else self.save_catalog_item()


def build(data_dir, owner):
    engine.DATA = Path(data_dir)
    editor_auth = EditorAuth(data_dir)
    # Lazy initialization: startup and health of the main portal must not depend on bakery state.
    initialized = False
    init_lock = threading.Lock()

    def wsgi(environ, start_response):
        nonlocal initialized
        try:
            if not initialized:
                with init_lock:
                    if not initialized:
                        engine.init()
                        initialized = True
            handler = Gateway(environ, owner, editor_auth)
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

