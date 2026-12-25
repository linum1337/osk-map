"""Owner-only, exact-ID, version-guarded mass status update for the OSK portal.

Never request contact data, infer a CRM match, import a new company, or change
CRM. The browser only receives aggregate counts and an opaque short-lived token.
All company/history/audit/rollback snapshot writes commit in one transaction.
"""
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import hmac
import json
import re
import secrets
import time

from flask import current_app, g, jsonify, request, send_from_directory, Response
import admin_store
import bitrix_lookup
import bitrix_lookup_routes
import crm_store
import section_access

PREFIX = "/api/admin/bitrix-status"
TTL = 10 * 60
BATCH = 40
MAX_IDS = 20000
DESIRED = "В работе"
HQ = crm_store.HEAD_OFFICE_STATUS
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
RUN = re.compile(r"[A-Za-z0-9_-]{32}")
OFFICE_ID = re.compile(r"office-[0-9]+")
STATIC = Path(__file__).resolve().parent / "app/admin"
OWNER_CARD = """
<article class="info bitrix-setup bitrix-status-card" id="bitrix-status-card">
 <div class="bitrix-setup-head"><div><h2>Статусы компаний</h2>
 <p>Поставить «В работе» компаниям из действующего списка портала, чьи ID доступны в Битрикс24.</p></div></div>
 <p class="hint">Ответственные, контакты, заметки, головной офис, корзина и скрытые компании не изменяются. В самом Битриксе ничего не меняется.</p>
 <div class="bitrix-setup-actions"><button type="button" class="primary" id="bitrix-status-preview">Проверить компании</button></div>
 <p id="bitrix-status-progress" role="status" aria-live="polite"></p>
 <div id="bitrix-status-review" hidden>
  <dl id="bitrix-status-counts" class="bitrix-status-counts"></dl>
  <div id="bitrix-status-breakdown" hidden><h3>Какие статусы изменятся</h3><ul id="bitrix-status-old"></ul></div>
  <label class="bitrix-status-confirm"><input id="bitrix-status-confirm" type="checkbox"> Подтверждаю замену перечисленных статусов на «В работе»</label>
  <button id="bitrix-status-apply" class="primary" type="button" disabled>Обновить статусы</button>
 </div>
 <p id="bitrix-status-message" role="status" aria-live="polite"></p>
 <a id="bitrix-status-snapshot" class="button" hidden>Скачать копию прежних статусов</a>
</article>
"""
OWNER_SCRIPT = '<script defer src="/admin/bitrix-status.js"></script>'


class Problem(Exception):
    def __init__(self, status, message):
        self.status = status
        self.message = message
        super().__init__(message)


def init():
    with crm_store.connect() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS bitrix_status_previews(
            token_hash TEXT PRIMARY KEY, actor TEXT NOT NULL,
            created_at INTEGER NOT NULL, state TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS bitrix_status_runs(
            run_id TEXT PRIMARY KEY, token_hash TEXT NOT NULL UNIQUE,
            actor TEXT NOT NULL, created_at INTEGER NOT NULL,
            snapshot TEXT NOT NULL, summary TEXT NOT NULL
        );
        """)


def stamp(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(",", ":")).encode("utf-8")).hexdigest()


def credential_stamp(value):
    # Opaque fingerprint prevents using a preview after the owner changes the
    # configured connection. It is never returned, logged, or derived in JS.
    key = current_app.secret_key
    if isinstance(key, str):
        key = key.encode()
    return hmac.new(key, b"bitrix-status-v1\0" + value.encode(), hashlib.sha256).hexdigest()


def work_area(r, visible_ids, centres):
    """Server equivalent of workspace_store.SCOPE_SCRIPT; do not unhide records."""
    oid = r["officeId"]
    if r.get("hiddenReason") or (visible_ids is not None and oid not in visible_ids):
        return False

    def matches(pattern, value):
        return re.search(pattern, str(value or ""), re.I) is not None

    point = centres.get(oid, {}) or {}
    region = " ".join(str(x) for x in (r.get("region"), point.get("region")) if x)
    if matches(r"дагестан|кабардино[\s-]*балкар|чеч|ростов|ингуш", region):
        return False
    if matches(r"санкт[\s-]*петербург|спб", r.get("city")):
        return False
    name = r.get("name") or ""
    if matches(r"убрать|не\s*работа|не\s*действ|не\s*существ|закрыт|ликвидир", name):
        return False
    if matches(r"ростелеком|мегафон|билайн|транстелеком|нетбайнет|вайфаер|wifire|простор\s*телеком", name) or matches(
            r"(^|[^а-яa-z0-9])(мтс|ттк|мгтс|t2|tele2)(?=$|[^а-яa-z0-9])", name):
        return False
    if matches(r"дом[.\s]?ру", name) and not matches(r"ринет", name):
        return False
    if matches("ДАГЕСТАНСКАЯ ЭНЕРГЕТИЧЕСКАЯ КОМПАНИЯ", name) and r.get("region") == "Требует уточнения":
        return False
    lon = r.get("lon")
    if lon is None:
        lon = point.get("lon")
    return r.get("city") == "Екатеринбург" or lon is None or float(lon) <= 60.6


def exact_company_ids(r):
    """Only existing structured CRM IDs or explicit canonical company links."""
    ids = set()
    invalid = False
    matches = r.get("crmMatches") or []
    if not isinstance(matches, list):
        return set(), True
    for m in matches:
        if not isinstance(m, dict):
            invalid = True
            continue
        i = bitrix_lookup.ident(m.get("id"))
        if i:
            ids.add(i)
        else:
            invalid = True
        if m.get("url"):
            ref = bitrix_lookup.native_ref(m["url"])
            if ref != ("company", i):
                invalid = True
    for field in ("bitrixUrl", "crmUrl", "bitrixLink", "source"):
        if field == "source" and r.get("fromBitrix") is not True:
            continue
        if r.get(field):
            ref = bitrix_lookup.native_ref(r[field])
            # An unrelated source document is not a CRM link.
            if ref and ref[0] == "company":
                ids.add(ref[1])
            elif field != "source":
                invalid = True
    return ids, invalid


def scan(c):
    settings = {k: json.loads(v) for k, v in c.execute(
        "SELECT key,value FROM workspace_settings WHERE key IN ('visibleIds','cityCentres')")}
    visible = settings.get("visibleIds")
    centres = settings.get("cityCentres")
    if (visible is not None and (not isinstance(visible, list) or not all(isinstance(x, str) for x in visible))) or not isinstance(centres, dict):
        raise Problem(409, "Не подтверждены границы рабочей базы. Обновление не выполнено.")
    visible = set(visible) if visible is not None else None
    hq = crm_store.hq_transmissions(c)
    trash = {r[0] for r in c.execute("SELECT record_id FROM client_trash WHERE restored_at IS NULL")}
    counts = Counter({k: 0 for k in ("portalRows","linkedRows","unlinkedRows","protectedRows",
                                     "hiddenRows","ambiguousRows","eligibleRows")})
    counts["trashRows"] = len(trash)
    candidates = []
    for rid, raw, version in c.execute("SELECT id,data,version FROM records ORDER BY id"):
        r = json.loads(raw)
        if not isinstance(r, dict) or r.get("officeId") != rid or not OFFICE_ID.fullmatch(rid):
            raise Problem(409, "Найдена некорректная карточка. Обновление не выполнено.")
        counts["portalRows"] += 1
        ids, invalid = exact_company_ids(r)
        if not ids and not invalid:
            counts["unlinkedRows"] += 1
            continue
        counts["linkedRows"] += 1
        view = crm_store.company_view(r, rid, hq)
        if (rid in trash or view.get("headOfficeTransmitted") or view.get("headOfficeOpenRequests")
                or r.get("status") in (HQ, "Работает другой филиал")
                or r.get("deletedAt") or r.get("trashed")):
            counts["protectedRows"] += 1
            continue
        if not work_area(r, visible, centres):
            counts["hiddenRows"] += 1
            continue
        status = r.get("status") or "Не обработан"
        if invalid or len(ids) != 1 or status not in crm_store.STATUSES or type(version) is not int or version < 1:
            counts["ambiguousRows"] += 1
            continue
        counts["eligibleRows"] += 1
        candidates.append({"recordId": rid, "crmId": next(iter(ids)), "version": version,
            "status": status, "oldStatus": r.get("status"), "hadStatus": "status" in r,
            "rawHash": hashlib.sha256(raw.encode("utf-8")).hexdigest()})
    ids = sorted({x["crmId"] for x in candidates})
    if len(ids) > MAX_IDS:
        raise Problem(413, "Список слишком велик для одной проверки. Изменения не внесены.")
    # Scanning all candidates protects a newly linked, hidden or transferred
    # record, and also catches a concurrent change without a version bump.
    fingerprint = stamp([candidates, dict(counts)])
    return candidates, ids, dict(counts), fingerprint


def summary(state):
    verified = set(state["verified"])
    matched = [x for x in state["candidates"] if x["crmId"] in verified]
    changes = [x for x in matched if x["status"] != DESIRED]
    return {**state["counts"], "totalIds": len(state["ids"]), "checkedIds": state["offset"],
            "verifiedIds": len(verified), "confirmedRows": len(matched),
            "unconfirmedRows": len(state["candidates"]) - len(matched),
            "alreadyRows": len(matched) - len(changes), "changeRows": len(changes),
            "changeByStatus": dict(Counter(x["status"] for x in changes)),
            "expiresAt": state["createdAt"] + TTL}


def current_state(c, th, actor):
    row = c.execute("SELECT created_at,state FROM bitrix_status_previews WHERE token_hash=? AND actor=?",(th,actor)).fetchone()
    if not row or int(time.time()) - row[0] >= TTL:
        raise Problem(409, "Срок проверки истёк. Нажмите «Проверить компании» заново.")
    return json.loads(row[1])


def token_hash(token):
    if not isinstance(token, str) or not TOKEN.fullmatch(token):
        raise Problem(400, "Некорректный запрос.")
    return hashlib.sha256(token.encode()).hexdigest()


def recheck(c, state):
    candidates, ids, counts, fingerprint = scan(c)
    if fingerprint != state["fingerprint"] or ids != state["ids"]:
        raise Problem(409, "Список или данные компаний изменились. Повторите проверку, ничего не обновлено.")
    return candidates


def verify_ids(client, group):
    # A strict exact filter; accept only the requested IDs from a complete result.
    # No names, contacts, users, notes, or external field mutations.
    reply = client.call("crm.company.list", {"filter":{"@ID":group}, "select":["ID"],
                        "order":{"ID":"ASC"}, "start":0}, timeout=6)
    rows = reply.get("result")
    if not isinstance(rows, list) or reply.get("next") is not None:
        raise bitrix_lookup.LookupError("invalid_response")
    ids = [bitrix_lookup.ident(x.get("ID")) if isinstance(x,dict) else 0 for x in rows]
    if len(set(ids)) != len(ids) or not set(ids) <= set(group):
        raise bitrix_lookup.LookupError("invalid_response")
    total = reply.get("total")
    if total is not None and (type(total) is not int or total != len(ids)):
        raise bitrix_lookup.LookupError("invalid_response")
    return sorted(ids)


def start(actor):
    # The same cross-process lock as the configured lookup connection.
    with bitrix_lookup_routes.lock():
        base = bitrix_lookup.webhook_url()
        revision = credential_stamp(base)
        client = bitrix_lookup.RestClient(base)
        scope = client.call("scope", {}, timeout=5).get("result")
        if not isinstance(scope,list) or "crm" not in scope:
            raise bitrix_lookup.LookupError("crm_scope_missing")
        token = secrets.token_urlsafe(32)
        th = token_hash(token)
        now = int(time.time())
        with crm_store.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            candidates, ids, counts, fingerprint = scan(c)
            state = {"createdAt":now, "credentialRevision":revision, "fingerprint":fingerprint,
                     "candidates":candidates, "counts":counts, "ids":ids, "offset":0, "verified":[]}
            # One current preview per owner. Expired and superseded tokens do
            # not linger, and a committed run has a separate durable snapshot.
            c.execute("DELETE FROM bitrix_status_previews WHERE created_at<=? OR actor=?", (now-TTL,actor))
            c.execute("INSERT INTO bitrix_status_previews VALUES(?,?,?,?)",(th,actor,now,json.dumps(state,ensure_ascii=False)))
        return progress(state, token)


def progress(state, token=None):
    ready = state["offset"] == len(state["ids"])
    view = {"ready":ready, "checkedIds":state["offset"], "totalIds":len(state["ids"])}
    if token is not None:
        view["token"] = token
    if ready:
        view["summary"] = summary(state)
    return view


def step(actor, token):
    th = token_hash(token)
    with bitrix_lookup_routes.lock():
        with crm_store.connect() as c:
            state = current_state(c, th, actor)
        base = bitrix_lookup.webhook_url()
        if not hmac.compare_digest(state["credentialRevision"], credential_stamp(base)):
            raise Problem(409, "Подключение Битрикс24 изменилось. Повторите проверку.")
        group = state["ids"][state["offset"]:state["offset"]+BATCH]
        if not group:
            with crm_store.connect() as c:
                c.execute("BEGIN")
                recheck(c,state)
            return progress(state)
        verified = verify_ids(bitrix_lookup.RestClient(base), group)
        with crm_store.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            active = current_state(c,th,actor)
            if active["offset"] != state["offset"] or active["fingerprint"] != state["fingerprint"]:
                raise Problem(409, "Проверка изменена. Повторите её.")
            state["offset"] += len(group)
            state["verified"] = sorted(set(state["verified"]) | set(verified))
            if state["offset"] == len(state["ids"]):
                # Before displaying the final preview, reject all concurrent
                # changes to candidates and protected/visible scope decisions.
                recheck(c,state)
            c.execute("UPDATE bitrix_status_previews SET state=? WHERE token_hash=?",
                      (json.dumps(state,ensure_ascii=False),th))
        return progress(state)


def prior_result(c, th, actor):
    row=c.execute("SELECT summary FROM bitrix_status_runs WHERE token_hash=? AND actor=?", (th,actor)).fetchone()
    return json.loads(row[0]) if row else None


def apply(actor, token):
    th = token_hash(token)
    with bitrix_lookup_routes.lock():
        # A retry returns the committed result, even if the previous response
        # was lost. Never repeat the writes.
        with crm_store.connect() as c:
            prior = prior_result(c,th,actor)
            if prior is not None:
                return dict(prior, alreadyApplied=True)
        base = bitrix_lookup.webhook_url()
        revision = credential_stamp(base)
        with crm_store.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            prior = prior_result(c,th,actor)
            if prior is not None:
                return dict(prior, alreadyApplied=True)
            state = current_state(c,th,actor)
            if state["offset"] != len(state["ids"]):
                raise Problem(409, "Сначала дождитесь завершения проверки.")
            if not hmac.compare_digest(state["credentialRevision"],revision):
                raise Problem(409, "Подключение Битрикс24 изменилось. Повторите проверку.")
            candidates = recheck(c,state)
            verified = set(state["verified"])
            targets = [x for x in candidates if x["crmId"] in verified and x["status"] != DESIRED]
            if not targets:
                raise Problem(409, "Нет подтверждённых статусов для изменения.")
            now = int(time.time())
            run_id = secrets.token_urlsafe(24)
            snapshot = []
            for item in targets:
                rid = item["recordId"]
                found = c.execute("SELECT data,version FROM records WHERE id=?",(rid,)).fetchone()
                if not found or found[1] != item["version"] or hashlib.sha256(found[0].encode("utf-8")).hexdigest() != item["rawHash"]:
                    raise Problem(409, "Компания изменилась. Повторите проверку, ничего не обновлено.")
                record = json.loads(found[0])
                # This is the only mutation to the record data.
                record["status"] = DESIRED
                changed = c.execute("UPDATE records SET data=?,version=version+1 WHERE id=? AND version=?",
                     (json.dumps(record,ensure_ascii=False),rid,item["version"]))
                if changed.rowcount != 1:
                    raise Problem(409, "Компания изменилась. Повторите проверку, ничего не обновлено.")
                c.execute("INSERT INTO history(record_id,changes,actor) VALUES(?,?,?)",
                          (rid,json.dumps({"status":DESIRED},ensure_ascii=False),actor))
                snapshot.append({"recordId":rid,"versionBefore":item["version"],
                    "versionAfter":item["version"]+1, "hadStatus":item["hadStatus"],
                    "oldStatus":item["oldStatus"], "newStatus":DESIRED})
            # Snapshot and audit live in the same SQLite transaction as the
            # changes. The owner can download it; it contains no contacts or
            # credentials. Exact record/version pairs permit safe restoration.
            updated_at = datetime.fromtimestamp(now, timezone.utc).isoformat()
            result = {"updated":len(snapshot),"alreadyRows":summary(state)["alreadyRows"],
                      "runId":run_id,"updatedAt":updated_at,
                      "snapshotUrl":PREFIX+"/snapshot/"+run_id}
            backup = {"format":"osk-bitrix-status-snapshot-v1","runId":run_id,
                      "createdAt":updated_at,"records":snapshot}
            c.execute("INSERT INTO bitrix_status_runs VALUES(?,?,?,?,?,?)",
                      (run_id,th,actor,now,json.dumps(backup,ensure_ascii=False),json.dumps(result,ensure_ascii=False)))
            admin_store.record_in(c,actor,"bitrix_status","Компании Битрикс24",
                  "Установлен статус «В работе»: "+str(len(snapshot))+" карточек",
                  {"runId":run_id,"updated":len(snapshot)},key="bitrix-status-"+run_id)
            c.execute("DELETE FROM bitrix_status_previews WHERE token_hash=?",(th,))
        return result


def error_response(exc):
    if isinstance(exc, Problem):
        return jsonify(error=exc.message),exc.status
    if isinstance(exc, bitrix_lookup_routes.RequestUnavailable):
        return jsonify(error=exc.reason),exc.status
    if isinstance(exc, bitrix_lookup.LookupError):
        if exc.code in ("credential_configuration","credential_missing"):
            message = "Подключение к Битрикс24 не настроено."
        elif exc.code in ("access_or_scope","method_or_access","crm_scope_missing"):
            message = "Битрикс24 не подтвердил право чтения CRM."
        elif exc.code in ("network_or_timeout","rate_limit"):
            message = "Битрикс24 не ответил вовремя. Повторите проверку."
        else:
            message = "Не удалось подтвердить точную выборку Битрикс24. Изменения не внесены."
        return jsonify(error=message),422
    # Never propagate arbitrary errors, webhook addresses, or record data.
    return jsonify(error="Не удалось безопасно завершить действие. Повторите проверку."),503


def register(app):
    def owner():
        return section_access.is_owner(getattr(g,"user",None) or {})

    def forbidden():
        return jsonify(error="Доступно только владельцу портала."),403

    def valid(keys):
        origin=request.headers.get("Origin")
        secure=request.is_secure or (request.host.split(":",1)[0] in ("localhost","127.0.0.1")
                                      and request.remote_addr in ("127.0.0.1","::1"))
        if not secure or request.headers.get("X-Requested-With")!="OSK-Map" or (origin and origin.rstrip("/")!=request.host_url.rstrip("/")):
            raise Problem(403,"Недопустимый источник или незашифрованное подключение.")
        request.max_content_length=2048
        if request.args or not request.is_json or (request.content_length is not None and request.content_length>2048):
            raise Problem(400,"Некорректный запрос.")
        data=request.get_json(silent=True)
        if not isinstance(data,dict) or set(data)!=keys:
            raise Problem(400,"Некорректный запрос.")
        return data

    @app.get("/admin/bitrix-status.js")
    def bitrix_status_js():
        if not owner():
            return forbidden()
        return send_from_directory(STATIC,"bitrix-status.js")

    @app.post(PREFIX+"/preview")
    def bitrix_status_preview():
        if not owner():
            return forbidden()
        try:
            valid(set())
            return jsonify(start(g.user["login"]))
        except Exception as exc:
            return error_response(exc)

    @app.post(PREFIX+"/step")
    def bitrix_status_step():
        if not owner():
            return forbidden()
        try:
            data=valid({"token"})
            return jsonify(step(g.user["login"],data["token"]))
        except Exception as exc:
            return error_response(exc)

    @app.post(PREFIX+"/apply")
    def bitrix_status_apply():
        if not owner():
            return forbidden()
        try:
            data=valid({"token","confirm"})
            if data["confirm"] is not True:
                raise Problem(400,"Подтвердите обновление статусов.")
            return jsonify(apply(g.user["login"],data["token"]))
        except Exception as exc:
            return error_response(exc)

    @app.get(PREFIX+"/snapshot/<run_id>")
    def bitrix_status_snapshot(run_id):
        if not owner():
            return forbidden()
        if not RUN.fullmatch(run_id) or request.args:
            return jsonify(error="Копия не найдена."),404
        with crm_store.connect() as c:
            row=c.execute("SELECT snapshot FROM bitrix_status_runs WHERE run_id=? AND actor=?",
                          (run_id,g.user["login"])).fetchone()
        if not row:
            return jsonify(error="Копия не найдена."),404
        return Response(row[0],mimetype="application/json",headers={
            "Content-Disposition":'attachment; filename="osk-bitrix-status-'+run_id+'.json"',
            "Cache-Control":"private, no-store"})
