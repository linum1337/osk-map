"""Owner-only editing, image access, revision guard and trash round-trip."""
import base64
from io import BytesIO
import json
import sqlite3
from contextlib import closing
from checks.bakery_mount import BakeryMountTests
from bakery import engine

# Small valid JPEG (generated with Pillow for test use without a runtime dependency).
JPEG = base64.b64decode("/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAAgACADASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwClRRRXEe0FFFFABRRRQAUUUUAf/9k=")

class FullAdminTests(BakeryMountTests):
    def get(self, path, actor="owner"):
        code, headers, body = self.call(path, actor=actor)
        return code, headers, body
    def list(self):
        return json.loads(self.get("/api/admin/items")[2])
    def save(self, data, actor="owner", origin=True):
        return self.call("/api/admin/items", method="POST", body=json.dumps(data), actor=actor, origin=origin)
    def action(self, item, name, actor="owner", origin=True):
        return self.call("/api/admin/action", method="POST", body=json.dumps(dict(id=item["id"], rev=item["rev"], action=name)), actor=actor, origin=origin)
    def item(self, id_, deleted=False):
        return next(x for x in self.list()["trash" if deleted else "items"] if x["id"]==id_)
    def catalogue(self):
        return json.loads(self.get("/api/catalog","anonymous")[2])
    def test_photo_scope_backup_and_restore(self):
        new = dict(kind="recipe",title="Фото тест",cat="Тест",time="15 минут",qty=4,unit="порций",desc="Рецепт",steps=["Шаг"],ing=[[10,"г","Мука"]],status="draft",photoAction="upload",photoData=base64.b64encode(JPEG).decode())
        code, _, data = self.save(new)
        self.assertEqual(code,201)
        item=json.loads(data)["item"]; photo=item["photo"]; id_=item["id"]
        public=f"/photos/uploaded/{photo}.jpg"; admin=f"/admin/photos/{photo}.jpg"
        self.assertEqual(self.get(public,"anonymous")[0],404)
        self.assertEqual(self.get(admin,"anonymous")[0],401)
        self.assertEqual(self.get(admin,"staff")[0],403)
        self.assertEqual(self.get(admin)[2],JPEG)
        self.assertEqual(self.save(dict(item,status="published"))[0],200)
        item=self.item(id_)
        self.assertEqual(self.get(public,"anonymous")[2],JPEG)
        self.assertEqual(self.action(item,"trash","staff")[0],403)
        self.assertEqual(self.action(item,"trash",origin=False)[0],403)
        self.assertEqual(self.action(item,"trash")[0],200)
        self.assertNotIn(id_,{x["id"] for x in self.catalogue()["items"]})
        self.assertEqual(self.get(public,"anonymous")[0],404)
        self.assertEqual(self.action(item,"restore")[0],409)
        deleted=self.item(id_,True);self.assertEqual(self.action(deleted,"restore")[0],200)
        recovered=self.item(id_);self.assertEqual(recovered["status"],"draft");self.assertEqual(recovered["photo"],photo)
        self.assertEqual(self.get(admin)[2],JPEG)
        backup=self.get("/admin/backup.sqlite3")[2]
        with closing(sqlite3.connect(":memory:")) as db:
            db.deserialize(backup)
            self.assertEqual(db.execute("SELECT jpeg FROM media WHERE id=?",(photo,)).fetchone()[0],JPEG)
    def test_invalid_images_and_drafts(self):
        data=dict(kind="recipe",title="Начатый рецепт",cat="",time="",qty=8,unit="порций",desc="",steps=[],ing=[],status="draft",photoAction="upload",photoData=base64.b64encode(b"<svg><script>alert(1)</script></svg>").decode())
        self.assertEqual(self.save(data)[0],400)
        code,_,body=self.save(dict(data,photoAction="keep"))
        self.assertEqual(code,201)
        item=json.loads(body)["item"]
        self.assertEqual(self.save(dict(item,status="published"))[0],400)
    def test_duplicate_order_feature_and_stale(self):
        cookies=self.item("cookies")
        self.assertEqual(self.action(cookies,"duplicate")[0],200)
        duplicate=next(x for x in self.list()["items"] if x["title"].endswith("(копия)"))
        self.assertEqual(duplicate["status"],"draft")
        self.assertEqual(duplicate["legacyPhoto"],"cookies")
        self.assertEqual(self.action(duplicate,"feature")[0],400)
        first=next(x for x in self.list()["items"] if x["kind"]=="recipe")
        self.assertEqual(self.action(first,"down")[0],200)
        self.assertTrue(self.catalogue()["settings"]["customOrder"])
        self.assertEqual(self.action(first,"trash")[0],409)
        self.assertEqual(self.action(self.item("brownie"),"feature")[0],200)
        self.assertEqual(self.catalogue()["settings"]["featuredId"],"brownie")
    def test_tip_feature_and_api_security(self):
        new=dict(kind="tip",title="Секрет",body="Текст",status="published",featuredTip=True)
        self.assertEqual(self.save(new,actor="anonymous")[0],401)
        self.assertEqual(self.save(new,origin=False)[0],403)
        code,_,body=self.save(new)
        self.assertEqual(code,201)
        id_=json.loads(body)["item"]["id"]
        self.assertTrue(next(x for x in self.catalogue()["items"] if x["id"]==id_)["featuredTip"])
