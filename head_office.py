"""Internal head-office queue. A request keeps a complete saved client snapshot."""
import json,sqlite3,re
import crm_store

def init():
 with crm_store.connect() as c:
  c.execute('CREATE TABLE IF NOT EXISTS head_office_requests(id INTEGER PRIMARY KEY, record_id TEXT NOT NULL, snapshot TEXT NOT NULL, history TEXT NOT NULL, comment TEXT NOT NULL, created_by TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, status TEXT NOT NULL DEFAULT \'Новый\', request_key TEXT NOT NULL UNIQUE)')
  c.execute('CREATE TABLE IF NOT EXISTS head_office_actions(id INTEGER PRIMARY KEY, request_id INTEGER NOT NULL, actor TEXT NOT NULL, changed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, previous_status TEXT NOT NULL, status TEXT NOT NULL)')
  c.execute('CREATE INDEX IF NOT EXISTS head_office_actions_request ON head_office_actions(request_id,id)')
  c.executescript("""
  CREATE TABLE IF NOT EXISTS head_office_resolutions(
   id INTEGER PRIMARY KEY,record_id TEXT NOT NULL,through_request INTEGER NOT NULL,decision TEXT NOT NULL CHECK(decision IN ('assign','other_branch')),
   manager TEXT NOT NULL,previous_manager TEXT NOT NULL,previous_version INTEGER NOT NULL,actor TEXT NOT NULL,
   created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,decision_key TEXT NOT NULL UNIQUE,trash_id INTEGER
  );
  CREATE INDEX IF NOT EXISTS head_office_resolution_record ON head_office_resolutions(record_id,through_request);
  """)
def actions(c,id):
 return [{'id':a,'actor':actor,'changedAt':date,'before':before,'status':status} for a,actor,date,before,status in c.execute('SELECT id,actor,changed_at,previous_status,status FROM head_office_actions WHERE request_id=? ORDER BY id',(id,))]
def unpack(row,request_history=None):
 id,record_id,snapshot,history,comment,author,date,status,key=row
 return {'id':id,'recordId':record_id,'client':json.loads(snapshot),'history':json.loads(history),'comment':comment,'createdBy':author,'createdAt':date,'status':status,'requestHistory':request_history or []}
def rows():
 with crm_store.connect() as c:
  c.execute('BEGIN')
  all_rows=c.execute('SELECT * FROM head_office_requests ORDER BY id DESC').fetchall()
  resolutions={}
  for rid,through,decision,manager,prev,actor,stamp,restored_at in c.execute("""SELECT z.record_id,z.through_request,z.decision,z.manager,z.previous_manager,z.actor,z.created_at,t.restored_at
      FROM head_office_resolutions z LEFT JOIN client_trash t ON t.id=z.trash_id ORDER BY z.id"""):
   resolutions.setdefault(rid,[]).append((through,dict(decision=decision,manager=manager,previousManager=prev,actor=actor,createdAt=stamp,restoredAt=restored_at)))
  current={rid:dict(id=rid,version=v,manager=d.get('manager',''),status=d.get('status',''),latestRequestId=None) for rid,raw,v in c.execute('SELECT id,data,version FROM records WHERE id IN (SELECT DISTINCT record_id FROM head_office_requests)') for d in [json.loads(raw)]}
  result=[]
  for row in all_rows:
   resolved=next((x for through,x in resolutions.get(row[1],[]) if row[0]<=through),None)
   client=current.get(row[1])
   if not resolved and client and client['latestRequestId'] is None:client['latestRequestId']=row[0]
   result.append(dict(unpack(row,actions(c,row[0])),active=resolved is None,resolution=resolved,currentRecord=client))
  return result

def _history(c,record_id):
 return [dict(id=id,recordId=rid,changedAt=stamp,changes=json.loads(changes),actor=actor) for id,rid,stamp,changes,actor in c.execute('SELECT id,record_id,changed_at,changes,actor FROM history WHERE record_id=? ORDER BY id',(record_id,))]

def _result(c,key):
 return c.execute('SELECT record_id,through_request,decision,manager,previous_version,actor FROM head_office_resolutions WHERE decision_key=?',(key,)).fetchone()

def resolve(id,body,actor):
 """Owner decision closes every unresolved request through the selected latest request, atomically."""
 if not isinstance(body,dict) or set(body)-{'decision','manager','version','decisionKey','confirm'} or body.get('confirm') is not True:
  return 400,{'error':'Подтвердите решение'}
 decision=body.get('decision');manager=body.get('manager','');key=body.get('decisionKey');version=body.get('version')
 if decision not in ('assign','other_branch') or (decision=='assign' and manager not in crm_store.MANAGERS) or (decision=='other_branch' and manager not in ('',None)) or type(version) is not int or version<1 or not isinstance(key,str) or not re.fullmatch(r'[A-Za-z0-9_-]{16,100}',key):
  return 400,{'error':'Выберите ответственного или другой филиал, подтвердите решение'}
 manager=manager if decision=='assign' else ''
 with crm_store.connect() as c:
  c.execute('BEGIN IMMEDIATE')
  request=c.execute('SELECT record_id FROM head_office_requests WHERE id=?',(id,)).fetchone()
  if not request:return 404,{'error':'Запрос не найден'}
  rid=request[0]
  prior=_result(c,key)
  if prior:
   if prior==(rid,id,decision,manager,version,actor):return 200,{'ok':True,'repeated':True}
   return 409,{'error':'Ключ решения уже использован'}
  if c.execute('SELECT 1 FROM head_office_resolutions WHERE record_id=? AND through_request>=?',(rid,id)).fetchone():
   return 409,{'error':'Запрос уже закрыт, обновите список'}
  latest=c.execute('SELECT max(id) FROM head_office_requests WHERE record_id=?',(rid,)).fetchone()[0]
  if latest!=id:return 409,{'error':'Появился новый запрос по компании, обновите список'}
  row=c.execute('SELECT data,version FROM records WHERE id=?',(rid,)).fetchone()
  if not row:return 409,{'error':'Компания недоступна, обновите список'}
  raw,current_version=row
  if version!=current_version:return 409,{'error':'Компания изменилась, проверьте ответственного ещё раз'}
  record=json.loads(raw);previous=record.get('manager','') or ''
  if record.get('officeId')!=rid:return 409,{'error':'Внутренний ID записи не совпадает. Решение не внесено.'}
  trash_id=None
  if decision=='assign':
   changes={}
   if manager!=previous:changes['manager']=manager
   if record.get('status')==crm_store.HEAD_OFFICE_STATUS:changes['status']='В работе'
   record.update(changes)
   c.execute('UPDATE records SET data=?,version=version+1 WHERE id=?',(json.dumps(record,ensure_ascii=False),rid))
   c.execute('INSERT INTO history(record_id,changes,actor) VALUES(?,?,?)',(rid,json.dumps(dict(changes,headOfficeDecision='Ответственный подтверждён' if manager==previous else 'Ответственный назначен',previousManager=previous),ensure_ascii=False),actor))
  else:
   # Preserve the original raw record and a full history snapshot; leave history rows intact too.
   trash_id=c.execute('INSERT INTO client_trash(record_id,data,version,history,deleted_by,reason) VALUES(?,?,?,?,?,?)',(rid,raw,version,json.dumps(_history(c,rid),ensure_ascii=False),actor,'Работает другой филиал')).lastrowid
   c.execute('DELETE FROM records WHERE id=?',(rid,))
  c.execute('INSERT INTO head_office_resolutions(record_id,through_request,decision,manager,previous_manager,previous_version,actor,decision_key,trash_id) VALUES(?,?,?,?,?,?,?,?,?)',(rid,id,decision,manager,previous,version,actor,key,trash_id))
  return 200,{'ok':True,'repeated':False}

def trash_rows():
 with crm_store.connect() as c:
  return [dict(id=rid,name=json.loads(raw).get('name',''),manager=json.loads(raw).get('manager',''),version=v,deletedAt=stamp,deletedBy=actor,reason=reason) for rid,raw,v,stamp,actor,reason in c.execute('SELECT record_id,data,version,deleted_at,deleted_by,reason FROM client_trash WHERE restored_at IS NULL ORDER BY id DESC')]

def restore(record_id,body,actor):
 if not isinstance(body,dict) or set(body)!={'confirm','version'} or body['confirm'] is not True or type(body['version']) is not int:
  return 400,{'error':'Подтвердите восстановление'}
 with crm_store.connect() as c:
  c.execute('BEGIN IMMEDIATE')
  row=c.execute('SELECT id,data,version,restored_at FROM client_trash WHERE record_id=? ORDER BY id DESC LIMIT 1',(record_id,)).fetchone()
  if not row:return 404,{'error':'Компания не найдена в корзине'}
  trash_id,raw,version,restored=row
  if body['version']!=version:return 409,{'error':'Запись в корзине изменилась, обновите список'}
  if restored:return 200,{'ok':True,'repeated':True}
  if c.execute('SELECT 1 FROM records WHERE id=?',(record_id,)).fetchone():return 409,{'error':'Этот ID уже занят. Данные не перезаписаны.'}
  record=json.loads(raw)
  if record.get('officeId')!=record_id:return 409,{'error':'Внутренний ID не совпадает. Восстановление отменено.'}
  c.execute('UPDATE client_trash SET restored_at=CURRENT_TIMESTAMP,restored_by=? WHERE id=?',(actor,trash_id))
  c.execute('INSERT INTO records(id,data,version) VALUES(?,?,?)',(record_id,raw,version+1))
  c.execute('INSERT INTO history(record_id,changes,actor) VALUES(?,?,?)',(record_id,json.dumps({'headOfficeDecision':'Восстановлено из корзины; требуется подтверждение ответственного'},ensure_ascii=False),actor))
  c.execute('INSERT INTO head_office_requests(record_id,snapshot,history,comment,created_by,request_key) VALUES(?,?,?,?,?,?)',(record_id,json.dumps(dict(record,version=version+1),ensure_ascii=False),json.dumps(_history(c,record_id),ensure_ascii=False),'Восстановлено из корзины. Требуется повторно подтвердить или назначить ответственного.',actor,'restore-trash-'+str(trash_id)))
  return 200,{'ok':True,'repeated':False}

def complete(id,actor):
 with crm_store.connect() as c:
  c.execute('BEGIN IMMEDIATE')
  row=c.execute('SELECT * FROM head_office_requests WHERE id=?',(id,)).fetchone()
  if not row:return 404,{'error':'Запрос не найден'}
  if c.execute('SELECT 1 FROM head_office_resolutions WHERE record_id=? AND through_request>=?',(row[1],id)).fetchone():return 409,{'error':'Запрос уже закрыт решением руководителя'}
  repeated=row[7]=='Отработано'
  if row[7]!='Отработано':
   c.execute('UPDATE head_office_requests SET status=? WHERE id=?',('Отработано',id))
   c.execute('INSERT INTO head_office_actions(request_id,actor,previous_status,status) VALUES(?,?,?,?)',(id,actor,row[7],'Отработано'))
  return 200,dict(unpack(c.execute('SELECT * FROM head_office_requests WHERE id=?',(id,)).fetchone(),actions(c,id)),repeated=repeated)
def create(body,actor):
 if not isinstance(body,dict):return 400,{'error':'Некорректный запрос'}
 record_id=body.get('recordId');comment=body.get('comment','');key=body.get('requestKey')
 if not isinstance(record_id,str) or not isinstance(comment,str) or len(comment)>10000 or not isinstance(key,str) or not 16<=len(key)<=100:return 400,{'error':'Проверьте клиента и комментарий'}
 with crm_store.connect() as c:
  c.execute('BEGIN IMMEDIATE')
  prior=c.execute('SELECT * FROM head_office_requests WHERE request_key=?',(key,)).fetchone()
  if prior:
   if prior[5]!=actor or prior[1]!=record_id:return 409,{'error':'Повторите создание запроса'}
   result=unpack(prior,actions(c,prior[0]))
   current=c.execute('SELECT data,version FROM records WHERE id=?',(record_id,)).fetchone()
   result['record']=crm_store.company_view(dict(json.loads(current[0]),version=current[1]),record_id,crm_store.hq_transmissions(c)) if current else None
   return 200,result
  row=c.execute('SELECT data,version FROM records WHERE id=?',(record_id,)).fetchone()
  if not row:return 404,{'error':'Клиент не найден'}
  record=dict(json.loads(row[0]),version=row[1])
  if record.get('status')!=crm_store.HEAD_OFFICE_STATUS:
   changes={'status':crm_store.HEAD_OFFICE_STATUS}
   record.update(changes)
   # Store the status with the request in one transaction. A failed insert rolls
   # both changes back; a retried request above never resets a newer status.
   saved={key:value for key,value in record.items() if key!='version'}
   c.execute('UPDATE records SET data=?,version=version+1 WHERE id=?',(json.dumps(saved,ensure_ascii=False),record_id))
   c.execute('INSERT INTO history(record_id,changes,actor) VALUES(?,?,?)',(record_id,json.dumps(changes,ensure_ascii=False),actor))
   record['version']+=1
  history=[{'id':id,'recordId':rid,'changedAt':date,'changes':json.loads(changes),'actor':author} for id,rid,date,changes,author in c.execute('SELECT id,record_id,changed_at,changes,actor FROM history WHERE record_id=? ORDER BY id',(record_id,))]
  cur=c.execute('INSERT INTO head_office_requests(record_id,snapshot,history,comment,created_by,request_key) VALUES(?,?,?,?,?,?)',(record_id,json.dumps(record,ensure_ascii=False),json.dumps(history,ensure_ascii=False),comment,actor,key))
  result=unpack(c.execute('SELECT * FROM head_office_requests WHERE id=?',(cur.lastrowid,)).fetchone())
  result['record']=crm_store.company_view(record,record_id,crm_store.hq_transmissions(c))
 return 201,result
def export_snapshot(ids):
 requests={r['id']:r for r in rows()}
 if any(id not in requests for id in ids):raise KeyError()
 clients=[];history=[]
 for id in ids:
  r=requests[id];client=dict(r['client']);client.update(sourceOfficeId=r['recordId'],officeId='request-'+str(id),requestNumber=id,requestComment=r['comment'],requestAuthor=r['createdBy'],requestCreatedAt=r['createdAt'],requestStatus=r['status'],requestResolution={'assign':'Ответственный подтверждён / назначен','other_branch':'Работает другой филиал'}.get((r.get('resolution') or {}).get('decision'),''),requestResolutionManager=(r.get('resolution') or {}).get('manager',''),requestResolutionActor=(r.get('resolution') or {}).get('actor',''),requestResolutionAt=(r.get('resolution') or {}).get('createdAt',''));clients.append(client)
  history.extend(dict(h,recordId=client['officeId']) for h in r['history'])
  history.extend({'recordId':client['officeId'],'changedAt':h['changedAt'],'actor':h['actor'],'changes':{'requestStatus':h['status'],'previousRequestStatus':h['before']}} for h in r['requestHistory'])
 return clients,history
