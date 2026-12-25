"""Synthetic integration checks for the owner-only Bitrix status flow."""
import collections
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

# Isolated test data; never read the production database or real connection.
ROOT = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0,str(ROOT))
TEMP=tempfile.TemporaryDirectory(prefix="osk-status-test-")
os.environ["DATA_DIR"]=TEMP.name
os.environ["APP_USER"]="status-test-owner"
os.environ["APP_PASSWORD"]="synthetic-only-password"
os.environ["OSK_BITRIX_LOOKUP_URL"]=""
os.environ["OSK_BITRIX_LOOKUP_FILE"]=""
import server
import bitrix_status,bitrix_lookup,crm_store,head_office,section_access,auth_store

APP=server.app
ORIGIN="https://localhost"
BASE=bitrix_status.PREFIX
HDR={"X-Requested-With":"OSK-Map","Origin":ORIGIN}
OWNER=server.USERNAME
PASSWORD=server.PASSWORD
FAKE="https://optik-sk.bitrix24.ru/rest/123/fakesyntheticcredential/"
VISIBLE={101,103,109,110,113}
CALLS=[]


class FakeCRM:
    def __init__(self, base=None):
        assert base==FAKE
    def call(self, method, params, timeout):
        CALLS.append((method,copy.deepcopy(params)))
        if method=="scope":
            return {"result":["crm"]}
        assert method=="crm.company.list",method
        assert set(params)=={"filter","select","order","start"}
        assert params["select"]==["ID"] and params["start"]==0 and set(params["filter"])=={"@ID"}
        requested=params["filter"]["@ID"]
        assert len(requested)<=bitrix_status.BATCH
        found=sorted(VISIBLE&set(requested))
        return {"result":[{"ID":str(x)} for x in found],"total":len(found)}


def record(i,crm=None,status="Не обработан",**kw):
    d={"officeId":"office-"+str(i),"name":"Региональная связь "+str(i),"city":"Москва",
        "region":"Московская область","lon":37,"manager":"Логинов Андрей",
        "notes":"Не меняется","website":"https://example.test","email":"fake@example.test",
        "status":status,"crmMatches":[{"id":str(crm),"url":f"https://optik-sk.bitrix24.ru/crm/company/details/{crm}/"}] if crm else []}
    d.update(kw)
    return d


def records():
    a=[record(1,101),record(2,103,status="В работе"),record(3,104),record(4,109,status=crm_store.HEAD_OFFICE_STATUS),
       record(5,109,hiddenReason="excluded"),record(6,109,city="Санкт-Петербург"),record(7,109,name="Ростелеком"),
       record(8,None),record(9,110,status="Предложение отправлено"),
       record(10,109,crmMatches=[{"id":"109"},{"id":"110"}]),record(11,109),record(12,101,status="Завершён"),
       record(13,113),record(14,101,crmMatches=[{"id":"101","url":"https://optik-sk.bitrix24.ru/crm/company/details/103/"}])]
    # Explicit canonical company source is also an exact reference; other CRM
    # entity links never become company matches.
    a.append(record(15,None,fromBitrix=True,source="https://optik-sk.bitrix24.ru/crm/company/details/101/"))
    a.append(record(16,None,bitrixUrl="https://optik-sk.bitrix24.ru/crm/contact/details/101/"))
    del a[12]["status"]
    return a


def seed():
    with crm_store.connect() as c:
        c.execute("DELETE FROM bitrix_status_previews")
        c.execute("DELETE FROM bitrix_status_runs")
        c.execute("DELETE FROM head_office_resolutions")
        c.execute("DELETE FROM head_office_requests")
        c.execute("DELETE FROM client_trash")
        c.execute("DELETE FROM history")
        c.execute("DELETE FROM admin_history")
        c.execute("DELETE FROM records")
        c.execute("UPDATE workspace_settings SET value='null' WHERE key='visibleIds'")
        c.execute("UPDATE workspace_settings SET value='{}' WHERE key='cityCentres'")
        for r in records():
            c.execute("INSERT INTO records VALUES(?,?,1)",(r["officeId"],json.dumps(r,ensure_ascii=False)))
        # A current HQ request protects a company even when its local status
        # has not yet been changed to the special display status.
        r=next(x for x in records() if x["officeId"]=="office-11")
        c.execute("INSERT INTO head_office_requests(record_id,snapshot,history,comment,created_by,request_key) VALUES(?,?,?,?,?,?)",
                  ("office-11",json.dumps(r),json.dumps([]),"Тест","owner","synthetic-request-abc"))
        # Explicit other-branch trash record is not a live row.
        r=record(99,101,status="Завершён")
        c.execute("INSERT INTO client_trash(record_id,data,version,history,deleted_by,reason) VALUES(?,?,?,?,?,?)",
                  ("office-99",json.dumps(r),1,"[]","owner","Работает другой филиал"))
    CALLS.clear()


def db_state():
    with crm_store.connect() as c:
        return {rid:(json.loads(data),version) for rid,data,version in c.execute("SELECT id,data,version FROM records")}


def login(client,user=OWNER,password=PASSWORD):
    assert client.get("/login?next=/admin/",base_url=ORIGIN).status_code==200
    with client.session_transaction(base_url=ORIGIN) as sess:
        csrf=sess["login_csrf"]
    result=client.post("/login?next=/admin/",base_url=ORIGIN,data={"login":user,"password":password,"csrf":csrf},headers={"Origin":ORIGIN})
    assert result.status_code==303,result.status_code


def post(client, route, data, headers=HDR):
    return client.post(BASE+route,base_url=ORIGIN,json=data,headers=headers)


def preview(client):
    res=post(client,"/preview",{})
    assert res.status_code==200,res.get_json()
    p=res.get_json(); token=p["token"]
    while not p["ready"]:
        res=post(client,"/step",{"token":token})
        assert res.status_code==200,res.get_json()
        p=res.get_json()
    return token,p["summary"]


class BitrixStatusTests(unittest.TestCase):
    def setUp(self):
        seed()
        self.web=APP.test_client()
        login(self.web)
        self.patches=[patch.object(bitrix_lookup,"webhook_url",return_value=FAKE),
                      patch.object(bitrix_lookup,"RestClient",FakeCRM)]
        for p in self.patches:p.start()
    def tearDown(self):
        for p in reversed(self.patches):p.stop()

    def test_owner_session_only_and_csrf(self):
        unauth=APP.test_client()
        self.assertEqual(post(unauth,"/preview",{}).status_code,401)
        self.assertEqual(post(self.web,"/preview",{},{}).status_code,403)
        self.assertEqual(post(self.web,"/preview",{},{"Origin":"https://elsewhere.test","X-Requested-With":"OSK-Map"}).status_code,403)
        self.assertEqual(post(self.web,"/preview",{"ids":[101]}).status_code,400)
        for route in ("/preview","/step","/apply"):
            self.assertIn(self.web.get(BASE+route,base_url=ORIGIN).status_code,(404,405))
        manager=APP.test_client()
        p="synthetic-manager-password"
        # Use a synthetic local password hash independent of platform scrypt support.
        from werkzeug.security import generate_password_hash
        with crm_store.connect() as c:
            c.execute("INSERT OR REPLACE INTO accounts(login,display_name,manager,password_hash) VALUES(?,?,?,?)",
                      (auth_store.normalize("Тест Статус"),"Тест Статус","Логинов Андрей",generate_password_hash(p,method="pbkdf2:sha256")))
        # Grant this manager normal admin access; owner-only API still denies.
        with crm_store.connect() as c:
            c.execute("INSERT OR REPLACE INTO user_section_access VALUES(?,?)",
             (auth_store.normalize("Тест Статус"),json.dumps({"administration":True})))
        login(manager,"Тест Статус",p)
        self.assertEqual(post(manager,"/preview",{}).status_code,403)
        self.assertNotIn(b'bitrix-status-card',manager.get("/admin/",base_url=ORIGIN).data)
        self.assertEqual(manager.get("/admin/bitrix-status.js",base_url=ORIGIN).status_code,403)
        self.assertIn(b'bitrix-status-card',self.web.get("/admin/",base_url=ORIGIN).data)

    def test_preview_atomic_apply_and_backup(self):
        before=db_state()
        token,s=preview(self.web)
        self.assertEqual(db_state(),before)
        self.assertEqual(s["portalRows"],16)
        self.assertEqual(s["protectedRows"],2)
        self.assertEqual(s["trashRows"],1)
        self.assertEqual(s["hiddenRows"],3)
        self.assertEqual(s["ambiguousRows"],3)
        self.assertEqual(s["totalIds"],5)
        self.assertEqual(s["verifiedIds"],4)
        self.assertEqual(s["confirmedRows"],6)
        self.assertEqual(s["unconfirmedRows"],1)
        self.assertEqual(s["alreadyRows"],1)
        self.assertEqual(s["changeRows"],5)
        self.assertEqual(s["changeByStatus"],{"Не обработан":3,"Предложение отправлено":1,"Завершён":1})
        self.assertEqual(post(self.web,"/apply",{"token":token,"confirm":False}).status_code,400)
        self.assertEqual(db_state(),before)
        response=post(self.web,"/apply",{"token":token,"confirm":True})
        self.assertEqual(response.status_code,200,response.get_json())
        result=response.get_json()
        self.assertEqual(result["updated"],5)
        after=db_state()
        for rid in before:
            if rid in {"office-1","office-9","office-12","office-13","office-15"}:
                self.assertEqual(after[rid][0],dict(before[rid][0],status="В работе"))
                self.assertEqual(after[rid][1],before[rid][1]+1)
            else:
                self.assertEqual(after[rid],before[rid])
        with crm_store.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM client_trash WHERE restored_at IS NULL").fetchone()[0],1)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM history WHERE actor=?",(OWNER,)).fetchone()[0],5)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM admin_history WHERE action='bitrix_status'").fetchone()[0],1)
        snap=self.web.get(result["snapshotUrl"],base_url=ORIGIN)
        self.assertEqual(snap.status_code,200)
        saved=snap.get_json()["records"]
        self.assertEqual(len(saved),5)
        self.assertEqual(next(x for x in saved if x["recordId"]=="office-13")["hadStatus"],False)
        self.assertNotIn(b"fake@example.test",snap.data)
        self.assertNotIn(FAKE.encode(),snap.data)
        self.assertEqual(APP.test_client().get(result["snapshotUrl"],base_url=ORIGIN).status_code,401)
        again=post(self.web,"/apply",{"token":token,"confirm":True})
        self.assertTrue(again.get_json()["alreadyApplied"])
        self.assertEqual(db_state(),after)

    def test_concurrent_record_change_aborts_all(self):
        token,s=preview(self.web)
        with crm_store.connect() as c:
            c.execute("UPDATE records SET version=version+1 WHERE id='office-9'")
        before=db_state()
        res=post(self.web,"/apply",{"token":token,"confirm":True})
        self.assertEqual(res.status_code,409)
        self.assertEqual(db_state(),before)
        with crm_store.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM bitrix_status_runs").fetchone()[0],0)

    def test_new_hq_scope_and_credential_changes_abort(self):
        token,s=preview(self.web)
        with crm_store.connect() as c:
            c.execute("UPDATE workspace_settings SET value=? WHERE key='visibleIds'",(json.dumps(["office-1"]),))
        self.assertEqual(post(self.web,"/apply",{"token":token,"confirm":True}).status_code,409)
        seed()
        token,s=preview(self.web)
        with patch.object(bitrix_lookup,"webhook_url",return_value=FAKE.replace("fake","different")):
            self.assertEqual(post(self.web,"/apply",{"token":token,"confirm":True}).status_code,409)

    def test_nonrequested_ids_or_partial_result_stop_preview(self):
        res=post(self.web,"/preview",{});token=res.get_json()["token"];before=db_state()
        with patch.object(FakeCRM,"call",return_value={"result":[{"ID":"999999"}],"total":1}):
            self.assertEqual(post(self.web,"/step",{"token":token}).status_code,422)
        self.assertEqual(post(self.web,"/apply",{"token":token,"confirm":True}).status_code,409)
        with patch.object(FakeCRM,"call",return_value={"result":[{"ID":"101"}],"next":50}):
            self.assertEqual(post(self.web,"/step",{"token":token}).status_code,422)
        self.assertEqual(db_state(),before)

    def test_transaction_rolls_back_if_write_fails(self):
        token,s=preview(self.web);before=db_state()
        with crm_store.connect() as c:
            c.execute("CREATE TRIGGER status_test_failure BEFORE UPDATE ON records WHEN NEW.id='office-9' BEGIN SELECT RAISE(ABORT,'synthetic failure'); END")
        try:
            self.assertEqual(post(self.web,"/apply",{"token":token,"confirm":True}).status_code,503)
            self.assertEqual(db_state(),before)
            with crm_store.connect() as c:self.assertEqual(c.execute("SELECT COUNT(*) FROM bitrix_status_runs").fetchone()[0],0)
        finally:
            with crm_store.connect() as c:c.execute("DROP TRIGGER status_test_failure")

    def test_multi_batch_expiration_and_supersession(self):
        # Force two small batches to test exact progress and no premature apply.
        with patch.object(bitrix_status,"BATCH",2):
            first=post(self.web,"/preview",{}).get_json()
            token=first["token"]
            self.assertEqual(first["totalIds"],5)
            self.assertEqual(post(self.web,"/apply",{"token":token,"confirm":True}).status_code,409)
            offsets=[]
            for _ in range(3):
                res=post(self.web,"/step",{"token":token})
                self.assertEqual(res.status_code,200)
                offsets.append(res.get_json()["checkedIds"])
            self.assertEqual(offsets,[2,4,5])
            self.assertTrue(res.get_json()["ready"])
            self.assertEqual(res.get_json()["summary"]["verifiedIds"],4)
        second=post(self.web,"/preview",{}).get_json()["token"]
        self.assertEqual(post(self.web,"/apply",{"token":token,"confirm":True}).status_code,409)
        with crm_store.connect() as c:
            c.execute("UPDATE bitrix_status_previews SET created_at=0")
        self.assertEqual(post(self.web,"/step",{"token":second}).status_code,409)

    def test_no_accessible_id_means_no_change(self):
        with patch.object(FakeCRM,"call",side_effect=[{"result":["crm"]},{"result":[],"total":0}]):
            token,s=preview(self.web)
        self.assertEqual(s["verifiedIds"],0)
        self.assertEqual(s["changeRows"],0)
        self.assertEqual(s["unconfirmedRows"],s["eligibleRows"])
        before=db_state()
        self.assertEqual(post(self.web,"/apply",{"token":token,"confirm":True}).status_code,409)
        self.assertEqual(db_state(),before)

    def test_scale_1050_cards(self):
        # Representative volume; all records and IDs are purely synthetic.
        with crm_store.connect() as c:
            c.execute("DELETE FROM head_office_requests")
            c.execute("DELETE FROM records")
            for n in range(1,1051):
                status="Не обработан" if n<=900 else "В работе" if n<=1040 else crm_store.HEAD_OFFICE_STATUS
                r=record(5000+n,100000+n,status=status)
                c.execute("INSERT INTO records VALUES(?,?,1)",(r["officeId"],json.dumps(r,ensure_ascii=False)))
        with patch(__name__+".VISIBLE",set(range(100001,101051))):
            token,s=preview(self.web)
        self.assertEqual(s["totalIds"],1040)
        self.assertEqual(s["verifiedIds"],1040)
        self.assertEqual(s["changeRows"],900)
        self.assertEqual(s["alreadyRows"],140)
        self.assertEqual(s["protectedRows"],10)
        result=post(self.web,"/apply",{"token":token,"confirm":True})
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.get_json()["updated"],900)
        after=db_state()
        self.assertEqual(sum(r[0]["status"]=="В работе" for r in after.values()),1040)
        self.assertEqual(sum(r[0]["status"]==crm_store.HEAD_OFFICE_STATUS for r in after.values()),10)


if __name__=="__main__":
    if "--serve" in sys.argv:
        # Local-only browser test harness, with the same synthetic fixture.
        from werkzeug.serving import make_server
        seed()
        with patch.object(bitrix_lookup,"webhook_url",return_value=FAKE), patch.object(bitrix_lookup,"RestClient",FakeCRM):
            srv=make_server("127.0.0.1",0,APP,threaded=True)
            print(srv.server_port,flush=True)
            srv.serve_forever()
    else:
        unittest.main()
