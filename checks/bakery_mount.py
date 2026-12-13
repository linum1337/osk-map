"""The safe public catalog and owner-only editor use separate entry points."""
from io import BytesIO, StringIO
import json
import tempfile
import unittest

from bakery.gateway import build
from bakery import engine
from contextlib import closing


class BakeryMountTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.portal = build(self.temp.name, lambda env: env.get("TEST_OWNER", "anonymous"))

    def tearDown(self):
        self.temp.cleanup()

    def call(self, path, *, method="GET", body="", actor="anonymous", origin=True):
        env = {
            "PATH_INFO": path, "REQUEST_METHOD": method, "HTTP_HOST": "portal.example.test",
            "HTTP_ORIGIN": "https://portal.example.test" if origin else "https://other.invalid",
            "CONTENT_TYPE": "application/json", "CONTENT_LENGTH": str(len(body.encode())),
            "wsgi.input": BytesIO(body.encode()), "wsgi.errors": StringIO(), "TEST_OWNER": actor,
        }
        seen = []
        response = b"".join(self.portal(env, lambda status, headers: seen.append((status, dict(headers)))))
        status, headers = seen[0]
        self.assertNotEqual(status.split()[0], "500", env["wsgi.errors"].getvalue())
        return int(status.split()[0]), headers, response

    def test_public_can_read_but_not_edit(self):
        self.assertEqual(self.call("")[1]["Location"], "/baking/")
        self.assertEqual(self.call("/")[0], 200)
        self.assertNotIn(b'href="/baking/admin/"', self.call("/")[2])
        self.assertNotIn(b"#diary", self.call("/")[2])
        self.assertIn(b"#secrets", self.call("/")[2])
        self.assertIn(b"/baking/photos/v1/brand-mark.webp", self.call("/")[2])
        header = self.call("/")[2].split(b"</header>", 1)[0]
        self.assertIn(b'<img class="brand-lockup" src="/baking/photos/v1/brand-lockup.webp"', header)
        self.assertNotIn(b'<img class="brand-mark"', header)
        self.assertNotIn(b'<span>'+ "Мука и магия".encode() + b'</span>', header)
        self.assertNotIn(b"localStorage", self.call("/app.js")[2])
        for path in ("/app.js", "/style.css", "/tart.svg", "/icon.svg", "/api/catalog"):
            self.assertEqual(self.call(path)[0], 200, path)
        self.assertEqual(self.call("/editorial.css")[0], 200)
        for name in ("hero","cookies","brownie","muffins","vanilla-cupcakes","apple-crumble","cocoa-sponge","shortbread","meringue","cinnamon-rolls","berry-galette","vanilla-cheesecake","oatmeal-raisin","chocolate-truffles","brand-mark","brand-lockup"):
            code, headers, photo = self.call(f"/photos/v1/{name}.webp")
            self.assertEqual((code, headers["Content-Type"]), (200, "image/webp"))
            self.assertTrue(photo.startswith(b"RIFF") and b"WEBP" in photo[:16])
        self.assertEqual(self.call("/photos/v1/missing.webp")[0], 404)
        self.assertEqual(self.call("/photos/v1/credentials.json")[0], 404)
        self.assertEqual(self.call("/admin/")[1]["Location"], "/login?next=/baking/admin/")
        for path in ("/admin.js", "/admin/backup.sqlite3", "/api/admin/items"):
            self.assertEqual(self.call(path)[0], 401, path)
            self.assertEqual(self.call(path, actor="staff")[0], 403, path)
        self.assertEqual(self.call("/admin/", actor="staff")[0], 403)
        self.assertEqual(self.call("/admin/", actor="owner")[0], 200)
        self.assertEqual(self.call("/setup/", actor="owner")[0], 404)
        self.assertNotIn("Set-Cookie", self.call("/admin/", actor="owner")[1])
        self.assertIn(b'href="/admin/"', self.call("/admin/", actor="owner")[2])
        self.assertEqual(self.call("/api/admin/items", method="POST", body="{}", actor="staff")[0], 403)
        self.assertEqual(self.call("/api/admin/items", method="POST", body="{}", actor="owner", origin=False)[0], 403)

    def test_drafts_do_not_leak(self):
        def catalog():
            return json.loads(self.call("/api/catalog")[2])["items"]
        def save(obj):
            return self.call("/api/admin/items", method="POST", body=json.dumps(obj), actor="owner")
        published = catalog()
        self.assertEqual(len(published), 25)
        self.assertEqual(sum(r["kind"] == "recipe" for r in published), 13)
        self.assertEqual(sum(r["kind"] == "tip" for r in published), 12)
        self.assertFalse(any("rev" in item or "status" in item for item in published))
        payload = dict(kind="tip", title="Тест", body="Выпечка", status="draft")
        code, _, body = save(payload)
        self.assertEqual(code, 201)
        changed = json.loads(body)["item"]
        self.assertNotIn(changed["id"], {item["id"] for item in catalog()})
        self.assertEqual(save(dict(changed,status="published"))[0], 200)
        self.assertIn(changed["id"], {item["id"] for item in catalog()})
        self.assertEqual(save(changed)[0], 409)


    def test_collection_update_preserves_drafts_and_is_idempotent(self):
        self.call("/")
        with closing(engine.connect()) as db, db:
            db.execute("DELETE FROM items WHERE position>=15")
            db.execute("DELETE FROM migration WHERE name='starter-2'")
            db.execute("UPDATE items SET payload=?,status='draft' WHERE id='cookies'",
                       (json.dumps({"kind":"recipe", "title":"Edited recipe"}),))
        engine.init()
        engine.init()
        with closing(engine.connect()) as db:
            row = db.execute("SELECT payload,status FROM items WHERE id='cookies'").fetchone()
            self.assertEqual((json.loads(row[0])["title"], row[1]), ("Edited recipe", "draft"))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM items").fetchone()[0], 25)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM migration").fetchone()[0], 2)
