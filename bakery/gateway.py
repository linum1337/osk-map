"""Mount the portable baking site at /baking without running it through the CRM."""
from http import HTTPStatus
from io import BytesIO
import json
import re
from pathlib import Path
import sqlite3
import threading
import tempfile
from contextlib import closing

from . import engine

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

    def send(self, code, body, mime="text/html; charset=utf-8", location=None, download=None, cache="no-store"):
        data = body.encode() if isinstance(body, str) else body
        headers = [("Content-Type", mime), ("Content-Length", str(len(data))), ("Cache-Control", cache),
                   ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"),
                   ("X-Frame-Options", "DENY"), ("Content-Security-Policy", CSP),
                   ("X-Robots-Tag", "noindex, nofollow")]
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
        return html.replace("<!-- OSK_ADMIN_LINK -->", '<a href="/admin/">В админку ОСК</a>')

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/":
            return self.asset("index.html")
        if path == "/api/catalog":
            # Never include drafts, edit revisions or credential information in the public API.
            with closing(engine.connect()) as db:
                rows = db.execute("SELECT id,payload FROM items WHERE status=? ORDER BY position", ("published",))
                items = [dict(json.loads(row["payload"]), id=row["id"]) for row in rows]
                settings = engine.catalog_settings(db)
            return self.answer(200, {"items": items, "settings": settings})
        uploaded = re.fullmatch(r"/(photos/uploaded|admin/photos)/([0-9a-f]{64})[.]jpg", path)
        if uploaded:
            area, photo_id = uploaded.groups()
            is_admin = area == "admin/photos"
            if is_admin and not self.private():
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
        if path not in ("/api/admin/items", "/api/admin/action"):
            return self.error(404)
        if not self.same_origin:
            return self.error(403)
        if self.private():
            return self.admin_action() if path == "/api/admin/action" else self.save_catalog_item()


def build(data_dir, owner):
    engine.DATA = Path(data_dir)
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
            handler = Gateway(environ, owner)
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

