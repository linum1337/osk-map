"""Bounded read-only Bitrix CRM lookup for an owner-only HQ request.

Route must verify the owner on the server and pass snapshots from its own SQL
records. It must not pass arbitrary browser-supplied records or webhook URLs.
Do not persist search results, send them to managers, or auto-link records.
"""
from collections import defaultdict
import json
import os
from pathlib import Path
import re
import stat
from time import monotonic
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request
from urllib.error import HTTPError, URLError

HOST = "optik-sk.bitrix24.ru"
TYPES = {"company": 4, "contact": 3, "lead": 1}
ID_TYPES = {v:k for k,v in TYPES.items()}
LABELS = {"company":"Компания","contact":"Контакт","lead":"Лид"}
FIELDS = {
    "company":["ID","TITLE","ASSIGNED_BY_ID","PHONE","EMAIL"],
    "contact":["ID","NAME","LAST_NAME","SECOND_NAME","ASSIGNED_BY_ID","COMPANY_ID","PHONE","EMAIL"],
    "lead":["ID","TITLE","COMPANY_TITLE","NAME","LAST_NAME","SECOND_NAME","ASSIGNED_BY_ID","COMPANY_ID","CONTACT_ID","PHONE","EMAIL"],
}
READ_METHODS = frozenset({"scope","crm.duplicate.findbycomm","crm.requisite.list","crm.company.list",
    "crm.contact.list","crm.lead.list","crm.contact.company.items.get","crm.company.contact.items.get","user.get"})
EXACT = {"crm_id","inn","phone","email"}
RANK = {"crm_id":0,"inn":1,"phone":2,"email":3,"index_phone":4,"index_email":4,
        "previous_id":5,"historical_inn":5,"historical_phone":5,"historical_email":5,"historical_contact_name":6,"name":6,"contact_name":6,"related":7}
LEGAL = re.compile(r"^(?:ооо|оао|зао|пао|ао|ип|нко|муп|фгуп|гуп)\s+|\s+(?:ооо|оао|зао|пао|ао|ип|нко|муп|фгуп|гуп)$",re.I)
EMAIL = re.compile(r"(?<![\w.+-])[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}",re.ASCII)
PHONE = re.compile(r"(?<![\d])(?:\+\d[\d ().-]{7,24}\d|\d[\d ().-]{7,22}\d)(?![\d])")
WARNING = ("Поиск только по доступным карточкам Битрикс24. Даже точное совпадение критерия "
           "не доказывает, что это та же компания. Нулевой результат не исключает скрытые или недоступные карточки.")

class LookupError(Exception):
    """Only public, sanitized error codes."""
    def __init__(self, code="api_error"):
        self.code=code
        super().__init__(code)

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

def validate_webhook(value):
    """Fixed HTTPS destination; never include the supplied value in errors."""
    if not isinstance(value,str) or len(value)>512 or value!=value.strip() or any(ord(c)<32 or ord(c)==127 for c in value):
        raise LookupError("credential_configuration")
    try:
        parsed=urlsplit(value)
        valid=(parsed.scheme=="https" and parsed.netloc==HOST and not parsed.query and not parsed.fragment
               and re.fullmatch(r"/rest/[1-9][0-9]*/[A-Za-z0-9_-]{8,128}/?",parsed.path))
    except (ValueError,TypeError):
        valid=False
    if not valid:
        raise LookupError("credential_configuration")
    return value.rstrip("/")+"/"

def webhook_url():
    """Managed owner configuration first; external fallback only if absent."""
    import bitrix_webhook_store
    try:managed=bitrix_webhook_store.read()
    except bitrix_webhook_store.StoreError:raise LookupError("credential_configuration") from None
    if managed is not None:
        return validate_webhook(managed)
    value=os.environ.get("OSK_BITRIX_LOOKUP_URL","")
    secret_path=os.environ.get("OSK_BITRIX_LOOKUP_FILE","")
    if secret_path:
        if value:
            raise LookupError("credential_configuration")
        try:
            p=Path(secret_path)
            if p.is_symlink() or not p.is_file() or stat.S_IMODE(p.stat().st_mode)&0o077:
                raise LookupError("credential_configuration")
            with p.open("r",encoding="utf-8") as f:value=f.read(4097).strip()
        except (OSError,UnicodeError):raise LookupError("credential_configuration") from None
    if not value:raise LookupError("credential_missing")
    return validate_webhook(value)

class RestClient:
    def __init__(self,candidate=None):
        self._base=webhook_url() if candidate is None else validate_webhook(candidate)
        self._op=build_opener(NoRedirect())
    def call(self,method,params,timeout):
        if method not in READ_METHODS:
            raise LookupError("forbidden_method")
        try:
            # TLS verified; redirects prohibited, no query-string secrets, no raw errors/logs.
            req=Request(self._base+method+".json",data=json.dumps(params,ensure_ascii=False).encode(),
                        headers={"Content-Type":"application/json","Accept":"application/json"},method="POST")
            with self._op.open(req,timeout=timeout) as f:
                data=f.read(2*1024*1024+1)
            if len(data)>2*1024*1024:
                raise LookupError("response_limit")
            out=json.loads(data)
        except HTTPError as exc:
            if exc.code in (401,403): raise LookupError("access_or_scope") from None
            if exc.code==429: raise LookupError("rate_limit") from None
            if exc.code==404: raise LookupError("method_or_access") from None
            raise LookupError("api_error") from None
        except (URLError,TimeoutError,OSError):
            raise LookupError("network_or_timeout") from None
        except (ValueError,TypeError):
            raise LookupError("invalid_response") from None
        if not isinstance(out,dict):
            raise LookupError("invalid_response")
        if "error" in out:
            code=str(out["error"]).casefold()
            if "scope" in code or "access" in code or "auth" in code or "credential" in code:
                raise LookupError("access_or_scope")
            if "limit" in code: raise LookupError("rate_limit")
            if "not_found" in code: raise LookupError("method_or_access")
            raise LookupError("api_error")
        if "result" not in out:
            raise LookupError("invalid_response")
        return out

def ident(x):
    return int(str(x)) if re.fullmatch(r"[1-9][0-9]{0,11}",str(x)) else 0

def safe_text(v,limit=240):
    return " ".join(str(v or "").split())[:limit] if isinstance(v,(str,int,float)) else ""

def normalized_name(v):
    s=re.sub(r"[^\w]+"," ",safe_text(v).casefold().replace("ё","е"),flags=re.U).strip()
    return LEGAL.sub("",s).strip()

def phone(v):
    s=safe_text(v)
    if not re.fullmatch(r"\+?[\d ().-]+",s): return ""
    n=re.sub(r"\D","",s)
    if len(n)==10 and not s.startswith("+"): n="7"+n
    if len(n)==11 and n[0]=="8": n="7"+n[1:]
    return n if 10<=len(n)<=15 else ""

def email(v):
    s=safe_text(v).casefold()
    return s if EMAIL.fullmatch(s) else ""

def inn(v):
    s=re.sub(r"\s","",safe_text(v))
    return s if re.fullmatch(r"\d{10}|\d{12}",s) else ""

def values(v):
    if isinstance(v,list):
        return [safe_text(x.get("VALUE",x.get("value"))) if isinstance(x,dict) else safe_text(x) for x in v[:20]]
    if isinstance(v,(str,int)):
        return [safe_text(v,1500)]
    return []

def native_ref(v):
    try:
        p=urlsplit(safe_text(v,400))
        if p.scheme!="https" or p.netloc!=HOST or p.query or p.fragment: return None
        m=re.fullmatch(r"/crm/(company|contact|lead)/details/([1-9][0-9]{0,11})/?",p.path)
        return (m.group(1),int(m.group(2))) if m else None
    except ValueError:
        return None

def extract(records):
    """Only explicitly named fields; ignore comments, notes, arbitrary blobs and local IDs."""
    names=set(); people=set(); phones=set(); emails=set(); inns=set(); prior=set()
    history_phones=set(); history_emails=set(); history_people=set(); history_inns=set()
    exact_ids=set()
    def capture(d,person=False,historical=False):
        if not isinstance(d,dict): return
        ps,es,ns=(history_phones,history_emails,history_people) if historical else (phones,emails,people)
        for key in ("phone","officePhone","generalPhone","phones","PHONE","Телефон","Телефоны","Телефон офиса","Телефоны компании","Телефоны контактов","Телефон основного контакта"):
            for v in values(d.get(key)):
                ps.update(p for p in (phone(m.group()) for m in PHONE.finditer(v)) if p)
        for key in ("email","emails","EMAIL","Почта","Электронная почта","E-mail компании","E-mail контактов","E-mail основного контакта"):
            for v in values(d.get(key)):
                es.update(m.group().casefold() for m in EMAIL.finditer(v))
        for key in ("inn","INN","RQ_INN","ИНН"):
            if not historical and inn(d.get(key)): inns.add(inn(d[key]))
        if person:
            name=safe_text(d.get("name") or d.get("fullName") or d.get("contactName") or d.get("ФИО") or d.get("Контактное лицо"))
            if name: ns.add(name)
        for key in ("contactName","contactPerson","primaryContact","Основной контакт","Контактное лицо","ФИО"):
            if safe_text(d.get(key)): ns.add(safe_text(d[key]))
    for rec in records:
        if not isinstance(rec,dict): continue
        capture(rec)
        for key in ("name","brandName","companyName","Название","Компания"):
            if safe_text(rec.get(key)): names.add(safe_text(rec[key]))
        # A standalone explicit Bitrix link is evidence of an intended CRM ID, not local officeId.
        ref=native_ref(rec.get("bitrixUrl") or rec.get("crmUrl") or rec.get("bitrixLink"))
        if not ref and rec.get("fromBitrix") is True:ref=native_ref(rec.get("source"))
        if ref: exact_ids.add(ref)
        # Imported contact fields remain historical criteria, even when their values match live CRM.
        raw=rec.get("bitrixData")
        capture(raw,historical=True)
        if isinstance(raw,dict):
            for k in ("ИНН","RQ_INN","INN"):
                if inn(raw.get(k)):history_inns.add(inn(raw[k]))
        for contact in (rec.get("contacts") or [])[:20] if isinstance(rec.get("contacts"),list) else []:
            capture(contact,True)
        for m in (rec.get("crmMatches") or [])[:20] if isinstance(rec.get("crmMatches"),list) else []:
            if not isinstance(m,dict): continue
            # Only native, typed CRM links can supply historical contact criteria.
            # Do not infer identity or person/number pairs from combined report fields.
            ref=native_ref(m.get("url"))
            if ref:
                prior.add(ref);capture(m,historical=True)
                for report in m.get("contactReports",[])[:5] if isinstance(m.get("contactReports"),list) else []:
                    if isinstance(report,dict):capture(report.get("fields"),historical=True)
    return dict(names=sorted(names),people=sorted(people),phones=sorted(phones),emails=sorted(emails),
                inns=sorted(inns),prior=sorted(prior),exact_ids=sorted(exact_ids),
                history_phones=sorted(history_phones-phones),history_emails=sorted(history_emails-emails),
                history_people=sorted(history_people-people),history_inns=sorted(history_inns-inns))

def name_variants(name):
    original=safe_text(name)
    cleaned=normalized_name(original)
    if len(cleaned)<3 or not re.search(r"[a-zа-яё]",cleaned,re.I): return []
    # Exact original then stripped legal name. No arbitrary single-token broad search.
    return [original,cleaned]

class Search:
    def __init__(self,client,seconds=15,max_calls=80):
        self.client=client
        self.end=monotonic()+max(0,min(seconds,20))
        self.max_calls=min(max(0,max_calls),100)
        self.calls=0
        self.issues=set()
        self.methods=defaultdict(lambda:{"attempts":0,"successes":0})
        self.recs={}
        self.evidence=defaultdict(set)
        self.ids=defaultdict(set)
    def issue(self, code, method=""):
        self.issues.add((code,method))
    def call(self,m,p):
        if m not in READ_METHODS: raise AssertionError("not read-only")
        if self.calls>=self.max_calls or monotonic()>=self.end:
            self.issue("search_limit",m);return None
        self.calls+=1
        self.methods[m]["attempts"]+=1
        try:
            out=self.client.call(m,p,timeout=max(.1,min(3,self.end-monotonic())))
            if not isinstance(out,dict) or "result" not in out:
                raise LookupError("invalid_response")
        except LookupError as exc:
            self.issue(exc.code,m);return None
        except Exception:
            self.issue("api_error",m);return None
        self.methods[m]["successes"]+=1
        return out
    def list(self,m,p,cap=50):
        out=self.call(m,{**p,"start":0})
        if out is None: return []
        r=out["result"]
        if not isinstance(r,list) or any(not isinstance(x,dict) for x in r):
            self.issue("invalid_response",m);return []
        if out.get("next") is not None or len(r)>cap or len(r)>=50:
            self.issue("result_limit",m)
        return r[:cap]
    def add(self,kind,id_,code,source):
        if kind not in TYPES or not ident(id_): return
        key=(kind,ident(id_)); self.evidence[key].add((code,source))
        self.ids[kind].add(key[1])
    def accept(self,kind,row,code,source):
        id_=ident(row.get("ID"))
        if not id_:
            self.issue("invalid_response","crm."+kind+".list");return
        self.add(kind,id_,code,source)
        self.recs[kind,id_]=row
    def fetch_pending(self):
        for kind in TYPES:
            wanted=sorted(x for x in self.ids[kind] if (kind,x) not in self.recs)
            if len(wanted)>40: self.issue("result_limit","crm."+kind+".list")
            for off in range(0,min(len(wanted),40),20):
                group=wanted[off:off+20]
                rows=self.list("crm."+kind+".list",{"filter":{"@ID":group},"select":FIELDS[kind]},cap=40)
                seen=set()
                for r in rows:
                    i=ident(r.get("ID"))
                    if i in group:
                        self.recs[kind,i]=r; seen.add(i)
                if set(group)-seen: self.issue("hidden_or_unavailable","crm."+kind+".list")
    def duplicate(self,kind,comm,value,historical=False):
        variants=([value,"+"+value,"8"+value[1:]] if comm=="PHONE" and value.startswith("7") and len(value)==11 else
                  [value,"+"+value] if comm=="PHONE" else [value])
        out=self.call("crm.duplicate.findbycomm",{"entity_type":kind.upper(),"type":comm,"values":variants})
        if out is None: return
        result=out["result"]
        if result==[]: return
        if not isinstance(result,dict):
            self.issue("invalid_response","crm.duplicate.findbycomm");return
        found=result.get(kind.upper(),[])
        if not isinstance(found,list):
            self.issue("invalid_response","crm.duplicate.findbycomm");return
        if len(found)>=20: self.issue("duplicate_limit","crm.duplicate.findbycomm")
        for i in found[:20]:
            if ident(i): self.add(kind,i,("historical_" if historical else "index_")+comm.casefold(),value)
    def search_names(self,names,people,historical=False):
        for n in names:
            variants=name_variants(n)
            if not variants: self.issue("name_too_short");continue
            for kind,fields in (("company",("TITLE",)),("lead",("TITLE","COMPANY_TITLE"))):
                for f in fields:
                    for idx,v in enumerate(variants):
                        # First exact query; then substring of stripped legal form.
                        operation="=" if idx==0 else "%"
                        rs=self.list("crm."+kind+".list",{"filter":{operation+f:v},"select":FIELDS[kind]},cap=20)
                        for row in rs:
                            actual=normalized_name(row.get(f))
                            target=normalized_name(v)
                            if target and actual and (actual==target or (operation=="%" and target in actual)):
                                self.accept(kind,row,"name",n)
                            else:
                                # Hidden/filter-discarded fields must never introduce unrelated results.
                                self.issue("filter_not_verified","crm."+kind+".list")
        for n in people:
            parts=normalized_name(n).split()
            if len(parts)<2 or any(len(x)<2 for x in parts[:2]): continue
            for first,last in ((parts[1],parts[0]),(parts[0],parts[1])):
                rs=self.list("crm.contact.list",{"filter":{"=NAME":first,"=LAST_NAME":last},"select":FIELDS["contact"]},cap=20)
                for r in rs:
                    if normalized_name(r.get("NAME"))==first and normalized_name(r.get("LAST_NAME"))==last:
                        self.accept("contact",r,"historical_contact_name" if historical else "contact_name",n)
                    else: self.issue("filter_not_verified","crm.contact.list")
    def verify_comms(self):
        for key,row in self.recs.items():
            prior=list(self.evidence[key])
            for code,v in prior:
                if code not in ("index_phone","index_email","historical_phone","historical_email"): continue
                comm=code.split("_",1)[1]
                field=comm.upper()
                normal=phone if comm=="phone" else email
                actual={normal(x) for x in values(row.get(field))}
                if v in actual:
                    if code.startswith("index_"):
                        self.evidence[key].discard((code,v))
                        self.evidence[key].add((comm,v))
                else: self.issue("duplicate_field_not_verified","crm."+key[0]+".list")
    def relations(self):
        # Only one hop from directly discovered records. Do not enumerate a company network.
        roots=sorted(self.recs,key=lambda key:min(RANK.get(c,9) for c,_ in self.evidence[key]))
        if len(roots)>10:self.issue("relation_limit")
        for kind,id_ in roots[:10]:
            r=self.recs[kind,id_]
            source=f"{LABELS[kind]} №{id_}"
            if kind=="lead":
                for k,field in (("company","COMPANY_ID"),("contact","CONTACT_ID")):
                    if ident(r.get(field)): self.add(k,r[field],"related",source)
            elif kind in ("contact","company"):
                other="company" if kind=="contact" else "contact"
                field=other.upper()+"_ID"
                if kind=="contact" and ident(r.get("COMPANY_ID")):
                    self.add(other,r["COMPANY_ID"],"related",source)
                m="crm."+kind+"."+other+".items.get"
                out=self.call(m,{"id":id_})
                if out is None: continue
                rows=out["result"]
                if not isinstance(rows,list) or any(not isinstance(a,dict) for a in rows):
                    self.issue("invalid_response",m);continue
                if len(rows)>8:self.issue("relation_limit",m)
                for row in rows[:8]:
                    if ident(row.get(field)): self.add(other,row[field],"related",source)
                    else:self.issue("invalid_response",m)
        self.fetch_pending()
    def results(self,user_scope):
        ids={ident(x.get("ASSIGNED_BY_ID")) for x in self.recs.values()}-{0}
        owners={}
        if user_scope and ids:
            for uid in sorted(ids)[:12]:
                o=self.call("user.get",{"ID":uid})
                if o is None:continue
                if isinstance(o["result"],list):
                    for row in o["result"]:
                        if isinstance(row,dict) and ident(row.get("ID"))==uid:
                            owners[uid]=" ".join(safe_text(row.get(f),60) for f in ("LAST_NAME","NAME","SECOND_NAME")).strip()
            if len(ids)>12:self.issue("owner_limit","user.get")
        out=[]
        for (kind,i),evidence in self.evidence.items():
            row=self.recs.get((kind,i))
            if row is None:continue # hidden data: don't expose IDs or links to inaccessible cards
            name=safe_text(row.get("TITLE") or row.get("COMPANY_TITLE"))
            if not name:name=" ".join(safe_text(row.get(f),80) for f in ("LAST_NAME","NAME","SECOND_NAME")).strip()
            if not name:
                self.issue("hidden_or_unavailable","crm."+kind+".list")
                name=f"{LABELS[kind]} №{i}"
            oid=ident(row.get("ASSIGNED_BY_ID"))
            ev=[{"kind":code} for code in sorted({c for c,_ in evidence},key=lambda c:(RANK.get(c,9),c))]
            out.append(dict(type=kind,typeLabel=LABELS[kind],id=i,name=name,
                 url=f"https://{HOST}/crm/{kind}/details/{i}/",
                 owner=owners.get(oid,""),ownerId=None if owners.get(oid) else oid or None,
                 match="exact" if any(x["kind"] in EXACT for x in ev) else "candidate",
                 evidence=ev))
        out.sort(key=lambda r:(min(RANK.get(x["kind"],9) for x in r["evidence"]),r["type"],r["id"]))
        if len(out)>40:self.issue("result_limit")
        return out[:40]

def lookup(snapshot=None,current=None,*,owner_authorized=False,client=None,seconds=15,max_calls=80):
    """Return display-safe dict; caller must use an authenticated owner-only POST endpoint.

    snapshot/current must be trusted server-side records; no mutation or persistence.
    client injection is for tests only. Browser never controls method, dates, path, host or token.
    """
    if owner_authorized is not True:
        raise PermissionError("Поиск доступен только владельцу")
    extracted=extract([snapshot,current])
    try:
        c=client if client is not None else RestClient()
    except LookupError as exc:
        return dict(status="unavailable",partial=True,matches=[],unavailable=[],issues=[{"code":exc.code,"method":""}],
                    coverage={},criteriaCounts={k:len(v) for k,v in extracted.items()},message=WARNING)
    s=Search(c,seconds,max_calls)
    scope=s.call("scope",{})
    scopes=scope.get("result") if scope else []
    if not isinstance(scopes,list):scopes=[]
    if "crm" not in scopes:
        s.issue("crm_scope_missing","scope")
    else:
        def limited(key, cap):
            v=extracted[key]
            if len(v)>cap:s.issue("criteria_limit",key)
            return v[:cap]
        for kind,i in limited("exact_ids",8):s.add(kind,i,"crm_id","Ссылка из карточки")
        for kind,i in limited("prior",8):s.add(kind,i,"previous_id","Совпадение из предыдущего отчёта")
        for v,code in [(v,"inn") for v in limited("inns",3)]+[(v,"historical_inn") for v in limited("history_inns",3)]:
            rs=s.list("crm.requisite.list",{"filter":{"=RQ_INN":v},
                        "select":["ID","ENTITY_TYPE_ID","ENTITY_ID","RQ_INN"]},cap=30)
            for x in rs:
                kind=ID_TYPES.get(ident(x.get("ENTITY_TYPE_ID")))
                if kind in ("company","contact") and inn(x.get("RQ_INN"))==v:
                    s.add(kind,x.get("ENTITY_ID"),code,v)
                else:s.issue("filter_not_verified","crm.requisite.list")
        for key,comm,cap in (("phones","PHONE",4),("emails","EMAIL",4)):
            for v in limited(key,cap):
                for kind in TYPES:s.duplicate(kind,comm,v)
        s.fetch_pending()
        s.verify_comms()
        s.search_names(limited("names",3),limited("people",2))
        for key,comm in (("history_phones","PHONE"),("history_emails","EMAIL")):
            for v in limited(key,3):
                for kind in TYPES:s.duplicate(kind,comm,v,historical=True)
        s.search_names([],limited("history_people",2),historical=True)
        s.fetch_pending()
        s.verify_comms()
        s.relations()
        matches=s.results("user" in scopes)
    if "crm" not in scopes:matches=[]
    if not any(extracted.values()):s.issue("no_criteria")
    unavailable=[]
    for kind in TYPES:
        count=sum((kind,i) not in s.recs for i in s.ids[kind])
        if count:
            unavailable.append({"type":kind,"typeLabel":LABELS[kind],"count":count,
                "reason":"Карточки не возвращены API; отсутствуют права, карточка скрыта или не найдена, либо исчерпан лимит поиска.",
                "url":None})
    issues=[{"code":code,"method":method} for code,method in sorted(s.issues)]
    return dict(status="matches" if matches else ("unavailable" if "crm" not in scopes else "none_visible"),partial=bool(issues),matches=matches,unavailable=unavailable,
                issues=issues,coverage=dict(s.methods),criteriaCounts={k:len(v) for k,v in extracted.items()},
                calls=s.calls,message=WARNING)
