"""Administrator dashboard endpoints and protected static assets."""
from pathlib import Path
from flask import Blueprint,g,request,jsonify,send_from_directory,redirect,send_file
import admin_store,admin_imports,crm_store,warehouse_store,section_access
import industry_humor,portable_backup
from datetime import datetime,timezone
import errno,sqlite3

ROOT=Path(__file__).resolve().parent/'app/admin'

def register(app,admin_name):
 bp=Blueprint('administration',__name__)
 @bp.before_request
 def protect():
  if not section_access.has(g.user,'administration'):return jsonify(error='Раздел доступен только администратору'),403
 @bp.get('/admin')
 def root_redirect():return redirect('/admin/')
 @bp.get('/admin/')
 def index():return send_from_directory(ROOT,'index.html')
 @bp.get('/admin/admin.css')
 def css():return send_from_directory(ROOT,'admin.css')
 @bp.get('/admin/admin.js')
 def js():return send_from_directory(ROOT,'admin.js')
 @bp.get('/admin/activity-admin.js')
 def activity_js():return send_from_directory(ROOT,'activity-admin.js')
 @bp.get('/api/admin/overview')
 def overview():
  with crm_store.connect() as c:
   companies=c.execute('SELECT COUNT(*) FROM records').fetchone()[0]
   history=c.execute('SELECT COUNT(*) FROM warehouse_history').fetchone()[0]
  users=admin_store.users(admin_name);totals=warehouse_store.snapshot()['totals']
  return jsonify(companies=companies,users=sum(r['active'] for r in users),warehouse=totals,warehouseHistory=history)
 @bp.post('/api/admin/modules/restore')
 def restore_map_modules():
  if g.user.get('role')!='admin' or g.user.get('login')!=admin_name:return jsonify(error='Доступно только владельцу портала'),403
  from module_restore import restore
  try:result=restore(crm_store.DB.parent,request.get_json(silent=True))
  except ValueError as error:return jsonify(error=str(error)),400
  admin_store.record(g.user['login'],'module_restore','Карты ТК и поставщиков','Восстановлены отсутствующие файлы карт',result)
  return jsonify(result)
 @bp.post('/api/admin/backup/portable')
 def download_portable_backup():
  if g.user.get('role')!='admin' or g.user.get('login')!=admin_name:
   return jsonify(error='Полный дамп доступен только владельцу портала'),403
  request.max_content_length=2048
  data=request.get_json(silent=True)
  try:
   archive=portable_backup.build(crm_store.DB,admin_name,data.get('passphrase') if isinstance(data,dict) else None)
  except ValueError as exc:return jsonify(error=str(exc)),400
  except portable_backup.BackupBusy:return jsonify(error='Другая копия уже создаётся. Попробуйте позже.'),409
  except portable_backup.BackupSpace as exc:return jsonify(error=str(exc)),507
  except portable_backup.BackupUnavailable as exc:return jsonify(error=str(exc)),503
  except OSError as exc:
   if exc.errno==errno.ENOSPC:return jsonify(error='Недостаточно места для дампа'),507
   return jsonify(error='Не удалось прочитать файлы портала. Повторите попытку.'),503
  except sqlite3.Error:return jsonify(error='Не удалось создать снимок базы. Повторите попытку.'),503
  try:
   admin_store.record(g.user['login'],'backup','Полный дамп портала','Создан зашифрованный архив для переноса')
   name=datetime.now(timezone.utc).strftime('osk-portal-%Y%m%d-%H%M%SZ.tar.gz.gpg')
   response=send_file(archive,mimetype='application/octet-stream',as_attachment=True,download_name=name,max_age=0)
   response.headers['Content-Length']=str(archive.seek(0,2));archive.seek(0)
   response.headers['Cache-Control']='private, no-store'
   response.call_on_close(archive.close)
   return response
  except BaseException:
   archive.close()
   raise
 @bp.get('/api/admin/accounts')
 def users():return jsonify(admin_store.users(admin_name))
 @bp.post('/api/admin/accounts')
 def create():
  status,data=admin_store.create(request.get_json(silent=True),g.user['login'],admin_name);return jsonify(data),status
 @bp.post('/api/admin/accounts/change')
 def change():
  status,data=admin_store.change(request.get_json(silent=True),g.user['login'],admin_name);return jsonify(data),status
 @bp.get('/api/admin/sections')
 def sections():return jsonify([{'id':k,'label':v} for k,v in section_access.SECTIONS])
 @bp.get('/api/admin/audit')
 def audit():
  before=request.args.get('before')
  if before is not None:
   try:before=int(before)
   except ValueError:return jsonify(error='Некорректная страница журнала'),400
   if not 0<before<2**63:return jsonify(error='Некорректная страница журнала'),400
  return jsonify(admin_store.audit(before))
 @bp.post('/api/admin/import/preview')
 def import_preview():
  request.max_content_length=12_000_000
  file=request.files.get('file')
  if not file:return jsonify(error='Выберите Excel-файл'),400
  content=file.stream.read(10_000_001)
  status,data=admin_imports.preview(content,file.filename,request.form.get('kind'),g.user['login'])
  return jsonify(data),status
 @bp.post('/api/admin/import/apply')
 def import_apply():
  status,data=admin_imports.apply(request.get_json(silent=True),g.user['login']);return jsonify(data),status
 app.register_blueprint(bp)
 industry_humor.register(app,admin_name)
