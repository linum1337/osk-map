"""Synthetic test; no credentials, no network, no production data."""
import os
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import bitrix_lookup as b

class Fake:
    def __init__(self):self.calls=[]
    def call(self,m,p,timeout):
        self.calls.append((m,p))
        assert m in b.READ_METHODS and 0<timeout<=3
        if m=="scope":return {"result":["crm","user"]}
        if m=="crm.duplicate.findbycomm":
            kind=p["entity_type"]
            if p["type"]=="PHONE":
                return {"result":{"CONTACT":[20,22]} if kind=="CONTACT" else {}}
            return {"result":{"LEAD":[30]} if kind=="LEAD" else {}}
        if m=="crm.requisite.list":
            return {"result":[{"ENTITY_ID":10,"ENTITY_TYPE_ID":4,"RQ_INN":"1234567890"},{"ENTITY_ID":99,"ENTITY_TYPE_ID":4,"RQ_INN":"0000000000"}]}
        if m=="crm.contact.company.items.get":return {"result":[{"COMPANY_ID":11}]}
        if m=="crm.company.contact.items.get":return {"result":[]}
        if m=="user.get":return {"result":[{"ID":p["ID"],"NAME":"Test","LAST_NAME":"Owner","EMAIL":"private@example.test"}]}
        if m.endswith(".list"):
            kind=m.split(".")[1]
            rows={
              "company":[{"ID":10,"TITLE":"ООО Альфа","ASSIGNED_BY_ID":1},{"ID":11,"TITLE":"Beta","ASSIGNED_BY_ID":1},{"ID":12,"TITLE":"Альфа филиал","ASSIGNED_BY_ID":2}],
              "contact":[{"ID":20,"NAME":"Иван","LAST_NAME":"Тестов","PHONE":[{"VALUE":"+7 (999) 100-20-30"}],"COMPANY_ID":11,"ASSIGNED_BY_ID":1}],
              "lead":[{"ID":30,"TITLE":"Lead","EMAIL":[{"VALUE":"test@example.test"}],"COMPANY_ID":11,"CONTACT_ID":20,"ASSIGNED_BY_ID":2}],
            }[kind]
            if "@ID" in p["filter"]:rows=[r for r in rows if r["ID"] in p["filter"]["@ID"]]
            else:
                for f,v in p["filter"].items():
                    if f.startswith("="):rows=[r for r in rows if str(r.get(f[1:],"")).casefold()==str(v).casefold()]
                    elif f.startswith("%"):rows=[r for r in rows if str(v).casefold() in str(r.get(f[1:],"")).casefold()]
            return {"result":rows}
        raise AssertionError(m)

class Cases(unittest.TestCase):
    def record(self):return {"name":"ООО Альфа","officePhone":"8 (999) 100-20-30","email":"TEST@EXAMPLE.TEST",
            "inn":"1234567890","contactName":"Тестов Иван","officeId":"999","notes":"fake@private.test +79990000000",
            "crmMatches":[{"url":"https://evil.example/crm/company/details/55/","phone":"+79991112233"}]}
    def test_owner_gate(self):
        f=Fake()
        with self.assertRaises(PermissionError):b.lookup(self.record(),client=f)
        self.assertEqual(f.calls,[])
    def test_exact_candidates_links_hidden(self):
        f=Fake();r=b.lookup(self.record(),owner_authorized=True,client=f)
        m={(x["type"],x["id"]):x for x in r["matches"]}
        self.assertEqual(m["company",10]["match"],"exact")
        self.assertEqual(m["contact",20]["match"],"exact")
        self.assertEqual(m["lead",30]["match"],"exact")
        self.assertEqual(m["company",11]["match"],"candidate")
        self.assertEqual(m["company",12]["match"],"candidate")
        self.assertNotIn(("contact",22),m)
        self.assertEqual(r["unavailable"][0]["type"],"contact")
        self.assertEqual(r["unavailable"][0]["count"],1)
        self.assertIsNone(r["unavailable"][0]["url"])
        self.assertEqual(m["contact",20]["url"],"https://"+b.HOST+"/crm/contact/details/20/")
        self.assertEqual(m["lead",30]["url"],"https://"+b.HOST+"/crm/lead/details/30/")
        self.assertEqual(m["company",11]["url"],"https://"+b.HOST+"/crm/company/details/11/")
        self.assertNotIn(("company",99),m)
        self.assertNotIn(("company",55),m)
        self.assertEqual(m["company",10]["owner"],"Owner Test")
        self.assertIsNone(m["company",10]["ownerId"])
        self.assertTrue(r["partial"]);self.assertIn("hidden_or_unavailable",{x["code"] for x in r["issues"]})
        self.assertNotIn("private@example.test",str(r))
        self.assertNotIn("79991002030",str(r))
        self.assertNotIn("test@example.test",str(r).casefold())
        self.assertNotIn("1234567890",str(r))
        self.assertTrue(all(set(e)=={"kind"} for m in r["matches"] for e in m["evidence"]))
        self.assertNotIn("fake@private.test",str(f.calls))
        self.assertNotIn("79991112233",str(f.calls))
        self.assertTrue(all(x["url"].startswith("https://"+b.HOST+"/crm/") for x in r["matches"]))
    def test_historical_evidence_not_exact(self):
        r={"crmMatches":[{"url":"https://"+b.HOST+"/crm/company/details/11/","phone":"8 (999) 100-20-30",
            "email":"test@example.test","primaryContact":"Тестов Иван"}]}
        f=Fake();out=b.lookup(r,owner_authorized=True,client=f)
        m={(x["type"],x["id"]):x for x in out["matches"]}
        self.assertEqual(m["contact",20]["match"],"candidate")
        self.assertEqual(m["lead",30]["match"],"candidate")
        self.assertTrue(any(x["kind"]=="historical_phone" for x in m["contact",20]["evidence"]))
        self.assertEqual(m["company",11]["match"],"candidate")
    def test_input_scope_and_timeout(self):
        class Denied(Fake):
            def call(self,m,p,timeout):return {"result":["im"]}
        r=b.lookup(self.record(),owner_authorized=True,client=Denied())
        self.assertTrue(r["partial"]); self.assertFalse(r["matches"])
        r=b.lookup(self.record(),owner_authorized=True,client=Fake(),max_calls=0)
        self.assertTrue(r["partial"]); self.assertFalse(r["matches"])
    def test_normalization_and_missing_credentials(self):
        self.assertEqual(b.phone("8 (999) 100-20-30"),"79991002030")
        self.assertEqual(b.email("HELLO@EXAMPLE.TEST"),"hello@example.test")
        self.assertEqual(b.inn("1234567890"),"1234567890")
        # No network or secret reads. Missing or malformed server credentials fail safely.
        from unittest.mock import patch
        with patch.dict(os.environ,{},clear=True):
            r=b.lookup(self.record(),owner_authorized=True)
            self.assertEqual(r["status"],"unavailable")
        with patch.dict(os.environ,{"OSK_BITRIX_LOOKUP_URL":"https://evil.example/rest/1/notarealsecret/"},clear=True):
            r=b.lookup(self.record(),owner_authorized=True)
            self.assertEqual(r["status"],"unavailable")
            self.assertNotIn("notarealsecret",str(r))
if __name__=="__main__":unittest.main()
