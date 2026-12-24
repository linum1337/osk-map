"""Owner-only integration settings. Responses never include credentials."""
from flask import g,jsonify,request
import section_access,bitrix_lookup,bitrix_webhook_store,bitrix_lookup_routes

PREFIX="/api/admin/bitrix-connection"
OWNER_NAV='<button data-section="bitrix">Битрикс24</button>'
OWNER_MARKUP="""<section data-panel="bitrix" hidden><article class="info bitrix-setup" id="bitrix-connection-card"><div class="bitrix-setup-head"><div><h2>Подключение к Битрикс24</h2><p>Для поиска ответственных в запросах головному офису.</p></div><span id="bitrix-connection-status" class="bitrix-setup-badge" role="status">Проверяю настройку…</span></div><form id="bitrix-connection-form" method="post" autocomplete="off"><label for="bitrix-connection-secret">Новый вебхук Битрикс24<input id="bitrix-connection-secret" type="password" maxlength="512" required autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="Вставьте адрес вебхука"></label><p class="hint">Сохранённый адрес не показывается. Новый ключ сохранится только после проверки подключения. Нужны права чтения CRM; для ФИО ответственных также доступ к пользователям.</p><div class="bitrix-setup-actions"><button type="submit" class="primary" id="bitrix-connection-save">Проверить и сохранить</button><button type="button" id="bitrix-connection-check">Проверить текущее подключение</button></div></form><p id="bitrix-connection-message" role="status" aria-live="polite"></p><p class="hint">Секрет хранится только на этом сервере и не включается в переносимый архив или дамп базы.</p></article></section><script defer src="/admin/bitrix-connection.js"></script>"""

def configured():
    try:bitrix_lookup.webhook_url()
    except Exception:return False
    return True

def verify(client):
    """No personal information returned or requested. A sentinel ID is never enumerated."""
    scope=client.call("scope",{},timeout=4)
    if not isinstance(scope.get("result"),list) or "crm" not in scope["result"]:
        raise bitrix_lookup.LookupError("crm_scope_missing")
    # Read permission check only: exact practically-unused positive int32 sentinel,
    # select ID only. No user/company contact fields are fetched.
    sentinel=2147483647
    reply=client.call("crm.company.list",{"filter":{"=ID":sentinel},"select":["ID"],"start":0},timeout=4)
    rows=reply.get("result")
    if not isinstance(rows,list) or reply.get("next") is not None or len(rows)>1 or any(
        not isinstance(x,dict) or bitrix_lookup.ident(x.get("ID"))!=sentinel for x in rows):
        raise bitrix_lookup.LookupError("invalid_response")

def check_origin():
    origin=request.headers.get("Origin")
    return request.headers.get("X-Requested-With")=="OSK-Map" and (not origin or origin.rstrip("/")==request.host_url.rstrip("/"))

def secure_transport():
    # Preview/testing only uses loopback. Never accept a credential from a remote HTTP request.
    return request.is_secure or (request.host.split(":",1)[0] in ("localhost","127.0.0.1") and request.remote_addr in ("127.0.0.1","::1"))

def failure(exc,saving):
    if isinstance(exc,bitrix_lookup.LookupError):
        if exc.code in ("credential_configuration","credential_missing"):
            message="Проверьте адрес действующего HTTPS-вебхука Битрикс24." if saving else "Подключение к Битрикс24 не настроено."
        elif exc.code in ("crm_scope_missing","access_or_scope","method_or_access"):
            message="Битрикс24 не подтвердил право чтения CRM."
        elif exc.code in ("network_or_timeout","rate_limit"):
            message="Битрикс24 не ответил вовремя. Повторите проверку позже."
        else:message="Не удалось безопасно проверить подключение."
    else:message="Не удалось сохранить настройку в защищённом хранилище."
    if saving:message+=" Предыдущий вебхук не изменён."
    return jsonify(configured=configured(),error=message),422

def register(app):
    def owner():
        return section_access.is_owner(getattr(g,"user",None) or {})
    def forbidden():
        return jsonify(error="Доступно только владельцу портала."),403
    def validate_request(keys):
        if not check_origin() or not secure_transport():
            return jsonify(error="Недопустимый источник или незашифрованное подключение."),403
        if request.args or not request.is_json or (request.content_length is not None and request.content_length>2048):
            return jsonify(error="Некорректный запрос."),400
        request.max_content_length=2048
        data=request.get_json(silent=True)
        if not isinstance(data,dict) or set(data)!=keys:
            return jsonify(error="Некорректный запрос."),400
        return None

    @app.get(PREFIX)
    def status():
        if not owner():return forbidden()
        return jsonify(configured=configured())

    @app.post(PREFIX)
    def save():
        if not owner():return forbidden()
        invalid=validate_request({"webhook"})
        if invalid:return invalid
        # Always validate using the same fixed-host normalization as actual lookups.
        try:
            candidate=bitrix_lookup.validate_webhook(request.get_json()["webhook"])
            with bitrix_lookup_routes.lock():
                verify(bitrix_lookup.RestClient(candidate))
                durable=bitrix_webhook_store.save(candidate)
        except bitrix_lookup_routes.RequestUnavailable as exc:
            return jsonify(configured=configured(),error=exc.reason),exc.status
        except (bitrix_lookup.LookupError,bitrix_webhook_store.StoreError) as exc:
            return failure(exc,True)
        except Exception:
            # No raw exception/traceback; it could include the submitted credential.
            return jsonify(configured=configured(),error="Не удалось безопасно выполнить действие. Повторите позже."),503
        return jsonify(configured=True,message="Подключение проверено, вебхук сохранён." if durable else
                       "Вебхук заменён, но не удалось подтвердить запись на диск. Проверьте подключение после перезапуска.")

    @app.post(PREFIX+"/check")
    def check():
        if not owner():return forbidden()
        invalid=validate_request(set())
        if invalid:return invalid
        try:
            with bitrix_lookup_routes.lock():verify(bitrix_lookup.RestClient())
        except bitrix_lookup_routes.RequestUnavailable as exc:
            return jsonify(configured=configured(),error=exc.reason),exc.status
        except bitrix_lookup.LookupError as exc:
            return failure(exc,False)
        except Exception:
            return jsonify(configured=configured(),error="Не удалось безопасно проверить подключение."),503
        return jsonify(configured=True,message="Соединение с CRM проверено. Доступ к карточкам зависит от прав пользователя Битрикс24.")
