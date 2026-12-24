"""Isolated editor account, explicit capabilities, CSRF, revocation and no data leak."""
import base64
import json
import re
import tempfile
import unittest
from io import BytesIO, StringIO
from pathlib import Path
from urllib.parse import urlencode
from werkzeug.middleware.dispatcher import DispatcherMiddleware
from werkzeug.test import Client
from werkzeug.wrappers import Response
from bakery import engine
from bakery.gateway import build
from checks.bakery_admin_full import JPEG

class BakeryEditorRoleTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.portal=build(self.temp.name, lambda env:env.get("HTTP_X_TEST_USER","anonymous"))
        self.app=DispatcherMiddleware(lambda e,s:Response("owner only", status=401)(e,s),{"/baking":self.portal})
        self.client=Client(self.app,Response)
        self.owner=Client(self.app,Response)
        self.origin="https://portal.example.test"
        self.owner_headers={"X-Test-User":"owner","Origin":self.origin}
    def tearDown(self): self.temp.cleanup()
    def request(self,client,p,method="GET",**kw):
        return client.open(p,method=method,base_url=self.origin,**kw)
    def provision(self,action="save",password="test-only-auth-2026"):
        return self.request(self.owner,"/baking/admin/editor-account/","POST",headers=self.owner_headers,data={"action":action,"login":"edit-demo","password":password,"repeat":password})
    def login(self):
        return self.request(self.client,"/baking/editor/login","POST",headers={"Origin":self.origin},data={"login":"edit-demo","password":"test-only-auth-2026"})
    def setup_session(self):
        self.assertEqual(self.provision().status_code,200)
        response=self.login();self.assertEqual(response.status_code,303)
        cookie=response.headers["Set-Cookie"];self.assertIn("Secure",cookie);self.assertIn("HttpOnly",cookie);self.assertIn("SameSite=Strict",cookie);self.assertIn("Path=/baking",cookie)
        page=self.request(self.client,"/baking/editor/"); self.assertEqual(page.status_code,200)
        self.assertNotIn("В админку ОСК",page.get_data(as_text=True));self.assertNotIn("Резервная копия",page.get_data(as_text=True))
        self.csrf=re.search(r'name="bakery-csrf" content="([^"]+)"',page.get_data(as_text=True)).group(1)
        return self.csrf
    def save(self,obj,token=True,origin=True):
        hdr={"Origin":self.origin if origin else "https://evil.example"}
        if token: hdr["X-Bakery-CSRF"]=self.csrf
        return self.request(self.client,"/baking/editor/api/items","POST",headers=hdr,json=obj)
    def test_isolation(self):
        self.assertEqual(self.request(self.client,"/baking/editor/").status_code,303)
        self.assertEqual(self.request(self.client,"/baking/editor/api/items").status_code,401)
        self.assertEqual(self.request(self.client,"/baking/admin/editor-account/").status_code,401)
        self.assertEqual(self.request(self.client,"/baking/admin/editor-account/","POST",headers={"Origin":self.origin},data={"action":"disable"}).status_code,401)
        self.setup_session()
        for p in ("/baking/admin/backup.sqlite3","/baking/admin/editor-account/","/baking/api/admin/items","/baking/admin.js","/api/records","/admin/"):
            self.assertIn(self.request(self.client,p).status_code,(401,403),p)
        self.assertEqual(self.request(self.client,"/baking/api/admin/action","POST",headers={"Origin":self.origin},json={}).status_code,401)
        self.assertEqual(self.request(self.client,"/baking/editor/api/action","POST",headers={"Origin":self.origin,"X-Bakery-CSRF":self.csrf},json={}).status_code,404)
        self.assertEqual(self.request(self.client,"/baking/editor.js").status_code,200)
        self.assertEqual(self.request(self.client,"/baking/editor/api/items").get_json().keys(),{"items"})
        self.assertEqual(len(self.request(self.client,"/baking/editor/api/items").get_json()["items"]),25)
        self.assertEqual(Path(self.temp.name,"editor-auth.sqlite3").stat().st_mode & 0o777,0o600)
        # Separate auth DB is not part of recipe backup.
        backup=self.request(self.owner,"/baking/admin/backup.sqlite3",headers=self.owner_headers)
        self.assertNotIn(b"password_hash",backup.data)
        self.assertNotIn(b"test-only-auth-2026",backup.data)
    def test_csrf_recipe_image_tip(self):
        self.setup_session()
        recipe=dict(kind="recipe",title="Тест",cat="Печенье",time="15 минут",qty=4,unit="штук",desc="Тест",ing=[[10,"г","Мука"]],steps=["Смешать"],status="draft",photoAction="upload",photoData=base64.b64encode(JPEG).decode())
        self.assertEqual(self.save(recipe,token=False).status_code,403)
        self.assertEqual(self.save(recipe,origin=False).status_code,403)
        response=self.save(recipe);self.assertEqual(response.status_code,201);item=response.get_json()["item"]
        photo=item["photo"]; self.assertEqual(self.request(self.client,f"/baking/editor/photos/{photo}.jpg").data,JPEG)
        self.assertEqual(self.request(Client(self.app,Response),f"/baking/editor/photos/{photo}.jpg").status_code,401)
        self.assertEqual(self.request(self.client,f"/baking/photos/uploaded/{photo}.jpg").status_code,404)
        self.assertEqual(self.save(dict(item,status="published")).status_code,200)
        self.assertEqual(self.request(self.client,f"/baking/photos/uploaded/{photo}.jpg").data,JPEG)
        self.assertEqual(self.save(dict(kind="tip",title="Тест",body="Текст",status="published",featuredTip=True)).status_code,403)
        self.assertEqual(self.save(dict(kind="tip",title="Тест",body="Текст",status="published")).status_code,201)
    def test_revocation_and_limit(self):
        self.setup_session()
        self.assertEqual(self.login().status_code,303)
        self.assertEqual(self.provision(password="new-test-password").status_code,200)
        self.assertEqual(self.request(self.client,"/baking/editor/api/items").status_code,401)
        for i in range(8):self.assertEqual(self.login().status_code,401)
        self.assertEqual(self.login().status_code,429)
        self.assertEqual(self.provision().status_code,200)
        self.assertEqual(self.login().status_code,303)
        page=self.request(self.client,"/baking/editor/").get_data(as_text=True)
        csrf=re.search(r'name="bakery-csrf" content="([^"]+)"',page).group(1)
        self.assertEqual(self.request(self.client,"/baking/editor/logout","POST",headers={"Origin":self.origin},data={"csrf":"invalid"}).status_code,403)
        self.assertEqual(self.request(self.client,"/baking/editor/logout","POST",headers={"Origin":self.origin},data={"csrf":csrf}).status_code,303)
        self.assertEqual(self.request(self.client,"/baking/editor/api/items").status_code,401)
        self.assertEqual(self.provision(action="disable").status_code,200)
        self.assertEqual(self.login().status_code,401)
if __name__=="__main__":unittest.main()
