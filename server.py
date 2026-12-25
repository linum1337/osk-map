import os,hmac,threading,urllib.request,urllib.error,json,io,shutil,re,secrets,hashlib,mimetypes
from pathlib import Path
from urllib.parse import urlsplit
from flask import Flask,request,jsonify,send_from_directory,Response,abort,g,send_file,redirect,session,render_template_string
from werkzeug.middleware.proxy_fix import ProxyFix
# Minimal container images may not include WebP in the system MIME database.
mimetypes.add_type("image/webp", ".webp")
import activity_store,site_backup,database_dump,admin_store,admin_routes,section_access,closure_prices,competitor_catalog
import news_store,news_routes,manager_desk,training_access,mobile_portal
import bitrix_lookup_routes,bitrix_webhook_admin,bitrix_status
import crm_store,auth_store,table_export,head_office,workspace_store,bitrix_import,supplier_catalog,contact_enrichment,warehouse_store,warehouse_routes
ROOT=Path(__file__).resolve().parent
USERNAME=os.environ.get('APP_USER','osk')
PASSWORD=os.environ.get('APP_PASSWORD','')
if len(PASSWORD)<16:raise RuntimeError('Set APP_PASSWORD to a password of at least 16 characters')
crm_store.init()
auth_store.init()
head_office.init()
workspace_store.initialize()
warehouse_store.init()
admin_store.init()
bitrix_status.init()
news_store.init()
manager_desk.init()
section_access.init()
activity_store.init()
app=Flask(__name__,static_folder=None)
app.config['MAX_CONTENT_LENGTH']=100000
key_file=crm_store.DB.parent/'session.key'
try:
 with key_file.open('x') as key: key.write(secrets.token_hex(32))
 key_file.chmod(0o600)
except FileExistsError:pass
app.secret_key=key_file.read_text().strip()
app.config.update(SESSION_COOKIE_SECURE=True,SESSION_COOKIE_HTTPONLY=True,SESSION_COOKIE_SAMESITE='Lax',SESSION_COOKIE_NAME='osk_session')
def revision(marker):return hmac.new(app.secret_key.encode(),marker.encode(),hashlib.sha256).hexdigest()
def staff_revision(marker,login):return revision(marker+admin_store.revision_token(login))
def account(login,password=None):
 if login==USERNAME:
  if password is not None and hmac.compare_digest(password.encode(),PASSWORD.encode()):return {'login':USERNAME,'role':'admin','canExport':True},revision(PASSWORD)
 if password is not None:
  user=auth_store.authenticate(login,password)
  if not user:
   warehouse_user,hashed=warehouse_store.identity(login,password)
   return (warehouse_user,staff_revision(hashed,warehouse_user['login'])) if warehouse_user else (None,None)
  login=user['login']
 with crm_store.connect() as c:row=c.execute('SELECT display_name,manager,password_hash FROM accounts WHERE login=? AND active=1',(auth_store.normalize(login),)).fetchone()
 if not row:
  warehouse_user,hashed=warehouse_store.identity(login)
  return (warehouse_user,staff_revision(hashed,warehouse_user['login'])) if warehouse_user else (None,None)
 return {'login':row[0],'manager':row[1],'role':'manager','canExport':False},staff_revision(row[2],row[0])
def session_user():
 login=session.get('login')
 if not isinstance(login,str):return None
 if session.get('kind')=='admin':user,rev=({'login':USERNAME,'role':'admin','canExport':True},revision(PASSWORD)) if login==USERNAME else (None,'')
 else:user,rev=account(login)
 return user if user and hmac.compare_digest(session.get('revision',''),rev) else None

# Run only behind the supplied Caddy proxy (one trusted hop).
app.wsgi_app=ProxyFix(app.wsgi_app,x_for=1,x_proto=1,x_host=1)
cache=crm_store.DB.parent/'tiles';cache.mkdir(parents=True,exist_ok=True)
slots=threading.BoundedSemaphore(6)
MODULE_DATA=crm_store.DB.parent/'modules'
for module in ('transport','suppliers'):
 target=MODULE_DATA/module;target.mkdir(parents=True,exist_ok=True)
 bootstrap=ROOT/'module-data'/module
 if bootstrap.is_dir():
  for file in bootstrap.iterdir():
   if file.is_file() and not (target/file.name).exists():shutil.copy2(file,target/file.name)

TRAINING_COURSES=tuple(training_access.COURSES)
TRAINING_PAGE_PATHS={'/training/'+slug+'/' for slug in TRAINING_COURSES}
PORTAL_PAGES={'/settings/','/competitors','/competitors/','/','/index.html','/transport','/transport/','/suppliers','/suppliers/','/companies','/companies/','/requests','/requests/','/warehouse','/warehouse/','/admin','/admin/','/training','/training/','/training/optical-cable/','/references','/references/'} | {manager_desk.PAGE, section_access.REFERENCE_VIDEO, section_access.REFERENCE_VIDEO.rstrip('/')} | TRAINING_PAGE_PATHS | {path.rstrip('/') for path in TRAINING_PAGE_PATHS}

# Requests served before session lookup. The sync probe only bypasses the
# generic page guard; its route still checks its own access rules.
PUBLIC_ENTRY_PATHS = {
    "/healthz", "/login", "/login.css", "/login.js", "/assets/osk-logo.png",
} | mobile_portal.ASSETS.keys()
READ_METHODS = {"GET", "HEAD"}
SAFE_METHODS = READ_METHODS | {"OPTIONS"}
API_PREFIXES = ("/api/", "/warehouse/api/")
WAREHOUSE_NO_REDIRECT_PREFIXES = API_PREFIXES + ("/references", "/training", "/admin")
HOME_PATHS = {"/", "/index.html"}
LARGE_REQUEST_LIMIT = 12_000_000
IMPORT_ENDPOINTS = {
    "/api/bitrix/preview", "/api/bitrix/preview-xlsx", "/api/bitrix/import",
    "/api/contacts/preview", "/api/contacts/enrich",
}


def _is_document_request():
    return request.headers.get("Sec-Fetch-Dest") == "document"


def _accepts_html():
    return request.accept_mimetypes.best == "text/html"


def _ignore_document_revalidation():
    # Let the portal adjust navigation and record each page opening.
    if request.method == "GET" and (
        request.path in PORTAL_PAGES
        or request.path.endswith((".html", "/"))
        or _is_document_request()
    ):
        request.environ.pop("HTTP_IF_MODIFIED_SINCE", None)
        request.environ.pop("HTTP_IF_NONE_MATCH", None)


def _current_request_user():
    user = session_user()
    auth = request.authorization
    if not user and auth and auth.type.lower() == "basic":
        user, _ = account(auth.username or "", auth.password or "")
    return user


def _login_required():
    if (
        request.method in READ_METHODS
        and (request.path in PORTAL_PAGES or _accepts_html() or _is_document_request())
        and not request.path.startswith(API_PREFIXES)
    ):
        return redirect("/login?next=" + request.path)
    return jsonify(error="Требуется вход"), 401


def _section_denied(user):
    if (
        user["role"] == "warehouse"
        and section_access.landing(user) == "/warehouse/"
        and request.method == "GET"
        and (
            request.path in HOME_PATHS
            or request.headers.get("Sec-Fetch-Mode") == "navigate"
            or _is_document_request()
            or _accepts_html()
        )
        and not request.path.startswith(WAREHOUSE_NO_REDIRECT_PREFIXES)
    ):
        return redirect("/warehouse/")
    return jsonify(error="У вас нет доступа к этому разделу"), 403


def _apply_import_limits(user):
    if section_access.canonical(request.path).startswith(("/admin", "/api/admin/")):
        request.max_content_length = LARGE_REQUEST_LIMIT
    if request.path in IMPORT_ENDPOINTS:
        if not section_access.has(user, "administration"):
            return jsonify(error="Импорт доступен только администратору"), 403
        request.max_content_length = LARGE_REQUEST_LIMIT
    return None


def _export_denied(user):
    is_allowed_price_download = (
        request.path == "/warehouse/api/prices.xlsx" and section_access.has(user, "prices")
    )
    is_export = request.path.startswith("/api/export/") or request.path.lower().endswith(
        (".csv", ".xlsx", ".xls", ".zip")
    )
    return not is_allowed_price_download and is_export and not user["canExport"]


def _check_write_origin():
    if request.method in SAFE_METHODS:
        return None
    if request.headers.get("X-Requested-With") != "OSK-Map":
        return jsonify(error="Недопустимый запрос"), 403
    origin = request.headers.get("Origin")
    if origin and origin.rstrip("/") != request.host_url.rstrip("/"):
        return jsonify(error="Недопустимый источник"), 403
    return None


@app.before_request
def guard():
    """Проверяем вход, доступ к разделу и ограничения действия в этом порядке."""
    _ignore_document_revalidation()
    if request.path in PUBLIC_ENTRY_PATHS:
        return None
    if request.path == manager_desk.SYNC and request.method in READ_METHODS:
        return None

    g.user = _current_request_user()
    if not g.user:
        return _login_required()
    g.user = section_access.decorate(g.user)
    if not section_access.allowed_path(g.user, request.path):
        return _section_denied(g.user)

    if request.path in HOME_PATHS:
        landing = section_access.landing(g.user)
        if landing != "/":
            return redirect(landing)
    import_denial = _apply_import_limits(g.user)
    if import_denial is not None:
        return import_denial
    if _export_denied(g.user):
        return jsonify(error="Выгрузка доступна только администратору"), 403
    return _check_write_origin()


PRIVATE_PAGE_PREFIXES = (
    "/warehouse", "/admin/", "/api/admin/", "/training/", "/companies/training/",
    "/references", "/companies/references/", "/competitors", "/companies/competitors/",
)
ACTIVITY_SCRIPT = '<script src="/activity.js" defer></script>'


def _render_portal_html(response, user):
    """Добавляем меню доступных разделов и счётчик только в страницы портала."""
    import portal_visibility

    response.direct_passthrough = False
    html = response.get_data(as_text=True)
    if request.path == "/admin/" and user.get("role") == "admin" and user.get("login") == USERNAME:
        html = html.replace(
            "<!-- OWNER_BAKERY_ADMIN -->",
            '<a class="button" href="/baking/admin/">Админка «Мука и магия»</a>',
            1,
        )
        html = html.replace("<!-- OWNER_BITRIX_NAV -->", bitrix_webhook_admin.OWNER_NAV, 1)
        html = html.replace("<!-- OWNER_BITRIX_CONNECTION -->", bitrix_webhook_admin.OWNER_MARKUP.replace("</section>", bitrix_status.OWNER_CARD + "</section>", 1) + bitrix_status.OWNER_SCRIPT, 1)
    if section_access.canonical(request.path).startswith("/training") and user["role"] != "admin":
        html = html.replace(
            "Доступно только администратору. Материалы готовятся к обучению менеджеров.",
            "Здесь доступны назначенные вам материалы.",
        ).replace("Только администратор", "Учебный курс ОСК")

    html = portal_visibility.render(html, user, request.path, request.host)
    if not request.path.startswith("/settings/") and "/activity.js" not in html:
        marker = next((tag for tag in ("</body>", "</html>") if tag in html), None)
        html = html.replace(marker, ACTIVITY_SCRIPT + marker, 1) if marker else html + ACTIVITY_SCRIPT
    if request.path in PORTAL_PAGES:
        html = mobile_portal.add_mobile_head(html)
    response.set_data(html)
    response.headers.pop("ETag", None)
    response.headers.pop("Last-Modified", None)


def _cache_policy(response):
    if (
        (request.path.startswith(bitrix_lookup_routes.PREFIX) and request.path.endswith(bitrix_lookup_routes.SUFFIX))
        or response.mimetype == "text/html"
        or request.path in {"/admin", "/training", manager_desk.SYNC}
        or request.path.startswith(PRIVATE_PAGE_PREFIXES)
    ):
        return "private, no-store"
    if request.path.startswith("/tiles/") and response.status_code == 200:
        return "private, max-age=604800"
    return "private, no-cache"


@app.after_request
def headers(response):
    user = getattr(g, "user", None)
    if response.status_code == 200 and response.mimetype == "text/html" and user:
        _render_portal_html(response, user)
    elif response.mimetype == "text/html" and request.path == "/login":
        response.set_data(mobile_portal.add_mobile_head(response.get_data(as_text=True)))
    response.headers.update({
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "strict-origin-when-cross-origin",
        "Cache-Control": _cache_policy(response),
    })
    return response


@app.route('/login',methods=['GET','POST'])
def login_page():
 error=''
 if 'login_csrf' not in session:session['login_csrf']=secrets.token_urlsafe(32)
 next_page=request.values.get('next','/')
 try:
  target=urlsplit(next_page)
  allowed={'/baking/admin/','/competitors/','/','/transport/','/suppliers/','/companies/','/requests/','/warehouse/','/admin/','/training/','/training/optical-cable/','/references/',manager_desk.PAGE,section_access.REFERENCE_VIDEO} | TRAINING_PAGE_PATHS
  path=target.path
  if path in ('/transport','/suppliers','/companies','/requests','/warehouse','/admin','/training','/references','/competitors') or path in {item.rstrip('/') for item in TRAINING_PAGE_PATHS | {section_access.REFERENCE_VIDEO}}:path+='/'
  if target.scheme or target.netloc or path not in allowed or any(char in next_page for char in ('\\','\r','\n')):next_page='/'
  else:next_page=target._replace(path=path).geturl()
 except ValueError:next_page='/'
 if request.method=='POST':
  origin=request.headers.get('Origin')
  token=request.form.get('csrf','')
  if (origin and origin.rstrip('/')!=request.host_url.rstrip('/')) or not hmac.compare_digest(token,session['login_csrf']):return Response('Обновите страницу входа и повторите попытку',403)
  user,rev=account(request.form.get('login',''),request.form.get('password',''))
  if user:
   g.activity_login=user
   session.clear();session.update(login=user['login'],kind=user['role'],revision=rev)
   user=section_access.decorate(user)
   return redirect(next_page if next_page!='/' and section_access.allowed_path(user,next_page) else section_access.landing(user),code=303)
  error='Неверный логин или пароль'
 disabled=auth_store.disabled_logins()
 options=[(USERNAME,'Администратор · '+USERNAME)]+[(name,name) for name in ['Андрей Логинов','Анна Скрынник','Светлана Квашина','Любовь Коровина'] if name!=USERNAME and auth_store.normalize(name) not in disabled]
 seen={auth_store.normalize(value) for value,_ in options}
 for name in auth_store.users()+warehouse_store.users():
  if auth_store.normalize(name) not in seen:options.append((name,name));seen.add(auth_store.normalize(name))
 return render_template_string((ROOT/'app/login.html').read_text(),options=options,csrf=session['login_csrf'],next_page=next_page,error=error,selected=request.form.get('login',USERNAME)),401 if error else 200
@app.post('/api/admin/users')
def create_manager():
 if not section_access.has(g.user,'administration'):return jsonify(error='Доступно только администратору'),403
 status,data=auth_store.provision(request.get_json(silent=True),USERNAME)
 return jsonify(data),status
@app.post('/api/admin/backup/database')
def download_database_dump():
 if not section_access.has(g.user,'administration') or not section_access.has(g.user,'exports'):return jsonify(error='Доступно только администратору'),403
 try:archive=database_dump.build_dump(crm_store.DB)
 except database_dump.BackupSpaceError:return jsonify(error='Недостаточно свободного места для создания дампа базы'),507
 try:
  admin_store.record(g.user['login'],'backup','База данных','Создан SQL-дамп рабочей базы')
  response=send_file(archive,mimetype='application/gzip',as_attachment=True,download_name='osk-database.sql.gz',max_age=0)
  response.headers['Cache-Control']='private, no-store'
  response.call_on_close(archive.close)
  return response
 except BaseException:
  archive.close()
  raise

@app.post('/api/admin/backup')
def download_site_backup():
 if not section_access.has(g.user,'administration'):return jsonify(error='Доступно только администратору'),403
 archive=site_backup.build_backup(crm_store.DB,USERNAME,PASSWORD,request.host)
 admin_store.record(g.user['login'],'backup','Сайт','Создана полная резервная копия сайта')
 response=send_file(archive,mimetype='application/gzip',as_attachment=True,download_name='osk-site-backup.tar.gz',max_age=0)
 response.headers['Cache-Control']='private, no-store'
 response.call_on_close(archive.close)
 return response
@app.get('/login.css')
def login_css():return send_from_directory(ROOT/'app','login.css')
@app.post('/logout')
def logout():
 session.clear();return jsonify(ok=True)
@app.get('/healthz')
def health():return jsonify(ok=True)
@app.get('/api/me')
def current_user():return jsonify(g.user)
@app.get('/access.js')
def access_script():
 payload=json.dumps(g.user,ensure_ascii=True).replace('<','\\u003c')
 return Response('window.CURRENT_USER='+payload+';document.documentElement.classList.toggle("is-admin",window.CURRENT_USER.canExport);',mimetype='application/javascript')
@app.post('/api/export/table/<format>')
def export_table(format):
 if format not in ('csv','xlsx'):abort(404)
 body=request.get_json(silent=True)
 ids=body.get('ids') if isinstance(body,dict) else None
 if not isinstance(ids,list) or len(ids)>10000 or any(not isinstance(x,str) for x in ids) or len(set(ids))!=len(ids):return jsonify(error='Некорректная выборка'),400
 working=body.get('working',False)
 if type(working) is not bool or working and format!='xlsx':return jsonify(error='Некорректная версия таблицы'),400
 if working and not section_access.is_owner(g.user):return jsonify(error='Доступно только владельцу портала'),403
 try:records,history=crm_store.export_snapshot(ids,include_hq=True)
 except KeyError:return jsonify(error='Запись не найдена. Обновите таблицу'),400
 columns_from=None
 if working:
  columns_from=records
  records=[r for r in records if not r['headOfficeTransmitted']]
  remaining={id for id,r in zip(ids,columns_from) if not r['headOfficeTransmitted']}
  history=[h for h in history if h['recordId'] in remaining]
 payload=table_export.xlsx_bytes(records,history,columns_from=columns_from) if format=='xlsx' else table_export.csv_bytes(records)
 mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' if format=='xlsx' else 'text/csv; charset=utf-8'
 return send_file(io.BytesIO(payload),mimetype=mime,as_attachment=True,download_name='Рабочая версия.xlsx' if working else 'Companies.'+format)
@app.get('/api/head-office-requests')
def head_office_rows():
 owner=section_access.is_owner(g.user)
 return jsonify([dict(r,canComplete=owner,canResolve=bool(owner and r['active'] and r['currentRecord'] and r['currentRecord']['latestRequestId']==r['id']),canLookup=bool(owner and bitrix_lookup_routes.eligible(r))) for r in head_office.rows()])
@app.post('/api/head-office-requests/<int:request_id>/resolve')
def head_office_resolve(request_id):
 if not section_access.is_owner(g.user):return jsonify(error='Доступно только владельцу портала'),403
 status,data=head_office.resolve(request_id,request.get_json(silent=True),g.user['login'])
 return jsonify(data),status
@app.get('/api/admin/client-trash')
def client_trash():
 if not section_access.is_owner(g.user):return jsonify(error='Доступно только владельцу портала'),403
 return jsonify(items=head_office.trash_rows())
@app.post('/api/admin/client-trash/<record_id>/restore')
def client_trash_restore(record_id):
 if not section_access.is_owner(g.user):return jsonify(error='Доступно только владельцу портала'),403
 status,data=head_office.restore(record_id,request.get_json(silent=True),g.user['login'])
 return jsonify(data),status
@app.post('/api/head-office-requests/<int:request_id>/complete')
def head_office_complete(request_id):
 if g.user['role']!='admin' or g.user['login']!=USERNAME:return jsonify(error='Доступно только владельцу портала'),403
 if not isinstance(request.get_json(silent=True),dict):return jsonify(error='Некорректный запрос'),400
 status,data=head_office.complete(request_id,g.user['login'])
 if status==200:data['canComplete']=True
 return jsonify(data),status
@app.post('/api/head-office-requests')
def head_office_create():
 status,data=head_office.create(request.get_json(silent=True),g.user['login'])
 return jsonify(data),status
@app.get('/requests/')
def head_office_page():return send_from_directory(ROOT/'app','head-office.html')
@app.get('/requests')
def head_office_redirect():return redirect('/requests/')
@app.post('/api/export/requests/xlsx')
def export_head_office():
 body=request.get_json(silent=True);ids=body.get('ids') if isinstance(body,dict) else None
 if not isinstance(ids,list) or len(ids)>10000 or any(type(id) is not int for id in ids) or len(ids)!=len(set(ids)):return jsonify(error='Некорректная выборка'),400
 try:clients,history=head_office.export_snapshot(ids)
 except KeyError:return jsonify(error='Запрос не найден'),404
 return send_file(io.BytesIO(table_export.xlsx_bytes(clients,history)),mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',as_attachment=True,download_name='Head-office-requests.xlsx')
@app.get('/data.js')
@app.get('/companies/data.js')
def company_data_script():return Response('window.PROVIDERS='+json.dumps(crm_store.rows(include_hq=True),ensure_ascii=False)+';',mimetype='application/javascript')
@app.get('/city-centres.js')
@app.get('/companies/city-centres.js')
def city_centres_script():return Response('window.CITY_CENTRES='+json.dumps(workspace_store.setting('cityCentres',{}),ensure_ascii=False)+';',mimetype='application/javascript')
@app.get('/scope-data.js')
@app.get('/companies/scope-data.js')
def company_scope_script():return Response(workspace_store.scope_script(),mimetype='application/javascript')
@app.get('/scope.js')
@app.get('/companies/scope.js')
def scope_compatibility():return Response('if(!window.inWorkArea)window.inWorkArea=r=>!r.hiddenReason;',mimetype='application/javascript')
@app.post('/api/bitrix/preview')
@app.post('/api/bitrix/import')
def import_bitrix_report():
 payload=request.get_json(silent=True)
 if not isinstance(payload,dict):return jsonify(error='Выберите подготовленный файл импорта Битрикс24 (JSON)'),400
 try:summary=bitrix_import.run(payload,crm_store.DB,ROOT/'app',apply=request.path.endswith('/import'))
 except (ValueError,KeyError,TypeError,AttributeError) as error:return jsonify(error='Не удалось проверить импорт: '+str(error)),400
 return jsonify(summary)
@app.post('/api/bitrix/preview-xlsx')
def preview_bitrix_excel():
 import bitrix_excel
 file=request.files.get('file')
 if file is None:return jsonify(error='Выберите Excel-файл Битрикс24'),400
 try:
  payload=bitrix_excel.prepare(file.stream.read(10_000_001),file.filename,request.form.get('date',''),request.form.get('sheet','').strip(),request.form.get('mode','responsibles-only'))
  summary=bitrix_import.run(payload,crm_store.DB,ROOT/'app')
 except (ValueError,KeyError,TypeError,AttributeError) as error:return jsonify(error=str(error)),400
 return jsonify(payload=payload,summary=summary)
@app.post('/api/contacts/preview')
@app.post('/api/contacts/enrich')
def enrich_public_contacts():
 try:summary=contact_enrichment.run(request.get_json(silent=True),crm_store.DB,apply=request.path.endswith('/enrich'),actor=g.user['login'])
 except (ValueError,TypeError,KeyError,AttributeError) as error:return jsonify(error='Не удалось проверить контакты: '+str(error)),400
 return jsonify(summary)
@app.get('/api/records')
def records():return jsonify(crm_store.rows(include_hq=True))
@app.patch('/api/records/<record_id>')
def update(record_id):
 if not record_id.startswith('office-') or not record_id[7:].isdigit():abort(404)
 body=request.get_json(silent=True)
 if not isinstance(body,dict):return jsonify(error='Некорректный запрос'),400
 try:status,data=crm_store.update(record_id,body,actor=g.user['login'],include_hq=True)
 except (TypeError,ValueError,AttributeError):return jsonify(error='Некорректные поля'),400
 return jsonify(data),status
@app.get('/tiles/<int:z>/<int:x>/<int:y>.png')
def tile(z,x,y):
 if z>19 or x>=2**z or y>=2**z:abort(400)
 dest=cache/str(z)/str(x)/(str(y)+'.png')
 if not dest.exists():
  if not slots.acquire(timeout=3):abort(503)
  try:
   if not dest.exists():
    for host in ('tile.openstreetmap.org',):
     try:
      req=urllib.request.Request(f'https://{host}/{z}/{x}/{y}.png',headers={'User-Agent':'OSK-company-map/1.0 (+https://github.com/freeder1980-svg/osk-map)','Referer':request.headers.get('Referer',request.host_url)})
      with urllib.request.urlopen(req,timeout=10) as r:data=r.read(2000000)
      if not data.startswith(b'\x89PNG\r\n\x1a\n'):continue
      dest.parent.mkdir(parents=True,exist_ok=True)
      # Each thread has its own temporary file; replacement is atomic.
      tmp=dest.with_suffix(f'.{threading.get_ident()}.tmp');tmp.write_bytes(data);tmp.replace(dest);break
     except (urllib.error.URLError,TimeoutError,OSError):continue
  finally:slots.release()
 if not dest.exists():abort(502)
 return send_from_directory(dest.parent,dest.name,mimetype='image/png')
@app.get('/')
def index():
 if g.user['role']!='admin' or g.user['login']!=USERNAME:
  return send_from_directory(ROOT/'app','portal.html')
 html=(ROOT/'app/portal.html').read_text(encoding='utf-8')
 card='<a class="portal-card portal-card--owner" href="'+manager_desk.PAGE+'"><span class="card-label">ТОЛЬКО РУКОВОДИТЕЛЮ</span><h3>Кабинет руководителя</h3><p>Планы, аналитика, сводки и комментарии.</p><span class="open-section">Открыть кабинет <span aria-hidden="true">→</span></span></a>'
 return Response(html.replace('<!-- OWNER_DESK -->',card,1),mimetype='text/html')
@app.get('/index.html')
def legacy_index():return redirect('/')
@app.get('/settings', strict_slashes=False)
def contact_settings():
 if not request.path.endswith('/'):return redirect('/settings/')
 return send_from_directory(ROOT/'app'/'settings','index.html')

@app.get('/references')
def references_redirect():return redirect('/references/')
@app.get('/references/')
def references_index():
 html=(ROOT/'app/references/index.html').read_text(encoding='utf-8')
 video_link=(f'<a class="competitor-price-link" href="{section_access.REFERENCE_VIDEO}">Видео <span aria-hidden="true">→</span></a>'
             if section_access.is_owner(g.user) else '')
 return Response(html.replace('<!-- OWNER_REFERENCE_VIDEO -->',video_link,1),mimetype='text/html')


@app.get(section_access.REFERENCE_VIDEO, strict_slashes=False)
def references_video():
 # Keep the document outside the static app tree; section_access gates every request.
 if not section_access.is_owner(g.user):abort(403)
 response=send_from_directory(ROOT/'templates','reference-video.html')
 response.headers['X-Robots-Tag']='noindex, nofollow, noarchive'
 response.vary.add('Cookie')
 response.vary.add('Authorization')
 return response


@app.get('/training')
def training_redirect():return redirect('/training/')
@app.get('/training/')
def training_index():
 permissions=g.user['permissions']
 if permissions['trainingIntro']:return send_from_directory(training_access.ROOT,'index.html')
 return render_template_string("""
<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Обучение · ОСК</title><link rel="stylesheet" href="/training/training.css"><link rel="stylesheet" href="/portal-nav.css"><link rel="stylesheet" href="/portal-sections.css"></head>
<body class="osk-section osk-training"><main class="training-home beginner-home">
<header class="osk-hero"><div class="eyebrow">ОСК · РАЗВИТИЕ ПРОДАЖ</div><h1>Обучение продавца ОСК</h1>
<p class="lead">Откройте любой из назначенных вам материалов.</p></header>
<section class="course-grid" aria-label="Доступные материалы">
{% for course in courses %}<a class="course-card" href="/training/{{ course.slug }}/"><h2>{{ course.title }}</h2><p>{{ course.intro }}</p><span>Открыть курс</span></a>{% endfor %}
{% if simulator %}<a class="course-card" href="/training/network-builder.html"><h2>Тренажёр «Собери сеть»</h2><p>Практика по подбору кабеля, муфт и других материалов.</p><span>Открыть тренажёр</span></a>{% endif %}
</section></main><script src="/portal-nav.js"></script></body></html>
""",courses=training_access.catalog(permissions),simulator=permissions[training_access.SIMULATOR])
@app.get('/training/courses.json')
@app.get('/companies/training/courses.json')
def training_catalog():return jsonify(training_access.catalog(g.user['permissions']))
@app.get('/training/beginner.json')
@app.get('/companies/training/beginner.json')
def training_beginner():return jsonify(training_access.beginner(g.user['permissions']))
@app.get('/training/<any('+','.join(repr(slug) for slug in TRAINING_COURSES)+'):course_slug>/')
def training_course(course_slug):
 if course_slug not in TRAINING_COURSES:abort(404)
 return send_from_directory(ROOT/'app/training'/course_slug,'index.html')
@app.get('/companies')
def companies_redirect():return redirect('/companies/')
@app.get('/companies/')
def companies_index():return send_from_directory(ROOT/'app','index.html')
@app.get('/offices.csv')
@app.get('/companies/offices.csv')
@app.get('/providers.csv')
@app.get('/companies/providers.csv')
def live_client_directory():
 if not section_access.is_owner(g.user):return jsonify(error='Доступно только владельцу портала'),403
 kind=Path(request.path).stem.casefold()
 return send_file(io.BytesIO(table_export.live_directory_csv(crm_store.rows(),kind)),mimetype='text/csv; charset=utf-8',as_attachment=True,download_name=kind+'.csv')
@app.get('/companies/<path:name>')
def companies_asset(name):
 if name.casefold() in {'offices.csv','providers.csv'}:return live_client_directory()
 return send_from_directory(ROOT/'app',name)
@app.get('/suppliers')
def suppliers_redirect():return redirect('/suppliers/')
@app.get('/suppliers/')
def suppliers_index():return send_from_directory(ROOT/'modules/suppliers','index.html')
@app.get('/suppliers/<path:name>')
def suppliers_file(name):
 if name=='app.js':return send_from_directory(ROOT/'modules/suppliers',name)
 allowed={'data.js','networks.js','networks.json','suppliers.json','suppliers.csv','audit.html','audit.md','site-audit.json'}
 if name not in allowed:abort(404)
 if name in ('data.js','networks.js','suppliers.json','networks.json','suppliers.csv'):
  rows,networks=supplier_catalog.load(MODULE_DATA/'suppliers')
  if name=='suppliers.json':return jsonify(rows)
  if name=='networks.json':return jsonify(networks)
  if name=='suppliers.csv':return Response(supplier_catalog.csv_text(rows),mimetype='text/csv; charset=utf-8',headers={'Content-Disposition':'attachment; filename=suppliers.csv'})
  variable,value=('SUPPLIERS',rows) if name=='data.js' else ('NETWORKS',networks)
  return Response('const '+variable+'='+json.dumps(value,ensure_ascii=False)+';',mimetype='application/javascript')
 file=MODULE_DATA/'suppliers'/name
 if file.is_file():
  if name=='audit.html':
   html=file.read_text()
   css='<link rel="stylesheet" href="/portal-nav.css">'
   html=html.replace('</head>',css+'</head>',1) if '</head>' in html else html.replace('<style>',css+'<style>',1)
   scripts='<script src="/access.js"></script><script src="/portal-nav.js"></script>'
   html=html.replace('</body>',scripts+'</body>',1) if '</body>' in html else html.replace('</html>',scripts+'</html>',1)
   return Response(html,mimetype='text/html')
  return send_from_directory(file.parent,file.name)
 if name=='data.js':return Response('const SUPPLIERS=[];',mimetype='application/javascript')
 if name=='networks.js':return Response('const NETWORKS={};',mimetype='application/javascript')
 if name.endswith('.json'):return jsonify([])
 if name=='audit.html':return Response('<!doctype html><html lang="ru"><meta charset="utf-8"><p>Материалы проверки ещё не загружены.</p><a href="/suppliers/">Назад</a></html>',mimetype='text/html')
 abort(404)
@app.get('/transport')
def transport_redirect():return redirect('/transport/')
@app.get('/transport/')
def transport_index():
 html=(ROOT/'modules/transport/index.html').read_text()
 for id in ('offline-map','offline-towns','terminals-data','gazetteer-data'):
  file=MODULE_DATA/'transport'/(id+'.json')
  if file.is_file():
   payload=file.read_text().replace('</','<\\/')
   pattern=r'(<script\b[^>]*\bid="'+id+r'"[^>]*>)([\s\S]*?)(</script>)'
   html=re.sub(pattern,lambda m:m[1]+payload+m[3],html,count=1)
 return Response(html,mimetype='text/html')
@app.get('/<path:name>')
def static_file(name):
 if name.casefold() in {'offices.csv','providers.csv'}:return live_client_directory()
 asset=mobile_portal.ASSETS.get('/'+name)
 if asset:
  filename,mime=asset
  return send_from_directory(ROOT/'app',filename,mimetype=mime)
 return send_from_directory(ROOT/'app',name)

competitor_catalog.register(app,USERNAME)
closure_prices.register(app,USERNAME)
warehouse_routes.register(app,USERNAME)
bitrix_lookup_routes.register(app)
bitrix_webhook_admin.register(app)
bitrix_status.register(app)

admin_routes.register(app,USERNAME)
news_routes.register(app)
manager_desk.register(app,USERNAME)
activity_store.register(app,ROOT,USERNAME)


# The bakery is a separate WSGI application. The CRM processes none of its
# routes; only admin operations consult the existing OSK owner session.
from werkzeug.middleware.dispatcher import DispatcherMiddleware
from bakery.gateway import build as build_bakery


def bakery_owner_status(environ):
    with app.request_context(environ):
        user = session_user()
        if not user:
            return "anonymous"
        return "owner" if user.get("role") == "admin" and user.get("login") == USERNAME else "staff"


app.wsgi_app = DispatcherMiddleware(app.wsgi_app, {
    "/baking": ProxyFix(build_bakery(crm_store.DB.parent / "bakery", bakery_owner_status),
                        x_for=1, x_proto=1, x_host=1),
})
