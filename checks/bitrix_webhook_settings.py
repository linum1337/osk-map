"""Owner-only webhook settings. All credentials below are synthetic canaries."""
import base64,gzip,io,json,os,sqlite3,stat,subprocess,sys,tarfile,tempfile
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

with tempfile.TemporaryDirectory() as tmp:
    data=Path(tmp)/"data";data.mkdir()
    with sqlite3.connect(data/"crm.sqlite3") as db:db.execute("CREATE TABLE fixture_marker(id INTEGER)")
    os.environ.update(DATA_DIR=str(data),APP_USER="admin",APP_PASSWORD="synthetic-owner-admin-pass-42",OSK_BITRIX_LOOKUP_URL="",OSK_BITRIX_LOOKUP_FILE="")
    import server,crm_store,manage_users,bitrix_lookup,bitrix_webhook_store,bitrix_webhook_admin,portable_backup,site_backup,database_dump
    with crm_store.connect() as db:db.execute("DELETE FROM accounts")
    manage_users.import_users([{"login":"Андрей Логинов","manager":crm_store.MANAGERS[0],"password":"synthetic-manager-password"}])
    with crm_store.connect() as db:db.execute("INSERT OR REPLACE INTO user_section_access VALUES(?,?)",("андрей логинов",json.dumps({"administration":True})))
    def auth(name,password):return {"Authorization":"Basic "+base64.b64encode(f"{name}:{password}".encode()).decode(),"X-Requested-With":"OSK-Map"}
    owner=auth("admin",os.environ["APP_PASSWORD"]);manager=auth("Андрей Логинов","synthetic-manager-password")
    cli=server.app.test_client();url="/api/admin/bitrix-connection";secure="https://portal.example.test"
    good="https://"+bitrix_lookup.HOST+"/rest/1/SYNTHETIC_OLD_CANARY_20261224/"
    new="https://"+bitrix_lookup.HOST+"/rest/1/SYNTHETIC_NEW_CANARY_20261224/"
    bad="https://"+bitrix_lookup.HOST+"/rest/1/SYNTHETIC_BAD_CANARY_20261224/"
    malformed="https://"+bitrix_lookup.HOST+"/rest/1/SYNTHETIC_WRONG_QUERY_CANARY/"
    fallback="https://"+bitrix_lookup.HOST+"/rest/1/SYNTHETIC_FALLBACK_CANARY/"
    canaries=[v.rstrip("/").rsplit("/",1)[1] for v in (good,new,bad,malformed,fallback)]
    calls=[]
    def fake(self,method,params,timeout):
        calls.append((method,params))
        assert method in ("scope","crm.company.list") and timeout==4
        if self._base==bad:return {"result":["im"]}
        if method=="scope":return {"result":["crm","user"]}
        assert params=={"filter":{"=ID":2147483647},"select":["ID"],"start":0}
        if self._base==malformed:return {"result":[{"ID":42,"TITLE":"unexpected synthetic private value"}]}
        return {"result":[]}
    def post(body,headers=owner,path=url,base=secure):
        res=cli.post(path,headers=headers,json=body,base_url=base)
        assert "no-store" in res.headers["Cache-Control"]
        assert not any(c in res.get_data(as_text=True) for c in canaries)
        assert "unexpected synthetic private value" not in res.get_data(as_text=True)
        return res
    assert cli.get(url,base_url=secure).status_code==401
    assert cli.get(url,headers=manager,base_url=secure).status_code==403
    assert post({"webhook":good},manager).status_code==403
    assert post({},manager,url+"/check").status_code==403
    assert post({"webhook":good},{k:v for k,v in owner.items() if k!="X-Requested-With"}).status_code==403
    assert post({"webhook":good},{**owner,"Origin":"https://evil.invalid"}).status_code==403
    assert post({"webhook":good},base="http://portal.example.test").status_code==403
    assert post({"webhook":good,"arbitrary":1}).status_code==400
    assert post({"webhook":good},path=url+"?x=1").status_code==400
    assert cli.get(url,headers=owner,base_url=secure).json=={"configured":False}
    owner_html=cli.get("/admin/",headers=owner,base_url=secure).get_data(as_text=True)
    manager_html=cli.get("/admin/",headers=manager,base_url=secure).get_data(as_text=True)
    assert 'id="bitrix-connection-card"' in owner_html and 'type="password"' in owner_html
    assert 'id="bitrix-connection-card"' not in manager_html
    with patch.object(bitrix_lookup.RestClient,"call",fake):
        for v in ("http://"+bitrix_lookup.HOST+"/rest/1/TEST123456/", "https://evil.invalid/rest/1/TEST123456/",
                  "https://"+bitrix_lookup.HOST+"@evil.invalid/rest/1/TEST123456/",good+"?key=extra",good+"#hash",good+"\n"):
            assert post({"webhook":v}).status_code==422
        assert calls==[]
        assert post({},path=url+"/check").status_code==422
        with patch.dict(os.environ,{"OSK_BITRIX_LOOKUP_URL":fallback}):
            assert bitrix_lookup.webhook_url()==fallback
            assert cli.get(url,headers=owner,base_url=secure).json=={"configured":True}
            assert post({},path=url+"/check").status_code==200
        assert post({"webhook":good}).status_code==200
        target=bitrix_webhook_store.path()
        assert bitrix_lookup.webhook_url()==good and stat.S_IMODE(target.stat().st_mode)==0o600 and stat.S_IMODE(target.parent.stat().st_mode)==0o700
        assert cli.get(url,headers=owner,base_url=secure).json=={"configured":True}
        assert post({"webhook":bad}).status_code==422 and bitrix_lookup.webhook_url()==good
        assert post({"webhook":malformed}).status_code==422 and bitrix_lookup.webhook_url()==good
        with patch.object(bitrix_webhook_store.os,"replace",side_effect=OSError("synthetic replace fault")):
            assert post({"webhook":new}).status_code==422 and bitrix_lookup.webhook_url()==good
        assert not list(target.parent.glob(".setting-*"))
        with patch.dict(os.environ,{"OSK_BITRIX_LOOKUP_URL":fallback}):
            assert bitrix_lookup.webhook_url()==good
            assert post({"webhook":new}).status_code==200 and bitrix_lookup.webhook_url()==new
            assert post({},path=url+"/check").status_code==200
        # A corrupt/permissive managed setting never silently falls back.
        os.chmod(target,0o644)
        with patch.dict(os.environ,{"OSK_BITRIX_LOOKUP_URL":fallback}):
            assert not bitrix_webhook_admin.configured()
        os.chmod(target,0o600)
        assert bitrix_lookup.webhook_url()==new
    # Fresh process sees the managed credential, without printing its value.
    code="import bitrix_lookup,os;assert bitrix_lookup.webhook_url()==os.environ['FIXTURE_EXPECTED']"
    env={**os.environ,"FIXTURE_EXPECTED":new,"PYTHONDONTWRITEBYTECODE":"1"}
    assert subprocess.run([sys.executable,"-c",code],cwd=Path(__file__).resolve().parents[1],env=env,capture_output=True).returncode==0
    assert cli.get(url,headers=owner,base_url=secure).json=={"configured":True}
    for path in ("/data/.private-integrations/bitrix-lookup-webhook","/.private-integrations/bitrix-lookup-webhook","/admin/../data/.private-integrations/bitrix-lookup-webhook"):
        response=cli.get(path,headers=owner,base_url=secure)
        assert response.status_code in (403,404) and not any(c in response.get_data(as_text=True) for c in canaries)
    sql=database_dump.build_dump(crm_store.DB)
    try:dump=gzip.decompress(sql.read())
    finally:sql.close()
    assert not any(c.encode() in dump for c in canaries)
    # Verify both actual archive builders omit the private settings path and bytes.
    # This is the same unencrypted intermediate passed to GPG in portable_backup.build.
    out=Path(tmp)/"bundle.tar.gz";work=Path(tmp)/"work";work.mkdir()
    portable_backup._write_bundle(out,work,Path(__file__).resolve().parents[1],crm_store.DB,"admin")
    def archive_clean(fileobj):
        with tarfile.open(fileobj=fileobj,mode="r:gz") as archive:
            assert not any(".private-integrations" in n or n.endswith("bitrix-lookup-webhook") for n in archive.getnames())
            for member in archive.getmembers():
                if member.isfile():
                    with archive.extractfile(member) as f:
                        blob=f.read()
                        assert not any(c.encode() in blob for c in canaries),member.name
    with out.open("rb") as f:archive_clean(f)
    legacy=site_backup.build_backup(crm_store.DB,"admin",os.environ["APP_PASSWORD"],"portal.example.test")
    try:archive_clean(legacy)
    finally:legacy.close()
    assert not any(c in cli.get("/admin/",headers=owner,base_url=secure).get_data(as_text=True) for c in canaries)
    assert cli.get(url,headers=owner,base_url=secure).headers["Cache-Control"]=="private, no-store"
    print("PASS owner/delegated-admin/CSRF/HTTPS, strict host, password-only UI, read-only verified save, failed verification/replace preserves prior, permissions, fallback precedence/restart, no reveal/static/SQL/portable/site backups")
