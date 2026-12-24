"""Owner-only, read-only HQ request lookups; never persist external results."""
import fcntl
import json
import os
import sqlite3
import stat
from contextlib import contextmanager, closing
from flask import g, jsonify, request
import bitrix_lookup, crm_store, section_access

PREFIX = "/api/head-office-requests/"
SUFFIX = "/lookup"

class RequestUnavailable(Exception):
    def __init__(self,status,reason):
        self.status=status
        self.reason=reason
        super().__init__(reason)

@contextmanager
def lock():
    """One lookup across workers sharing the production data directory."""
    path=crm_store.DB.parent/".bitrix-lookup.lock"
    fd=os.open(path,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError("lookup lock must be regular")
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise RequestUnavailable(429,"Уже идёт поиск в Битрикс24. Дождитесь его завершения.") from None
        yield
    finally:
        os.close(fd)

def context(id_):
    """Single exact request and its current record. No history scans, no writes."""
    with closing(sqlite3.connect(crm_store.DB.resolve().as_uri()+"?mode=ro",uri=True,timeout=2)) as c:
        c.execute("PRAGMA query_only=ON")
        c.execute("BEGIN")
        row=c.execute("""SELECT h.record_id,h.snapshot,r.data,r.version,
           EXISTS(SELECT 1 FROM head_office_resolutions z WHERE z.record_id=h.record_id AND z.through_request>=h.id),
           EXISTS(SELECT 1 FROM client_trash t WHERE t.record_id=h.record_id AND t.restored_at IS NULL),
           (SELECT max(h2.id) FROM head_office_requests h2 WHERE h2.record_id=h.record_id)
           FROM head_office_requests h LEFT JOIN records r ON r.id=h.record_id WHERE h.id=?""",(id_,)).fetchone()
    if not row:
        raise RequestUnavailable(404,"Запрос не найден.")
    rid,snapshot,current,version,resolved,trashed,latest=row
    if resolved or trashed or current is None:
        raise RequestUnavailable(409,"Запрос закрыт или компания недоступна. Обновите список.")
    if latest!=id_:
        raise RequestUnavailable(409,"Появился новый запрос по компании. Откройте его.")
    a,b=json.loads(snapshot),json.loads(current)
    if not isinstance(a,dict) or not isinstance(b,dict) or a.get("officeId")!=rid or b.get("officeId")!=rid:
        raise RequestUnavailable(409,"Исходная запись не подтверждена. Поиск не выполнен.")
    # Raw tuples permit a fail-closed recheck even if a concurrent process edited data
    # without bumping the version; never pass them into the response.
    return (rid,snapshot,current,version),a,b

def eligible(row):
    """Align the button with the latest active request used for owner decisions."""
    cur=row.get("currentRecord")
    return bool(row.get("active") is True and cur and cur.get("latestRequestId")==row.get("id"))

def register(app):
    @app.post(PREFIX+"<int:request_id>"+SUFFIX)
    def hq_bitrix_lookup(request_id):
        # The portal's global auth/CSRF guard also runs first. This is intentionally
        # duplicated so registration in another application cannot silently widen scope.
        if not section_access.is_owner(getattr(g,"user",None) or {}):
            return jsonify(error="Доступно только владельцу портала."),403
        origin=request.headers.get("Origin")
        if request.headers.get("X-Requested-With")!="OSK-Map" or (origin and origin.rstrip("/")!=request.host_url.rstrip("/")):
            return jsonify(error="Недопустимый источник запроса."),403
        if request.args or not request.is_json or (request.content_length is not None and request.content_length>1024):
            return jsonify(error="Поиск разрешён только по данным выбранного запроса."),400
        payload=request.get_json(silent=True)
        if not isinstance(payload,dict) or payload:
            return jsonify(error="Поиск разрешён только по данным выбранного запроса."),400
        try:
            with lock():
                stamp,snapshot,current=context(request_id)
                result=bitrix_lookup.lookup(snapshot,current,owner_authorized=True)
                # Network calls occur outside SQLite transaction. If an owner has
                # resolved the queue or someone edited its record in the meantime,
                # discard the old search, including any external matches.
                new_stamp,_,_=context(request_id)
                if stamp!=new_stamp:
                    raise RequestUnavailable(409,"Данные компании изменились во время поиска. Повторите проверку.")
                return jsonify(result)
        except RequestUnavailable as exc:
            return jsonify(error=exc.reason),exc.status
        except Exception:
            # Never log a traceback containing the webhook URL, CRM payload or contact values.
            return jsonify(error="Не удалось безопасно выполнить поиск. Попробуйте позже."),503
