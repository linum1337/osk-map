"""Persistent user activity. Store explicit safe fields, never request bodies or credentials."""
import datetime as dt,hashlib,json,re,time
from flask import request,g,jsonify,send_from_directory
import crm_store,section_access

LABELS=dict(section_access.SECTIONS,portal='Главная')
KINDS={'login':'Вход','logout':'Выход','visit':'Посещение','search':'Поиск','action':'Изменение данных','interaction':'Действие в интерфейсе','filter':'Фильтр','view':'Просмотр','export':'Скачивание','denied':'Отказ в доступе'}
FIELDS={'manager':'Менеджер','website':'Сайт','officePhone':'Телефон офиса','generalPhone':'Телефон','email':'Email','status':'Статус','notes':'Заметки'}
ACTIONS={'reserve':'Резерв','release':'Снятие резерва','sell':'Продажа','restore':'Возврат','import':'Импорт'}
MSK=dt.timezone(dt.timedelta(hours=3))
SALES_OPEN_RETENTION_DAYS=30
COMPANY_VIEWS={'company':'Просмотр карточки компании','company-edit':'Открытие карточки для редактирования','bitrix-details':'Просмотр данных Битрикс24','bitrix-comment':'Просмотр комментария Битрикс24','related-contacts':'Просмотр списка контактов','company-table':'Открытие таблицы компаний'}

def now():return time.time_ns()//1000000

def clean(value,limit=300):
 return re.sub(r'[\x00-\x1f\x7f]',' ',str(value or ''))[:limit]

def section(path):
 if path.rstrip('/')=='/references/closures':return 'referenceClosures'
 keys=section_access.required(path)
 return keys[-1] if keys else 'portal'

def insert(c,actor,kind,area,description,detail=None,status=200,created=None,key=None,source='server'):
 detail=dict(detail or {})
 if kind=='action':
  objects=detail.get('objects',{})
  item=detail.get('itemId') or objects.get('item_id')
  rid=detail.get('recordId') or objects.get('record_id')
  if area=='warehouse' and item:
   row=c.execute('SELECT data,status FROM warehouse_items WHERE id=?',(item,)).fetchone()
   if row:
    data=json.loads(row[0]);detail['objectLabel']=clean(str(data.get('marking',''))+' · Катушка '+str(data.get('reel','')),250)
    if source!='history':detail['stockStatus']={'available':'Свободно','reserved':'В резерве','sold':'Продано'}.get(row[1],row[1])
  elif rid:
   row=c.execute('SELECT data FROM records WHERE id=?',(rid,)).fetchone()
   if row:detail['objectLabel']=clean(json.loads(row[0]).get('name'),250)
 c.execute('INSERT OR IGNORE INTO portal_activity(created_at,actor,kind,section,description,details,status,source,source_key) VALUES(?,?,?,?,?,?,?,?,?)',(created or now(),clean(actor,100),kind,area,clean(description,400),json.dumps(detail or {},ensure_ascii=False),status,source,key))

def init():
 with crm_store.connect() as c:
  c.executescript('''CREATE TABLE IF NOT EXISTS portal_activity(id INTEGER PRIMARY KEY,created_at INTEGER NOT NULL,actor TEXT NOT NULL,kind TEXT NOT NULL,section TEXT NOT NULL,description TEXT NOT NULL,details TEXT NOT NULL,status INTEGER NOT NULL,source TEXT NOT NULL,source_key TEXT UNIQUE);
  CREATE INDEX IF NOT EXISTS portal_activity_time ON portal_activity(created_at,id);
  CREATE INDEX IF NOT EXISTS portal_activity_actor ON portal_activity(actor,created_at,id);
  CREATE TABLE IF NOT EXISTS portal_activity_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
  CREATE TABLE IF NOT EXISTS sales_news_open(day TEXT NOT NULL,actor TEXT NOT NULL,article_id TEXT NOT NULL,title TEXT NOT NULL,opened_at INTEGER NOT NULL,PRIMARY KEY(day,actor,article_id));''')
  # One transaction and a migration marker: old histories are copied once, never on every restart.
  c.execute('BEGIN IMMEDIATE')
  c.execute("INSERT OR IGNORE INTO portal_activity_meta VALUES('sales_news_started',?)",(str(now()),))
  c.execute("INSERT OR IGNORE INTO portal_activity_meta VALUES('company_views_started',?)",(str(now()),))
  purge_sales_opens_in(c)
  if not c.execute("SELECT 1 FROM portal_activity_meta WHERE key='started'").fetchone():
   for id,stamp,actor,description,target in c.execute('SELECT id,created_at,actor,description,target FROM admin_history').fetchall():
    insert(c,actor,'action','administration',description,{'target':clean(target)},created=stamp,key='admin:'+str(id),source='history')
   for id,stamp,actor,action,item,order in c.execute('SELECT id,created_at,actor,action,item_id,order_number FROM warehouse_history').fetchall():
    insert(c,actor,'action','warehouse',ACTIONS.get(action,action),{'itemId':item,'orderNumber':clean(order,200)},created=stamp,key='warehouse:'+str(id),source='history')
   for id,stamp,actor,changes,rid in c.execute('SELECT id,changed_at,actor,changes,record_id FROM history').fetchall():
    if not actor:continue
    try:created=int(dt.datetime.fromisoformat(stamp).replace(tzinfo=dt.timezone.utc).timestamp()*1000);fields=[FIELDS[k] for k in json.loads(changes) if k in FIELDS]
    except (ValueError,TypeError):continue
    insert(c,actor,'action','companies','Изменение компании',{'recordId':rid,'fields':fields},created=created,key='company:'+str(id),source='history')
   for id,stamp,actor,rid in c.execute('SELECT id,created_at,created_by,record_id FROM head_office_requests').fetchall():
    created=int(dt.datetime.fromisoformat(stamp).replace(tzinfo=dt.timezone.utc).timestamp()*1000)
    insert(c,actor,'action','requests','Отправка в головной офис',{'requestId':id,'recordId':rid},created=created,key='request:'+str(id),source='history')
   c.execute("INSERT INTO portal_activity_meta VALUES('started',?)",(str(now()),))

def record(actor,kind,area,description,detail=None,status=200,dedupe=False,source='server',key=None):
 with crm_store.connect() as c:
  if dedupe:
   c.execute('BEGIN IMMEDIATE')
   if c.execute('SELECT 1 FROM portal_activity WHERE actor=? AND kind=? AND section=? AND description=? AND details=? AND status=? AND created_at>? LIMIT 1',(actor,kind,area,description,json.dumps(detail or {},ensure_ascii=False),status,now()-15000)).fetchone():return
  insert(c,actor,kind,area,description,detail,status,source=source,key=key)

def sales_day(stamp=None):
 return dt.datetime.fromtimestamp((now() if stamp is None else stamp)/1000,MSK).date()

def purge_sales_opens_in(c,stamp=None):
 cutoff=(sales_day(stamp)-dt.timedelta(days=SALES_OPEN_RETENTION_DAYS-1)).isoformat()
 c.execute('DELETE FROM sales_news_open WHERE day<?',(cutoff,))

def sales_news_open(actor,article_id):
 """Only a currently visible sales item can be recorded; first open per MSK day."""
 from news_store import RETENTION_SECONDS
 import auth_store
 stamp=now();day=sales_day(stamp).isoformat()
 with crm_store.connect() as c:
  c.execute('BEGIN IMMEDIATE')
  row=c.execute("""SELECT data FROM industry_news WHERE id=? AND created>? AND json_extract(data,'$.category')='sales'""",(article_id,stamp//1000-RETENTION_SECONDS)).fetchone()
  if not row:return None
  purge_sales_opens_in(c,stamp)
  if c.execute('SELECT 1 FROM accounts WHERE login=? AND active=1',(auth_store.normalize(actor),)).fetchone() is None:return None
  inserted=c.execute('INSERT OR IGNORE INTO sales_news_open VALUES(?,?,?,?,?)',(day,actor,article_id,clean(json.loads(row[0]).get('title'),500),stamp)).rowcount
  return bool(inserted)

def sales_report(day):
 today=sales_day()
 requested=dt.date.fromisoformat(day)
 if requested.isoformat()!=day or requested>today:raise ValueError('Некорректная дата')
 with crm_store.connect() as c:
  purge_sales_opens_in(c)
  started=int(c.execute("SELECT value FROM portal_activity_meta WHERE key='sales_news_started'").fetchone()[0])
  available=(requested>=sales_day(started) and requested>=today-dt.timedelta(days=SALES_OPEN_RETENTION_DAYS-1))
  result={}
  if available:
   for actor in c.execute('SELECT display_name FROM accounts WHERE active=1 ORDER BY display_name'):
    if section_access.permissions(actor[0],'manager',c).get('news'):result[actor[0]]=[]
   for actor,article_id,title,stamp in c.execute('SELECT actor,article_id,title,opened_at FROM sales_news_open WHERE day=? ORDER BY actor,opened_at,article_id',(day,)):
    result.setdefault(actor,[]).append(dict(id=article_id,title=title,openedAt=stamp))
 return dict(day=day,startedAt=started,retentionDays=SALES_OPEN_RETENTION_DAYS,available=available,partial=available and requested==sales_day(started),managers=[dict(actor=actor,unique=len(items),articles=items) for actor,items in sorted(result.items())])

def request_details(path):
 detail={'path':path}
 if request.view_args:
  detail['objects']={k:clean(v,120) for k,v in request.view_args.items() if k in {'record_id','request_id','item_id','id','course_slug','format'}}
 body=request.get_json(silent=True) if request.is_json and request.content_length and request.content_length<=100000 else None
 if isinstance(body,dict):
  if path.startswith('/api/records/') and isinstance(body.get('changes'),dict):detail['fields']=[FIELDS[k] for k in body['changes'] if k in FIELDS]
  if path.startswith('/warehouse/api/items/'):
   detail['operation']=ACTIONS.get(body.get('action') if isinstance(body.get('action'),str) else '','Изменение склада');detail['orderNumber']=clean(body.get('orderNumber'),200)
  if path.startswith('/api/admin/accounts'):
   detail['target']=clean(body.get('login') if isinstance(body.get('login'),str) else '',100);detail['operation']={'password':'Смена пароля','permissions':'Изменение доступов','active':'Изменение возможности входа','role':'Изменение типа учётной записи'}.get(body.get('action') if isinstance(body.get('action'),str) else '','Создание пользователя')
  if path=='/api/head-office-requests':detail['recordId']=clean(body.get('recordId'),120)
  if path.startswith('/api/head-office-requests/') and path.endswith('/complete'):detail['operation']='Запрос в головной офис отработан'
 return detail

def _track(response):
 user=getattr(g,'user',None) or getattr(g,'activity_login',None)
 if not user:return response
 path=section_access.canonical(request.path)
 if path.startswith('/api/activity') or path.startswith('/api/admin/activity') or path.startswith('/api/admin/bitrix-connection') or path=='/activity.js':return response
 status=response.status_code;area=section(path);kind=None;detail={'path':path};description='';event_key=None
 if getattr(g,'activity_login',None):kind='login';description='Вход на портал'
 elif path=='/logout' and request.method=='POST':kind='logout';description='Выход с портала'
 elif status==403:kind='denied';description='Отказ в доступе'
 elif request.method=='GET' and status==200:
  if response.mimetype=='text/html':kind='visit';description=LABELS.get(area,area)
  elif path=='/competitors/api/products' and request.args.get('q','').strip():
   kind='search';description=clean(request.args['q']);detail.update({k:clean(request.args[k],200) for k in ['provider','category','manufacturer','region','match','priced','page'] if request.args.get(k)})
   result=response.get_json(silent=True)
   if isinstance(result,dict) and type(result.get('total')) is int:detail['resultCount']=result['total']
   if detail.get('provider'):
    from competitor_catalog import BY_SOURCE
    detail['providerLabel']=BY_SOURCE.get(detail['provider'],{}).get('name',detail['provider'])
   token=request.headers.get('X-OSK-Search-Id','')
   if detail.get('page','1')!='1':kind='view';description='Страница результатов поиска';detail['query']=clean(request.args['q'])
   elif re.fullmatch(r'[a-zA-Z0-9-]{16,80}',token):event_key='search:'+hashlib.sha256((user['login']+'|'+token).encode()).hexdigest()
  elif path.startswith('/competitors/api/product/') or path=='/warehouse/api/history' and request.args.get('item'):
   kind='view';description='Просмотр карточки';detail.update(request_details(path))
  elif 'attachment' in response.headers.get('Content-Disposition',''):kind='export';description='Скачивание файла'
 elif request.method in {'POST','PUT','PATCH','DELETE'}:
  if path=='/login':return response
  kind='export' if 'attachment' in response.headers.get('Content-Disposition','') else 'action'
  detail=request_details(path)
  description=detail.get('operation') or {'/competitors/api/refresh':'Запуск обновления цен конкурентов','/competitors/api/import':'Загрузка товаров конкурентов','/competitors/api/manufacturers':'Изменение производителя товара','/api/admin/backup':'Создание резервной копии','/api/admin/import/preview':'Проверка файла импорта','/api/admin/import/apply':'Применение импорта','/api/bitrix/preview':'Проверка файла Битрикс24','/api/bitrix/preview-xlsx':'Проверка Excel Битрикс24','/api/bitrix/import':'Импорт Битрикс24','/api/contacts/enrich':'Обновление контактов'}.get(path) or ('Изменение компании' if path.startswith('/api/records/') else 'Отправка в головной офис' if path=='/api/head-office-requests' else 'Скачивание файла' if kind=='export' else 'Запрос на изменение данных')
  if path.endswith('/preview') or path=='/api/bitrix/preview-xlsx':kind='view'
  if status<400 and response.is_json:
   result=response.get_json(silent=True)
   if isinstance(result,dict) and (result.get('repeated') is True or result.get('unchanged') is True):return response
  if status>=400:description+=' — не выполнено'
 if kind:
  try:record(user['login'],kind,area,description,detail,status,dedupe=event_key is None and kind in {'search','view'},key=event_key)
  except Exception:
   # Logging must not turn a completed sale/edit into an application error.
   from flask import current_app
   current_app.logger.exception('Unable to persist portal activity')
 return response

def track(response):
 try:return _track(response)
 except Exception:
  from flask import current_app
  current_app.logger.exception('Unable to collect portal activity')
  return response

def bounds(args):
 clauses=[];values=[]
 for key,op,extra in [('from','>=',0),('to','<',1)]:
  value=args.get(key,'')
  if value:
   date=dt.datetime.strptime(value,'%Y-%m-%d').replace(tzinfo=MSK)+dt.timedelta(days=extra)
   clauses.append('created_at'+op+'?');values.append(int(date.timestamp()*1000))
 if args.get('from') and args.get('to') and args['from']>args['to']:raise ValueError('Проверьте период')
 for name,column,allowed in [('user','actor',None),('kind','kind',KINDS),('section','section',LABELS)]:
  value=args.get(name,'')
  if value:
   if len(value)>100 or allowed is not None and value not in allowed:raise ValueError('Некорректный фильтр')
   clauses.append(column+'=?');values.append(value)
 text=args.get('text','').strip()
 if text:
  if len(text)>300:raise ValueError('Слишком длинный запрос')
  clauses.append('(instr(activity_fold(description),activity_fold(?))>0 OR instr(activity_fold(details),activity_fold(?))>0)');values.extend([text,text])
 return (' WHERE '+' AND '.join(clauses) if clauses else ''),values

def report(args,owner):
 where,values=bounds(args)
 page=int(args.get('page','1'));size=int(args.get('perPage','50'))
 if not 1<=page<=1000000 or size not in {25,50,100,200}:raise ValueError('Некорректная страница')
 with crm_store.connect() as c:
  c.create_function('activity_fold',1,lambda value:str(value or '').casefold().replace('ё','е'))
  total=c.execute('SELECT count(*) FROM portal_activity'+where,values).fetchone()[0]
  pages=max(1,(total+size-1)//size);page=min(page,pages)
  rows=c.execute('SELECT id,created_at,actor,kind,section,description,details,status,source FROM portal_activity'+where+' ORDER BY created_at DESC,id DESC LIMIT ? OFFSET ?',values+[size,(page-1)*size]).fetchall()
  summary=c.execute("SELECT actor,count(*),max(created_at),sum(kind='login'),sum(kind='visit'),sum(kind='search'),sum(kind='action' AND status<400),sum(status>=400),sum(kind='view') FROM portal_activity"+where+' GROUP BY actor ORDER BY max(created_at) DESC',values).fetchall()
  names={r[0] for r in c.execute('SELECT DISTINCT actor FROM portal_activity')}|{owner}
  for table in ['accounts','warehouse_accounts']:names.update(r[0] for r in c.execute('SELECT display_name FROM '+table))
  started=c.execute("SELECT value FROM portal_activity_meta WHERE key='started'").fetchone()[0]
  company_views_started=c.execute("SELECT value FROM portal_activity_meta WHERE key='company_views_started'").fetchone()[0]
 requested=args.get('user','')
 present={row[0] for row in summary}
 summary.extend((name,0,None,0,0,0,0,0,0) for name in sorted(names) if name not in present and (not requested or name==requested))
 return dict(events=[dict(id=r[0],createdAt=r[1],actor=r[2],kind=r[3],section=r[4],description=r[5],details=json.loads(r[6]),status=r[7],source=r[8]) for r in rows],summary=[dict(actor=r[0],total=r[1],lastActive=r[2],logins=r[3],visits=r[4],searches=r[5],actions=r[6],errors=r[7],views=r[8]) for r in summary],users=sorted(names),kinds=KINDS,sections=LABELS,total=total,page=page,perPage=size,totalPages=pages,startedAt=int(started),companyViewsStartedAt=int(company_views_started))

def register(app,root,owner):
 @app.get('/activity.js')
 def activity_script():return send_from_directory(root/'app','activity.js')
 @app.post('/api/activity/sales-news-open')
 def sales_news_open_event():
  if g.user['role']!='manager' or not section_access.has(g.user,'news'):return jsonify(error='Нет доступа'),403
  if request.content_length is None or request.content_length>1000:return jsonify(error='Некорректное событие'),400
  body=request.get_json(silent=True)
  if not isinstance(body,dict) or set(body)!={'id'} or not isinstance(body['id'],str) or not re.fullmatch(r'[0-9a-f]{24}',body['id']):return jsonify(error='Некорректная новость'),400
  result=sales_news_open(g.user['login'],body['id'])
  if result is None:return jsonify(error='Новость недоступна'),404
  return jsonify(ok=True,firstOpen=result)
 @app.post('/api/activity')
 def client_activity():
  if request.content_length is None or request.content_length>4000:return jsonify(error='Слишком большой запрос'),400
  body=request.get_json(silent=True)
  if not isinstance(body,dict) or set(body)-{'kind','path','label','value','recordId'} or not isinstance(body.get('kind'),str) or body.get('kind') not in {'search','interaction','filter','visit','view'}:return jsonify(error='Некорректное событие'),400
  path=body.get('path');label=body.get('label','');value=body.get('value','')
  if not all(isinstance(v,str) for v in [path,label,value]) or len(path)>250 or '?' in path or '#' in path or not path.startswith('/') or '//' in path or path.startswith(('/login','/admin','/api/')):return jsonify(error='Некорректная страница'),400
  path=section_access.canonical(path)
  if not section_access.allowed_path(g.user,path):return jsonify(error='Нет доступа'),403
  area=section(path)
  if area=='portal' and path not in {'/','/index.html'}:return jsonify(error='Неизвестная страница'),400
  if len(label)>120 or len(value)>300:return jsonify(error='Слишком длинное событие'),400
  if any(word in (label+' '+path).casefold() for word in ['password','пароль','token','csrf','secret']):return jsonify(error='Недопустимое поле'),400
  # Bound accidental UI floods; event identity always comes from the authenticated session.
  with crm_store.connect() as c:
   if c.execute('SELECT count(*) FROM portal_activity WHERE actor=? AND source=? AND created_at>?',(g.user['login'],'interface',now()-60000)).fetchone()[0]>=120:return jsonify(error='Слишком много событий'),429
  kind=body['kind']
  if kind=='view':
   # Explicit display events only. Company names come from the current database, not the browser.
   if path not in {'/companies','/companies/index.html'} or label not in COMPANY_VIEWS or value:return jsonify(error='Некорректный просмотр'),400
   detail={'path':'/companies','label':label}
   if label=='company-table':
    if 'recordId' in body:return jsonify(error='Некорректный просмотр'),400
   else:
    rid=body.get('recordId')
    if not isinstance(rid,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,120}',rid):return jsonify(error='Некорректная компания'),400
    with crm_store.connect() as c:row=c.execute('SELECT data FROM records WHERE id=?',(rid,)).fetchone()
    if not row:return jsonify(error='Компания недоступна'),404
    data=json.loads(row[0])
    from workspace_store import setting
    visible=setting('visibleIds',None)
    if data.get('hiddenReason') or visible is not None and rid not in visible:return jsonify(error='Компания недоступна'),404
    detail.update(recordId=rid,objectLabel=clean(data.get('name'),250))
   record(g.user['login'],'view','companies',COMPANY_VIEWS[label],detail,dedupe=True,source='interface')
  else:
   if 'recordId' in body:return jsonify(error='Некорректное событие'),400
   description=(('Возврат в раздел: '+LABELS.get(area,area)) if kind=='visit' and label=='Возврат в раздел' else LABELS.get(area,area) if kind=='visit' else 'Поиск: '+value if kind=='search' else 'Фильтр: '+label if kind=='filter' else 'Нажатие: '+label)
   record(g.user['login'],kind,area,description,{'path':path,'label':label,'value':value if kind in {'search','filter'} else ''},dedupe=True,source='interface')
  return jsonify(ok=True)
 @app.get('/api/admin/activity')
 def activity_report():
  if g.user['role']!='admin':return jsonify(error='Доступно только администратору'),403
  try:return jsonify(report(request.args,owner))
  except (ValueError,OverflowError):return jsonify(error='Проверьте фильтры и период'),400
 app.after_request(track)
