"""The safe public catalog and owner-only editor use separate entry points."""
from io import BytesIO, StringIO
import json
import tempfile
import unittest

from bakery.gateway import build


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
        for path in ("/app.js", "/style.css", "/tart.svg", "/icon.svg", "/api/catalog"):
            self.assertEqual(self.call(path)[0], 200, path)
        self.assertEqual(self.call("/editorial.css")[0], 200)
        for name in ("hero","cookies","brownie","muffins","vanilla-cupcakes","apple-crumble","cocoa-sponge","shortbread","meringue","cinnamon-rolls"):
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
        self.assertEqual(len(published), 15)
        self.assertFalse(any("rev" in item or "status" in item for item in published))
        payload = dict(kind="tip", title="Тест", body="Выпечка", status="draft")
        code, _, body = save(payload)
        self.assertEqual(code, 201)
        changed = json.loads(body)["item"]
        self.assertNotIn(changed["id"], {item["id"] for item in catalog()})
        self.assertEqual(save(dict(changed,status="published"))[0], 200)
        self.assertIn(changed["id"], {item["id"] for item in catalog()})
        self.assertEqual(save(changed)[0], 409)
