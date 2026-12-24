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
PHOTO_LIMIT = 1024 * 1024
EDITOR_LIMIT = 1_500_000
PHOTO_ID = re.compile(r"[0-9a-f]{64}")
EDITOR_PRIORITY = frozenset(("berry-galette", "vanilla-cheesecake", "oatmeal-raisin", "chocolate-truffles"))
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
        db.execute("""CREATE TABLE IF NOT EXISTS media(
            id TEXT PRIMARY KEY, jpeg BLOB NOT NULL CHECK(length(jpeg)<=1048576))""")
        db.execute("""CREATE TABLE IF NOT EXISTS deleted_items(
            id TEXT PRIMARY KEY, kind TEXT NOT NULL, payload TEXT NOT NULL,
            status TEXT NOT NULL, position INTEGER NOT NULL, updated INTEGER NOT NULL,
            deleted INTEGER NOT NULL)""")
        db.execute("CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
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
    draft = raw["status"] == "draft"
    if kind == "tip":
        item["body"] = txt("body", 6000, draft)
        return item
    for name, size in (("cat", 60), ("time", 60), ("desc", 350), ("icon", 12), ("tip", 700)):
        item[name] = txt(name, size, draft or name in ("tip", "icon"))
    item["icon"] = item["icon"] or "🧁"
    if type(raw.get("qty")) is not int or not 1 <= raw["qty"] <= 100 or raw.get("unit") not in ("штук", "порций"):
        raise ValueError("Укажи от 1 до 100 порций или штук.")
    item.update(qty=raw["qty"], unit=raw["unit"])
    try:
        ingredients = []
        steps = raw["steps"]
        if not isinstance(raw["ing"], list) or not (0 if draft else 1) <= len(raw["ing"]) <= 40 or not isinstance(steps, list) or not (0 if draft else 1) <= len(steps) <= 25:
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

def validated_photo(value):
    """Accept only a bounded JPEG with a valid frame header; never SVG/HTML."""
    if not isinstance(value, str) or not value or len(value) > 4 * (PHOTO_LIMIT + 2) // 3:
        raise ValueError("Фото должно быть JPEG до 1 МБ.")
    try:
        data = base64.b64decode(value, validate=True)
    except (ValueError, TypeError):
        raise ValueError("Фото не прочитано.") from None
    if not 4 <= len(data) <= PHOTO_LIMIT or not data.startswith(b"\xff\xd8") or not data.endswith(b"\xff\xd9"):
        raise ValueError("Фото должно быть JPEG до 1 МБ.")
    i = 2
    while i + 4 < len(data):
        if data[i] != 255:
            break
        while i < len(data) and data[i] == 255:
            i += 1
        if i >= len(data):
            break
        marker = data[i]
        i += 1
        if marker in (0xDA, 0xD9):
            break
        if marker in (0xD8,) or marker in range(0xD0, 0xD8):
            continue
        if i + 2 > len(data):
            break
        length = int.from_bytes(data[i:i+2], "big")
        if length < 2 or i + length > len(data):
            break
        if marker in (0xC0, 0xC1, 0xC2):
            if length < 8:
                break
            height = int.from_bytes(data[i+3:i+5], "big")
            width = int.from_bytes(data[i+5:i+7], "big")
            if 1 <= width <= 1800 and 1 <= height <= 1800 and width * height <= 3_240_000:
                return hashlib.sha256(data).hexdigest(), data
            break
        i += length
    raise ValueError("Некорректное фото или размер больше 1800×1800.")


def row_item(row, trash=False):
    item = dict(json.loads(row["payload"]), id=row["id"], status=row["status"], rev=str(row["updated"]), position=row["position"])
    if trash:
        item["deleted"] = row["deleted"]
    return item


def catalog_settings(db):
    result = dict(db.execute("SELECT key,value FROM settings"))
    return {"customOrder": result.get("custom_order") == "1", "featuredId": result.get("featured_id", "brownie")}


def ordered_rows(db):
    rows = list(db.execute("SELECT * FROM items ORDER BY position,id"))
    if not catalog_settings(db)["customOrder"]:
        rows.sort(key=lambda row: row["id"] not in EDITOR_PRIORITY)
    return rows


def normalize_order(db):
    if catalog_settings(db)["customOrder"]:
        return
    for pos, row in enumerate(ordered_rows(db)):
        db.execute("UPDATE items SET position=? WHERE id=?", (pos, row["id"]))
    db.execute("INSERT OR REPLACE INTO settings VALUES('custom_order','1')")


def apply_photo(db, item, raw, previous=None):
    if item["kind"] != "recipe":
        return
    prev = json.loads(previous["payload"]) if previous else {}
    action = raw.get("photoAction", "keep")
    if "legacyPhoto" in prev:
        item["legacyPhoto"] = prev["legacyPhoto"]
    if action == "upload":
        id_, data = validated_photo(raw.get("photoData"))
        db.execute("INSERT OR IGNORE INTO media VALUES(?,?)", (id_, data))
        item["photo"] = id_
    elif action == "remove":
        item["photoHidden"] = True
    elif action == "default":
        pass
    elif action == "keep":
        for tag in ("photo", "photoHidden", "legacyPhoto"):
            if tag in prev:
                item[tag] = prev[tag]
    else:
        raise ValueError("Выбери действие с фото.")


def media_referenced(db, id_, published_only=False):
    query = "SELECT payload FROM items" + (" WHERE status='published'" if published_only else "")
    return any(json.loads(row[0]).get("photo") == id_ for row in db.execute(query))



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
        if path == "/api/admin/items":
            return self.admin_list()
        if path == "/api/catalog":
            with connect() as db:
                where = "WHERE status='published'" if path == "/api/catalog" else ""
                entries = [dict(json.loads(row["payload"]), id=row["id"], status=row["status"], rev=str(row["updated"]))
                           for row in db.execute(f"SELECT * FROM items {where} ORDER BY position")]
            return self.answer(200, {"items": entries})
        self.error(404)

    def body(self, limit=LIMIT):
        n = self.headers.get("Content-Length", "")
        if not n.isdecimal() or len(n) > 7 or int(n) > limit:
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
        if path == "/api/admin/action":
            return self.admin_action()
        if path != "/api/admin/items":
            return self.error(404)
        return self.save_catalog_item()

    def save_catalog_item(self):
        if self.headers.get_content_type() != "application/json":
            return self.error(400)
        body = self.body(EDITOR_LIMIT)
        if body is None:
            return
        try:
            raw = json.loads(body)
            if not isinstance(raw, dict):
                raise ValueError("Проверь данные формы.")
            item = clean(raw)
            if getattr(self,"limited_editor",False) and "featuredTip" in raw:
                return self.error(403)
            requested = raw.get("id")
            if requested is not None and (not isinstance(requested, str) or not SLUG.fullmatch(requested)):
                raise ValueError("Некорректный номер записи.")
        except (ValueError, UnicodeError) as err:
            return self.error(400, str(err) if type(err) is ValueError else None)
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            id_ = requested or secrets.token_hex(12)
            rev = str(time.time_ns())
            previous = db.execute("SELECT * FROM items WHERE id=?", (id_,)).fetchone() if requested else None
            if requested and (not previous or previous["kind"] != item["kind"] or str(previous["updated"]) != raw.get("rev")):
                return self.error(409)
            try:
                apply_photo(db, item, raw, previous)
                if item["kind"] == "tip" and "featuredTip" in raw:
                    if type(raw["featuredTip"]) is not bool:
                        raise ValueError("Некорректная настройка секрета.")
                    item["featuredTip"] = raw["featuredTip"]
                elif item["kind"] == "tip" and previous:
                    prior = json.loads(previous["payload"])
                    if "featuredTip" in prior:
                        item["featuredTip"] = prior["featuredTip"]
            except ValueError as err:
                db.rollback()
                return self.error(400, str(err))
            payload = json.dumps(item, ensure_ascii=False, allow_nan=False)
            if requested:
                db.execute("UPDATE items SET payload=?,status=?,updated=? WHERE id=?", (payload, raw["status"], rev, id_))
            else:
                position = db.execute("SELECT coalesce(max(position),0)+1 FROM items").fetchone()[0]
                db.execute("INSERT INTO items VALUES(?,?,?,?,?,?)", (id_, item["kind"], payload, raw["status"], position, rev))
        self.answer(200 if requested else 201, {"item": dict(item, id=id_, status=raw["status"], rev=rev)})

    def admin_list(self):
        with connect() as db:
            items = [row_item(row) for row in ordered_rows(db)]
            trash = [row_item(row, True) for row in db.execute("SELECT * FROM deleted_items ORDER BY deleted DESC,id")]
            settings = catalog_settings(db)
        self.answer(200, {"items": items, "trash": trash, "settings": settings})

    def admin_action(self):
        if self.headers.get_content_type() != "application/json":
            return self.error(400)
        body = self.body()
        if body is None:
            return
        try:
            raw = json.loads(body)
            action = raw["action"]
            id_ = raw["id"]
            rev = raw["rev"]
            if not isinstance(id_, str) or not SLUG.fullmatch(id_) or not isinstance(rev, str) or action not in ("trash", "restore", "duplicate", "up", "down", "feature"):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            return self.error(400)
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            table = "deleted_items" if action == "restore" else "items"
            row = db.execute(f"SELECT * FROM {table} WHERE id=?", (id_,)).fetchone()
            if not row or str(row["updated"]) != rev:
                return self.error(409)
            now = time.time_ns()
            if action == "trash":
                db.execute("INSERT INTO deleted_items VALUES(?,?,?,?,?,?,?)", (id_, row["kind"], row["payload"], row["status"], row["position"], now, now))
                db.execute("DELETE FROM items WHERE id=?", (id_,))
            elif action == "restore":
                if db.execute("SELECT 1 FROM items WHERE id=?", (id_,)).fetchone():
                    return self.error(409)
                pos = db.execute("SELECT COALESCE(MAX(position),-1)+1 FROM items").fetchone()[0]
                db.execute("INSERT INTO items VALUES(?,?,?,?,?,?)", (id_, row["kind"], row["payload"], "draft", pos, now))
                db.execute("DELETE FROM deleted_items WHERE id=?", (id_,))
            elif action == "duplicate":
                payload = json.loads(row["payload"])
                payload["title"] = payload["title"][:90] + " (копия)"
                if row["kind"] == "recipe" and not payload.get("photo") and not payload.get("photoHidden"):
                    payload["legacyPhoto"] = payload.get("legacyPhoto", id_)
                if row["kind"] == "tip":
                    payload["featuredTip"] = False
                id_ = secrets.token_hex(12)
                pos = db.execute("SELECT COALESCE(MAX(position),-1)+1 FROM items").fetchone()[0]
                db.execute("INSERT INTO items VALUES(?,?,?,?,?,?)", (id_, row["kind"], json.dumps(payload, ensure_ascii=False), "draft", pos, now))
            elif action == "feature":
                if row["kind"] != "recipe" or row["status"] != "published":
                    return self.error(400, "На главной может быть только опубликованный рецепт.")
                db.execute("INSERT OR REPLACE INTO settings VALUES('featured_id',?)", (id_,))
            else:
                normalize_order(db)
                same_kind = list(db.execute("SELECT id,position FROM items WHERE kind=? ORDER BY position,id", (row["kind"],)))
                idx = next(i for i, other in enumerate(same_kind) if other["id"] == id_)
                next_i = idx + (-1 if action == "up" else 1)
                if 0 <= next_i < len(same_kind):
                    a, b = same_kind[idx], same_kind[next_i]
                    db.execute("UPDATE items SET position=?,updated=? WHERE id=?", (b["position"], now, a["id"]))
                    db.execute("UPDATE items SET position=?,updated=? WHERE id=?", (a["position"], now, b["id"]))
        self.answer(200, {"id": id_})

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

