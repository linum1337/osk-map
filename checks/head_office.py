import os,sys,tempfile,base64,json,io,zipfile,sqlite3,xml.etree.ElementTree as E
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as tmp:
 os.environ.update(DATA_DIR=tmp,APP_USER='admin',APP_PASSWORD='hq-test-admin-password-123')
 import server,crm_store,manage_users,head_office
 with crm_store.connect() as db:db.execute('DELETE FROM accounts')
 manage_users.import_users([{'login':'Андрей Логинов','manager':crm_store.MANAGERS[0],'password':'hq-test-manager-password-123'}])
 def auth(name,password):return {'Authorization':'Basic '+base64.b64encode(f'{name}:{password}'.encode()).decode(),'X-Requested-With':'OSK-Map'}
 admin=auth('admin',os.environ['APP_PASSWORD']);manager=auth('Андрей Логинов','hq-test-manager-password-123');c=server.app.test_client()
 record={'officeId':'office-99999991','name':'Клиент <проверка>','city':'Тест','manager':crm_store.MANAGERS[0],'notes':'сохранено менеджером','officePhone':'00123','crmMatches':[{'id':'crm-test','email':'test@example.invalid'}],'unknown':{'all':'данные'}}
 with crm_store.connect() as db:db.execute('INSERT INTO records(id,data,version) VALUES(?,?,1)',(record['officeId'],json.dumps(record)))
 assert c.patch('/api/records/'+record['officeId'],headers=manager,json={'version':1,'changes':{'notes':'Новая заметка'}}).status_code==200
 body={'recordId':record['officeId'],'comment':'Просьба согласовать условия','requestKey':'test-request-key-123456789','createdBy':'подмена','client':{'name':'подмена'}}
 assert c.post('/api/head-office-requests',json=body).status_code==401
 assert c.post('/api/head-office-requests',headers={k:v for k,v in manager.items() if k!='X-Requested-With'},json=body).status_code==403
 res=c.post('/api/head-office-requests',headers=manager,json=body);assert res.status_code==201,res.data
 row=res.json;assert row['createdBy']=='Андрей Логинов';assert row['client']['name']==record['name'];assert row['client']['unknown']==record['unknown'];assert row['client']['notes']=='Новая заметка';assert row['client']['version']==3;assert row['client']['status']==crm_store.HEAD_OFFICE_STATUS;assert row['record']['version']==3;assert row['record']['status']==crm_store.HEAD_OFFICE_STATUS;assert row['history'][-1]['changes']=={'status':crm_store.HEAD_OFFICE_STATUS};assert row['history'][-1]['actor']=='Андрей Логинов'
 assert c.post('/api/head-office-requests',headers=manager,json=body).json['id']==row['id'];assert len(head_office.rows())==1
 assert c.post('/api/head-office-requests',headers=admin,json=body).status_code==409
 assert c.patch('/api/records/'+record['officeId'],headers=manager,json={'version':3,'changes':{'notes':'После запроса','status':'Завершён'}}).status_code==200
 assert head_office.rows()[0]['client']['notes']=='Новая заметка'
 # A retry returns the current record without resetting a later manager decision.
 retry=c.post('/api/head-office-requests',headers=manager,json=body)
 assert retry.json['record']['status']=='Завершён' and retry.json['record']['version']==4
 assert len(head_office.rows())==1
 with crm_store.connect() as db:
  baseline=db.execute('SELECT data,version FROM records WHERE id=?',(record['officeId'],)).fetchone()
  history_count=db.execute('SELECT COUNT(*) FROM history WHERE record_id=?',(record['officeId'],)).fetchone()[0]
  db.execute("CREATE TRIGGER fail_hq BEFORE INSERT ON head_office_requests BEGIN SELECT RAISE(ABORT,'test failure'); END")
 try:head_office.create({**body,'requestKey':'rollback-request-key-123456'},'Андрей Логинов')
 except sqlite3.IntegrityError:pass
 else:raise AssertionError('Expected request failure')
 with crm_store.connect() as db:
  assert db.execute('SELECT data,version FROM records WHERE id=?',(record['officeId'],)).fetchone()==baseline
  assert db.execute('SELECT COUNT(*) FROM history WHERE record_id=?',(record['officeId'],)).fetchone()[0]==history_count
  db.execute('DROP TRIGGER fail_hq')

 assert c.get('/requests/',headers=manager).status_code==200
 assert c.post('/api/export/requests/xlsx',headers=manager,json={'ids':[row['id']]}).status_code==403
 res=c.post('/api/export/requests/xlsx',headers=admin,json={'ids':[row['id']]});assert res.status_code==200
 with zipfile.ZipFile(io.BytesIO(res.data)) as z:
  ns={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'};root=E.fromstring(z.read('xl/worksheets/sheet1.xml'));rows=[[cell.find('s:is/s:t',ns).text or '' for cell in r.findall('s:c',ns)] for r in root.findall('s:sheetData/s:row',ns)];data=dict(zip(rows[0],rows[1]));assert data['Комментарий для головного офиса']==body['comment'];assert data['Заметки']=='Новая заметка';assert data['Автор запроса']=='Андрей Логинов'
 assert c.post('/api/head-office-requests',headers=manager,json={'recordId':'office-missing','requestKey':'missing-request-1234567'}).status_code==404
 assert crm_store.HEAD_OFFICE_STATUS in crm_store.STATUSES
 # Completion belongs only to the configured owner, even if a manager can administer the portal.
 import section_access
 path='/api/head-office-requests/'+str(row['id'])+'/complete'
 assert c.post(path,json={}).status_code==401
 assert c.post(path,headers=manager,json={}).status_code==403
 with crm_store.connect() as db:db.execute('INSERT OR REPLACE INTO user_section_access VALUES(?,?)',('андрей логинов',json.dumps({'administration':True})))
 assert c.post(path,headers=manager,json={}).status_code==403
 assert not c.get('/api/head-office-requests',headers=manager).json[0]['canComplete']
 assert c.get('/api/head-office-requests',headers=admin).json[0]['canComplete']
 assert c.post(path,headers={k:v for k,v in admin.items() if k!='X-Requested-With'},json={}).status_code==403
 assert c.post(path,headers={**admin,'Origin':'https://evil.invalid'},json={}).status_code==403
 with crm_store.connect() as db:unchanged_client=db.execute('SELECT data,version FROM records WHERE id=?',(record['officeId'],)).fetchone()
 with crm_store.connect() as db:db.execute("CREATE TRIGGER fail_completion BEFORE INSERT ON head_office_actions BEGIN SELECT RAISE(ABORT,'test failure'); END")
 try:head_office.complete(row['id'],'admin')
 except sqlite3.IntegrityError:pass
 else:raise AssertionError('Expected completion failure')
 assert head_office.rows()[0]['status']=='Новый' and not head_office.rows()[0]['requestHistory']
 with crm_store.connect() as db:db.execute('DROP TRIGGER fail_completion')
 done=c.post(path,headers=admin,json={});assert done.status_code==200,done.data
 assert done.json['status']=='Отработано' and done.json['client']==row['client'] and done.json['history']==row['history']
 assert len(done.json['requestHistory'])==1 and done.json['requestHistory'][0]['actor']=='admin' and done.json['requestHistory'][0]['before']=='Новый'
 assert c.post(path,headers=admin,json={}).json['requestHistory']==done.json['requestHistory']
 with crm_store.connect() as db:assert db.execute('SELECT data,version FROM records WHERE id=?',(record['officeId'],)).fetchone()==unchanged_client
 exported,history=head_office.export_snapshot([row['id']]);assert exported[0]['requestStatus']=='Отработано' and history[-1]['changes']['requestStatus']=='Отработано'
 assert c.post('/api/head-office-requests/999999999/complete',headers=admin,json={}).status_code==404
 assert c.get('/api/head-office-requests',headers=manager).json[0]['status']=='Отработано'
 print('PASS owner-only completion, persisted status/actor/time/history, duplicate-click idempotency, unchanged client/snapshot, export and CSRF')
 print('PASS: automatic persisted client status, immediate response, later status preserved on retry, atomic rollback, saved full client/history snapshot, server-side authorship, idempotency, persistent request table, frozen snapshot, admin-only full Excel, CSRF')
