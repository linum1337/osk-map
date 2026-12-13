"""Independent bakery portal: SQLite catalog, login, and same-origin admin API."""
import base64
import collections
import hashlib
import hmac
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get("BAKERY_DATA", ROOT / "data"))
ORIGIN = os.environ.get("BAKERY_ORIGIN", "").rstrip("/")
LOCAL = ORIGIN.startswith("http://127.0.0.1:")
COOKIE = "bakery-dev" if LOCAL else "__Host-bakery"
HASH = os.environ.get("BAKERY_PASSWORD_HASH", "")
KEY = os.environ.get("BAKERY_SESSION_KEY", "").encode()
LIMIT = 48_000
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
FAILURES = collections.deque(maxlen=24)
GUARD = threading.Lock()
PUBLIC = {"app.js", "admin.js", "style.css", "icon.svg", "tart.svg"}
PLAIN = {"400": "Проверь данные формы.", "401": "Сначала войди на сайт.", "403": "Запрос отклонён.",
         "404": "Страница не найдена.", "409": "Запись уже существует или изменилась. Обнови страницу.",
         "413": "Слишком много текста.", "429": "Слишком много попыток. Попробуй позже.",
         "500": "Ошибка сайта. Попробуй ещё раз."}


def connect():
    db = sqlite3.connect(DATA / "bakery.sqlite3", timeout=5)
    db.row_factory = sqlite3.Row
    return db


def init():
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    with connect() as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("""CREATE TABLE IF NOT EXISTS items(
            id TEXT PRIMARY KEY, kind TEXT NOT NULL, payload TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('draft','published')),
            position INTEGER NOT NULL, updated INTEGER NOT NULL)""")
        db.execute("CREATE TABLE IF NOT EXISTS migration(name TEXT PRIMARY KEY)")
        db.execute("BEGIN IMMEDIATE")
        # Add each collection once; preserve all entries edited in the admin.
        for marker, filename in (("starter-1", "starter.json"), ("starter-2", "starter-v2.json")):
            if db.execute("SELECT 1 FROM migration WHERE name=?", (marker,)).fetchone():
                continue
            start = db.execute("SELECT COALESCE(MAX(position),-1)+1 FROM items").fetchone()[0]
            for i, item in enumerate(json.loads((ROOT / filename).read_text(encoding="utf-8")), start=start):
                db.execute("INSERT OR IGNORE INTO items VALUES(?,?,?,?,?,?)",
                           (item["id"], item["kind"], json.dumps(item, ensure_ascii=False), "published", i, time.time_ns()))
            db.execute("INSERT INTO migration VALUES(?)", (marker,))



def password_ok(password, encoded=None):
    try:
        version, salt, digest = (HASH if encoded is None else encoded).split(":")
        if version != "scrypt" or len(password) > 256:
            return False
        actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
        return hmac.compare_digest(actual, bytes.fromhex(digest))
    except (TypeError, ValueError, UnicodeError):
        return False


def session_token(key=None):
    msg = f"{int(time.time()) + 8 * 3600}.{secrets.token_urlsafe(18)}"
    return msg + "." + hmac.digest(KEY if key is None else key, msg.encode(), "sha256").hex()


def decode_cookie(raw, key=None, name=COOKIE):
    try:
        c = SimpleCookie(raw)
        value = c[name].value
        if len(value) > 180:
            return False
        expiry, nonce, mac = value.split(".")
        expected = hmac.digest(KEY if key is None else key, f"{expiry}.{nonce}".encode(), "sha256").hex()
        return int(expiry) > time.time() and hmac.compare_digest(mac, expected)
    except (KeyError, ValueError, TypeError):
        return False


def clean(raw):
    def txt(name, maximum, optional=False):
        v = raw.get(name, "")
        if not isinstance(v, str) or len(v) > maximum or (not optional and not v.strip()):
            raise ValueError(f"Проверь поле «{labels.get(name, name)}».")
        return v.strip()

    labels = {"title": "Название", "body": "Текст", "cat": "Категория", "time": "Время",
              "desc": "Краткое описание", "icon": "Значок", "tip": "Подсказка"}
    kind = raw.get("kind")
    if kind not in ("recipe", "tip") or raw.get("status") not in ("draft", "published"):
        raise ValueError("Выбери тип и статус.")
    item = {"kind": kind, "title": txt("title", 100)}
    if kind == "tip":
        item["body"] = txt("body", 6000)
        return item
    for name, size in (("cat", 60), ("time", 60), ("desc", 350), ("icon", 12), ("tip", 700)):
        item[name] = txt(name, size, name in ("tip", "icon"))
    item["icon"] = item["icon"] or "🧁"
    if type(raw.get("qty")) is not int or not 1 <= raw["qty"] <= 100 or raw.get("unit") not in ("штук", "порций"):
        raise ValueError("Укажи от 1 до 100 порций или штук.")
    item.update(qty=raw["qty"], unit=raw["unit"])
    try:
        ingredients = []
        steps = raw["steps"]
        if not 1 <= len(raw["ing"]) <= 40 or not isinstance(steps, list) or not 1 <= len(steps) <= 25:
            raise ValueError
        for row in raw["ing"]:
            if not isinstance(row, list) or len(row) != 3:
                raise ValueError
            amount, unit, name = row
            if type(amount) not in (int, float) or not 0 < amount <= 100000:
                raise ValueError
            if not isinstance(unit, str) or not unit.strip() or len(unit) > 24 or not isinstance(name, str) or not name.strip() or len(name) > 130:
                raise ValueError
            ingredients.append([amount, unit.strip(), name.strip()])
        if any(not isinstance(s, str) or not s.strip() or len(s) > 1300 for s in steps):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise ValueError("Добавь ингредиенты и шаги; у каждого ингредиента должны быть количество, единица и название.") from None
    item.update(ing=ingredients, steps=[s.strip() for s in steps])
    return item


class Handler(BaseHTTPRequestHandler):
    server_version = "Bakery"
    sys_version = ""

    def setup(self):
        super().setup()
        self.connection.settimeout(8)

    def send(self, code, body, mime="text/html; charset=utf-8", cookie=None, location=None):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        if not LOCAL:
            self.send_header("Strict-Transport-Security", "max-age=31536000")
        if cookie is not None:
            self.send_header("Set-Cookie", f"{COOKIE}={cookie}; Path=/; HttpOnly; SameSite=Strict"
                             + ("" if LOCAL else "; Secure") + ("; Max-Age=28800" if cookie else "; Max-Age=0"))
        if location:
            self.send_header("Location", location)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def answer(self, code, obj):
        self.send(code, json.dumps(obj, ensure_ascii=False, allow_nan=False), "application/json; charset=utf-8")

    def error(self, code, msg=None):
        self.answer(code, {"error": msg or PLAIN[str(code)]})

    def authed(self):
        return decode_cookie(self.headers.get("Cookie", ""))

    def asset(self, filename):
        f = ROOT / "public" / filename
        mime = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        if mime.startswith("text/") or mime in ("application/javascript", "image/svg+xml"):
            mime += "; charset=utf-8"
        self.send(200, f.read_bytes(), mime)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/healthz":
            with connect() as db:
                db.execute("SELECT count(*) FROM items").fetchone()
            return self.answer(200, {"ok": True})
        if path in ("/style.css", "/icon.svg"):
            return self.asset(path[1:])
        if path == "/login":
            if self.authed():
                return self.send(303, "", location="/")
            failed = parse_qs(urlsplit(self.path).query).get("failed") == ["1"]
            html = (ROOT / "public" / "login.html").read_text()
            message = '<p class="form-error" role="alert">Пароль не подошёл. Попробуй ещё раз.</p>' if failed else ""
            return self.send(200, html.replace("<!--LOGIN_FEEDBACK-->", message))
        if not self.authed():
            if path.startswith("/api/"):
                return self.error(401)
            return self.send(303, "", location="/login")
        if path == "/":
            return self.asset("index.html")
        if path in ("/admin", "/admin/"):
            return self.asset("admin.html")
        if path[1:] in PUBLIC:
            return self.asset(path[1:])
        if path in ("/api/catalog", "/api/admin/items"):
            with connect() as db:
                where = "WHERE status='published'" if path == "/api/catalog" else ""
                entries = [dict(json.loads(row["payload"]), id=row["id"], status=row["status"], rev=str(row["updated"]))
                           for row in db.execute(f"SELECT * FROM items {where} ORDER BY position")]
            return self.answer(200, {"items": entries})
        self.error(404)

    def body(self):
        n = self.headers.get("Content-Length", "")
        if not n.isdecimal() or len(n) > 7 or int(n) > LIMIT:
            self.error(413)
            return None
        return self.rfile.read(int(n))

    def do_POST(self):
        path = urlsplit(self.path).path
        if self.headers.get("Origin") != ORIGIN:
            return self.error(403)
        if path == "/login":
            if self.headers.get_content_type() != "application/x-www-form-urlencoded":
                return self.error(400)
            return self.login()
        if not self.authed():
            return self.error(401)
        if path == "/logout":
            return self.send(303, "", cookie="", location="/login")
        if path != "/api/admin/items":
            return self.error(404)
        return self.save_catalog_item()

    def save_catalog_item(self):
        if self.headers.get_content_type() != "application/json":
            return self.error(400)
        body = self.body()
        if body is None:
            return
        try:
            raw = json.loads(body)
            if not isinstance(raw, dict):
                raise ValueError("Проверь данные формы.")
            item = clean(raw)
            requested = raw.get("id")
            if requested is not None and (not isinstance(requested, str) or not SLUG.fullmatch(requested)):
                raise ValueError("Некорректный номер записи.")
        except (ValueError, UnicodeError) as err:
            return self.error(400, str(err) if type(err) is ValueError else None)
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            id_ = requested or secrets.token_hex(12)
            rev = str(time.time_ns())
            payload = json.dumps(item, ensure_ascii=False, allow_nan=False)
            if requested:
                previous = db.execute("SELECT kind,updated FROM items WHERE id=?", (id_,)).fetchone()
                if not previous or previous["kind"] != item["kind"] or str(previous["updated"]) != raw.get("rev"):
                    return self.error(409)
                db.execute("UPDATE items SET payload=?,status=?,updated=? WHERE id=?", (payload, raw["status"], rev, id_))
            else:
                position = db.execute("SELECT coalesce(max(position),0)+1 FROM items").fetchone()[0]
                db.execute("INSERT INTO items VALUES(?,?,?,?,?,?)", (id_, item["kind"], payload, raw["status"], position, rev))
        self.answer(200 if requested else 201, {"item": dict(item, id=id_, status=raw["status"], rev=rev)})

    def login(self):
        data = self.body()
        if data is None:
            return
        try:
            password = parse_qs(data.decode(), max_num_fields=4).get("password", [""])[0]
        except (UnicodeError, ValueError):
            return self.error(400)
        # One small, global bucket. Do not rely on client-supplied forwarding headers.
        with GUARD:
            now = time.monotonic()
            while FAILURES and now - FAILURES[0] > 300:
                FAILURES.popleft()
            if len(FAILURES) >= 20:
                return self.error(429)
            valid = password_ok(password)
            if valid:
                FAILURES.clear()
            else:
                FAILURES.append(now)
        if valid:
            return self.send(303, "", cookie=session_token(), location="/")
        self.send(303, "", location="/login?failed=1")


def main():
    if not (LOCAL or ORIGIN.startswith("https://")) or len(KEY) < 32 or not re.fullmatch(r"scrypt:[0-9a-f]{32}:[0-9a-f]{128}", HASH):
        raise SystemExit("Set BAKERY_ORIGIN, BAKERY_SESSION_KEY and BAKERY_PASSWORD_HASH with setup.py.")
    init()
    address = os.environ.get("BAKERY_BIND", "127.0.0.1")
    port = int(os.environ.get("BAKERY_PORT", "8080"))
    ThreadingHTTPServer((address, port), Handler).serve_forever()


if __name__ == "__main__":
    main()

