"""Covers the independent mount and the production authorization boundary."""
from io import BytesIO, StringIO
from pathlib import Path
import tempfile
import unittest
from urllib.parse import urlencode

from bakery.gateway import build
from bakery import engine


class BakeryMountTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.portal = build(self.temp.name, lambda env: env.get("TEST_OWNER", "anonymous"))
        self.cookie = ""
        self.origin = "https://portal.example.test"

    def tearDown(self):
        self.temp.cleanup()

    def call(self, path, *, method="GET", body="", mime="", actor="owner", cookie=None, origin=True):
        env = {
            "PATH_INFO": path, "REQUEST_METHOD": method, "HTTP_HOST": "portal.example.test",
            "HTTP_ORIGIN": self.origin if origin else "https://elsewhere.test", "CONTENT_TYPE": mime,
            "CONTENT_LENGTH": str(len(body.encode())), "wsgi.input": BytesIO(body.encode()), "wsgi.errors": StringIO(),
            "TEST_OWNER": actor, "HTTP_COOKIE": self.cookie if cookie is None else cookie,
        }
        seen = []
        output = b"".join(self.portal(env, lambda status, headers: seen.append((status, dict(headers)))))
        status, headers = seen[0]
        self.assertNotEqual(status.split()[0], "500", env["wsgi.errors"].getvalue())
        return int(status.split()[0]), headers, output.decode("utf-8")

    def test_owner_bootstrap_and_draft_workflow(self):
        self.assertEqual(self.call("")[1]["Location"], "/baking/")
        self.assertEqual(self.call("/")[1]["Location"], "/baking/login")
        self.assertEqual(self.call("/admin/")[0], 303)
        self.assertEqual(self.call("/login")[0], 200)
        self.assertEqual(self.call("/", actor="anonymous")[1]["Location"], "/login?next=/baking/")
        for path in ("/", "/login", "/setup/", "/admin/", "/api/catalog", "/style.css", "/healthz"):
            self.assertEqual(self.call(path, actor="staff")[0], 404)
            if path != "/":
                self.assertEqual(self.call(path, actor="anonymous")[0], 404)
        pwd = "fake-cinnamon-test-passphrase"
        form = urlencode(dict(password=pwd, confirm=pwd))
        mime = "application/x-www-form-urlencoded"
        self.assertEqual(self.call("/setup/", method="POST", body=form, mime=mime, actor="staff")[0], 404)
        self.assertEqual(self.call("/setup/", method="POST", body=form, mime=mime, actor="owner", origin=False)[0], 403)
        code, headers, _ = self.call("/setup/", method="POST", body=form, mime=mime, actor="owner")
        self.assertEqual(code, 303)
        self.assertEqual(headers["Location"], "/baking/")
        self.assertIn("Path=/baking/; HttpOnly; Secure; SameSite=Strict", headers["Set-Cookie"])
        self.assertNotIn(pwd, (Path(self.temp.name) / "credentials.json").read_text())
        self.cookie = headers["Set-Cookie"].split(";", 1)[0]
        self.assertIn('href="/baking/admin/"', self.call("/")[2])
        self.assertIn('action="/baking/logout"', self.call("/admin/")[2])
        self.assertIn('/baking/api/admin/items', self.call("/admin.js")[2])
        self.assertIn('/baking/api/catalog', self.call("/app.js")[2])
        import json
        self.assertEqual(len(json.loads(self.call("/api/catalog")[2])["items"]), 15)
        self.assertEqual(self.call("/api/admin/items", cookie="")[0], 401)
        self.assertEqual(self.call("/api/admin/items", actor="staff")[0], 404)
        payload = dict(kind="tip", title="Тест", body="Выпечка", status="draft")
        def save(obj, **others):
            return self.call("/api/admin/items", method="POST", body=json.dumps(obj), mime="application/json", **others)
        self.assertEqual(save(payload, origin=False)[0], 403)
        code,_,body = save(payload)
        self.assertEqual(code, 201)
        changed = json.loads(body)["item"]
        self.assertNotIn(changed["id"], self.call("/api/catalog")[2])
        self.assertEqual(save(dict(changed,status="published"))[0], 200)
        self.assertIn(changed["id"], self.call("/api/catalog")[2])
        self.assertEqual(save(changed)[0], 409)
        self.assertEqual(self.call("/starter.json")[0], 404)
        self.assertEqual(self.call("/logout", method="POST")[1]["Location"], "/baking/login")
        self.assertEqual(self.call("/login", method="POST", body=urlencode(dict(password=pwd)), mime=mime, cookie="")[0], 303)
        old_cookie = self.cookie
        self.assertEqual(self.call("/setup/", method="POST", body=form, mime=mime, actor="owner")[0], 303)
        self.assertEqual(self.call("/api/catalog", cookie=old_cookie)[0], 401)

