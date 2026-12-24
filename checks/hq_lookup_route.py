"""Run in isolated fixture DB; no live CRM, no production secrets."""
import base64, json, os, sys, tempfile
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

with tempfile.TemporaryDirectory() as tmp:
    os.environ.update(DATA_DIR=tmp,APP_USER="admin",APP_PASSWORD="lookup-test-owner-password")
    import server, crm_store, manage_users, head_office, bitrix_lookup, bitrix_lookup_routes
    with crm_store.connect() as db: db.execute("DELETE FROM accounts")
    manage_users.import_users([{"login":"Андрей Логинов","manager":crm_store.MANAGERS[0],"password":"lookup-test-manager-password"}])
    def auth(name,password):
        return {"Authorization":"Basic "+base64.b64encode(f"{name}:{password}".encode()).decode(),"X-Requested-With":"OSK-Map"}
    owner=auth("admin",os.environ["APP_PASSWORD"])
    manager=auth("Андрей Логинов","lookup-test-manager-password")
    cli=server.app.test_client()
    def record(id_,name):
        data={"officeId":id_,"name":name,"manager":crm_store.MANAGERS[0],"status":"Не обработан","notes":"not a search key","officePhone":"+79991002030","email":"fake@example.test","services":[]}
        with crm_store.connect() as db: db.execute("INSERT INTO records(id,data,version) VALUES(?,?,1)",(id_,json.dumps(data)))
    def request_(rid,n):
        res=cli.post("/api/head-office-requests",headers=manager,json={"recordId":rid,"comment":"Проверить","requestKey":"lookup-fixture-key-"+str(n)})
        assert res.status_code==201,res.status_code
        return res.json["id"]
    def url(i):return f"/api/head-office-requests/{i}/lookup"
    rid="lookup-fixture-001";record(rid,"Test old snapshot")
    old=request_(rid,1);recent=request_(rid,2)
    assert cli.post(url(recent),json={}).status_code==401
    assert cli.post(url(recent),headers=manager,json={}).status_code==403
    assert cli.post(url(recent),headers={k:v for k,v in owner.items() if k!="X-Requested-With"},json={}).status_code==403
    assert cli.post(url(recent),headers={**owner,"Origin":"https://external.invalid"},json={}).status_code==403
    assert cli.post(url(recent),headers=owner,json={"name":"arbitrary"}).status_code==400
    assert cli.post(url(recent)+"?name=arbitrary",headers=owner,json={}).status_code==400
    assert cli.post(url(recent),headers=owner,data="not-json").status_code==400
    assert cli.post(url(old),headers=owner,json={}).status_code==409
    assert cli.post(url(999999999),headers=owner,json={}).status_code==404
    assert cli.get(url(recent),headers=owner).status_code in (404,405)
    rs=cli.get("/api/head-office-requests",headers=owner).json
    assert next(r for r in rs if r["id"]==recent)["canLookup"]
    assert not next(r for r in rs if r["id"]==old)["canLookup"]
    assert not any(r["canLookup"] for r in cli.get("/api/head-office-requests",headers=manager).json)
    with crm_store.connect() as db:
        db.execute("INSERT OR REPLACE INTO user_section_access VALUES(?,?)",("андрей логинов",json.dumps({"administration":True})))
    assert cli.post(url(recent),headers=manager,json={}).status_code==403
    with patch.dict(os.environ,{"OSK_BITRIX_LOOKUP_URL":"","OSK_BITRIX_LOOKUP_FILE":""}):
        result=cli.post(url(recent),headers=owner,json={})
        assert result.status_code==200 and result.json["status"]=="unavailable" and "no-store" in result.headers["Cache-Control"]
        assert result.json["issues"][0]["code"]=="credential_missing"
    with bitrix_lookup_routes.lock():
        locked=cli.post(url(recent),headers=owner,json={})
        assert locked.status_code==429 and "no-store" in locked.headers["Cache-Control"]
    with crm_store.connect() as db:
        raw,ver=db.execute("SELECT data,version FROM records WHERE id=?",(rid,)).fetchone()
        current=json.loads(raw);current["name"]="Test current name"
        db.execute("UPDATE records SET data=?,version=version+1 WHERE id=?",(json.dumps(current),rid))
        baseline=tuple(db.execute("SELECT * FROM records WHERE id=?",(rid,)).fetchone())
        hist=list(db.execute("SELECT * FROM history WHERE record_id=?",(rid,)))
        req=list(db.execute("SELECT * FROM head_office_requests WHERE record_id=?",(rid,)))
    class Fake:
        def call(self,m,p,timeout):
            if m=="scope":return {"result":["crm","user"]}
            if m=="crm.duplicate.findbycomm":
                return {"result":{"COMPANY":[42]} if p["entity_type"]=="COMPANY" and p["type"]=="PHONE" else {}}
            if m=="crm.company.list":
                if "@ID" in p["filter"]:return {"result":[{"ID":42,"TITLE":"Test owner match","PHONE":[{"VALUE":"+7 999 100 20 30"}],"ASSIGNED_BY_ID":3}]}
                return {"result":[]}
            if m=="crm.company.contact.items.get":return {"result":[{"CONTACT_ID":43}]}
            if m=="crm.contact.list":
                if "@ID" in p["filter"]:return {"result":[{"ID":43,"NAME":"Related","LAST_NAME":"Contact","COMPANY_ID":42}]}
                return {"result":[]}
            if m=="user.get":return {"result":[{"ID":3,"NAME":"Иван","LAST_NAME":"Тестовый"}]}
            return {"result":[]}
    original=bitrix_lookup.lookup
    def fake(a,b,**kw):
        assert a["name"]=="Test old snapshot" and b["name"]=="Test current name"
        assert kw=={"owner_authorized":True}
        return original(a,b,client=Fake(),**kw)
    with patch.object(bitrix_lookup,"lookup",fake):
        res=cli.post(url(recent),headers=owner,json={})
        assert res.status_code==200 and res.json["matches"][0]["match"]=="exact",res.json
        match=res.json["matches"][0]
        assert match["url"]=="https://optik-sk.bitrix24.ru/crm/company/details/42/"
        assert match["owner"]=="Тестовый Иван"
        assert "79991002030" not in res.get_data(as_text=True) and "fake@example.test" not in res.get_data(as_text=True)
        assert all(set(e)=={"kind"} for m in res.json["matches"] for e in m["evidence"])
        linked=next(m for m in res.json["matches"] if m["type"]=="contact")
        assert linked["url"]=="https://optik-sk.bitrix24.ru/crm/contact/details/43/" and linked["match"]=="candidate"
        assert "no-store" in res.headers["Cache-Control"]
    with crm_store.connect() as db:
        assert db.execute("SELECT * FROM records WHERE id=?",(rid,)).fetchone()==baseline
        assert list(db.execute("SELECT * FROM history WHERE record_id=?",(rid,)))==hist
        assert list(db.execute("SELECT * FROM head_office_requests WHERE record_id=?",(rid,)))==req
    def race(a,b,**kw):
        out=fake(a,b,**kw)
        with crm_store.connect() as db:db.execute("UPDATE records SET version=version+1 WHERE id=?",(rid,))
        return out
    with patch.object(bitrix_lookup,"lookup",race):
        res=cli.post(url(recent),headers=owner,json={});assert res.status_code==409 and "matches" not in res.json
    with patch.object(bitrix_lookup,"lookup",side_effect=RuntimeError("secret-token-should-not-leak")):
        res=cli.post(url(recent),headers=owner,json={});assert res.status_code==503 and "secret-token" not in res.get_data(as_text=True)
    with crm_store.connect() as db:latestv=db.execute("SELECT version FROM records WHERE id=?",(rid,)).fetchone()[0]
    done=cli.post(f"/api/head-office-requests/{recent}/resolve",headers=owner,json={"decision":"other_branch","version":latestv,"decisionKey":"lookup-test-resolution-42","confirm":True})
    assert done.status_code==200,done.json
    assert cli.post(url(recent),headers=owner,json={}).status_code==409
    assert not next(r for r in cli.get("/api/head-office-requests",headers=owner).json if r["id"]==recent)["canLookup"]
    assert "no-store" in cli.post(url(recent),headers=owner,json={}).headers["Cache-Control"]
    print("PASS owner-only, all CSRF variants, empty body, latest/closed/trashed checks, no-store, concurrent lock, missing credential, exact/related fake CRM links, no mutation and race/secret redaction")
