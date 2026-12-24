"""Use disposable DATA_DIR; verify actual OSK Flask router cannot accept bakery cookie."""
import os
import re
from server import app

base = "https://osk.example.test"
hdr = {"Origin":base}
owner, editor = app.test_client(), app.test_client()
def get(client,p): return client.get(p,base_url=base)
login_page = get(owner,"/login?next=/baking/admin/").get_data(as_text=True)
csrf = re.search(r'name="csrf" value="([^"]+)',login_page).group(1)
r=owner.post("/login",base_url=base,headers=hdr,data={"csrf":csrf,"login":os.environ["APP_USER"],"password":os.environ["APP_PASSWORD"],"next":"/baking/admin/"})
assert r.status_code==303
r=owner.post("/baking/admin/editor-account/",base_url=base,headers=hdr,data={"action":"save","login":"editor-test","password":"test-only-pass123","repeat":"test-only-pass123"})
assert r.status_code==200
assert get(editor,"/baking/editor/").status_code==303
r=editor.post("/baking/editor/login",base_url=base,headers=hdr,data={"login":"editor-test","password":"test-only-pass123"})
assert r.status_code==303
cookie=r.headers["Set-Cookie"];assert "Path=/baking" in cookie and "osk_session" not in cookie
assert get(editor,"/baking/editor/").status_code==200
assert get(editor,"/baking/editor/api/items").status_code==200
for p in ("/api/me","/api/records","/baking/api/admin/items","/baking/admin/editor-account/","/baking/admin/backup.sqlite3"):
    assert get(editor,p).status_code==401,p
assert get(editor,"/admin/").status_code in (302,303,401,403)
# Even if one manually sends editor cookie on an OSK path, it is not an OSK session.
malicious=app.test_client(use_cookies=False)
assert malicious.get("/api/me",base_url=base,headers={"Cookie":cookie.split(";",1)[0]}).status_code==401
assert len(get(editor,"/baking/api/catalog").json["items"])==25
assert get(owner,"/baking/admin/").status_code==200
print("PASS actual OSK router: isolated path cookie; forged cross-path cookie no access; own materials readable; public catalog unchanged; owner unchanged.")
