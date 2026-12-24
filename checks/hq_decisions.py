"""Owner-only explicit decisions, legacy history, exact rollback, restorable branch trash and import block."""
import os,sys,tempfile,base64,json,io,sqlite3
from pathlib import Path
from unittest.mock import patch
from openpyxl import load_workbook
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as tmp:
 os.environ.update(DATA_DIR=tmp,APP_USER='admin',APP_PASSWORD='hq-decisions-test-password')
 import server,crm_store,head_office,bitrix_import,admin_store
 c=server.app.test_client();auth=lambda login:{'Authorization':'Basic '+base64.b64encode((login+':hq-decisions-test-password').encode()).decode(),'X-Requested-With':'OSK-Map'}
 admin=auth('admin');reader=auth('Reader');M=crm_store.MANAGERS
 assert c.post('/api/admin/accounts',headers=admin,json={'login':'Reader','role':'manager','password':'hq-decisions-test-password'}).status_code==201
 u=next(u for u in admin_store.users('admin') if u['login']=='Reader')
 assert c.post('/api/admin/accounts/change',headers=admin,json={'login':'Reader','version':u['version'],'action':'permissions','permissions':{**u['permissions'],'administration':True,'exports':True}}).status_code==200
 ids=['office-91','office-92','office-93','office-2000004']
 rows=[dict(officeId=id,name='Same name' if i in (0,1) else 'Fixture '+str(i),manager=M[0],status=['Не обработан','В работе',crm_store.HEAD_OFFICE_STATUS,'В работе'][i],notes='Preserve '+str(i),services=['Кабель'],crmMatches=[{'id':str(i+1),'owner':M[0]}] if i!=3 else []) for i,id in enumerate(ids)]
 with crm_store.connect() as db:
  for i,r in enumerate(rows):
   db.execute('INSERT INTO records VALUES(?,?,1)',(r['officeId'],json.dumps(r,ensure_ascii=False)))
   db.execute('INSERT INTO history(record_id,changes,actor) VALUES(?,?,?)',(r['officeId'],json.dumps({'notes':r['notes']}),'Reader'))
   db.execute('INSERT INTO head_office_requests(record_id,snapshot,history,comment,created_by,status,request_key) VALUES(?,?,?,?,?,?,?)',(r['officeId'],json.dumps(r),'[]','','Reader','Отработано' if i==0 else 'Новый','legacy-request-key-'+str(i)))
 def requests(headers=admin):return c.get('/api/head-office-requests',headers=headers).json
 def find(id,headers=admin):return next(r for r in requests(headers) if r['id']==id)
 def companies():return {r['officeId']:r for r in c.get('/api/records',headers=admin).json}
 def decide(id,decision,manager=M[0],version=1,key=None,confirm=True,headers=admin):
  body=dict(decision=decision,version=version,decisionKey=key or 'decision-key-fixture-'+str(id),confirm=confirm)
  if decision=='assign':body['manager']=manager
  return c.post(f'/api/head-office-requests/{id}/resolve',headers=headers,json=body)
 def trash(headers=admin):return c.get('/api/admin/client-trash',headers=headers)
 def restore(id,version=1,confirm=True,headers=admin):return c.post(f'/api/admin/client-trash/{id}/restore',headers=headers,json=dict(version=version,confirm=confirm))
 def export(ids,working=False):
  r=c.post('/api/export/table/xlsx',headers=admin,json={'ids':ids,'working':working});assert r.status_code==200,r.data[:150]
  wb=load_workbook(io.BytesIO(r.data));return list(wb.active.values)
 assert len(requests())==4 and all(r['active'] for r in requests())
 assert find(1)['status']=='Отработано' and find(1)['active'] and find(1)['canResolve']
 assert all(not r['canResolve'] for r in requests(reader))
 assert trash(reader).status_code==403 and restore(ids[1],headers=reader).status_code==403
 assert decide(1,'assign',headers=reader).status_code==403
 assert decide(1,'assign',headers={'Authorization':admin['Authorization']}).status_code==403
 assert decide(1,'assign',headers=dict(admin,Origin='https://invalid.example')).status_code==403
 assert decide(1,'assign',confirm=False).status_code==400 and decide(1,'assign',manager='Other').status_code==400
 assert decide(1,'assign',version=2).status_code==409
 assert decide(99999,'assign').status_code==404
 # Multiple active requests: the older request alone cannot approve a newer unseen request.
 with crm_store.connect() as db:
  db.execute('INSERT INTO head_office_requests(record_id,snapshot,history,comment,created_by,request_key) VALUES(?,?,?,?,?,?)',(ids[0],json.dumps(rows[0]),'[]','','Reader','legacy-second-request-key'))
 assert find(1)['active'] and not find(1)['canResolve'] and find(5)['canResolve']
 assert decide(1,'assign').status_code==409
 assert decide(5,'assign',M[1]).status_code==200
 assert decide(5,'assign',M[1]).json['repeated'] is True
 assert decide(5,'assign',M[2]).status_code==409
 assert not find(1)['active'] and not find(5)['active']
 assert find(1)['resolution']['previousManager']==M[0] and find(1)['resolution']['manager']==M[1] and find(1)['resolution']['actor']=='admin'
 assert companies()[ids[0]]['manager']==M[1] and companies()[ids[0]]['statusForDisplay']=='Не обработан' and not companies()[ids[0]]['headOfficeTransmitted']
 assert len(export(ids,True))==2
 assert companies()[ids[0]]['managerConfirmedByHeadOffice']
 assert c.patch('/api/records/'+ids[0],headers=reader,json={'version':2,'changes':{'manager':M[2]}}).status_code==403
 crm_report=dict(format='osk-bitrix-company-import-v1',mode='responsibles-only',date='2026-12-24',sourceFile='manager-sync.xlsx',sheet='Companies',companies=[dict(crmId='1',name=rows[0]['name'],owner=M[2],row=2),dict(crmId='3',name=rows[2]['name'],owner=M[3],row=3)])
 imported=bitrix_import.run(crm_report,crm_store.DB,server.ROOT/'app',True)
 assert imported['reviewCount']==1
 assert companies()[ids[0]]['manager']==M[1] and companies()[ids[0]]['crmMatches'][0]['owner']==M[2]
 assert companies()[ids[2]]['manager']==M[3]
 # Preserve the owner decision even when CRM matches and diverges again, without losing history.
 crm_report.update(date='2026-12-25',sourceFile='matching-sync.xlsx',companies=[dict(crmId='1',name=rows[0]['name'],owner=M[1],row=2)])
 bitrix_import.run(crm_report,crm_store.DB,server.ROOT/'app',True)
 crm_report.update(date='2026-12-26',sourceFile='full-sync.xlsx',companies=[dict(crmId='1',name=rows[0]['name'],owner=M[2],row=2,raw={},location={'city':'Город не указан'},url='')]);crm_report.pop('mode')
 bitrix_import.run(crm_report,crm_store.DB,server.ROOT/'app',True)
 assert companies()[ids[0]]['manager']==M[1] and companies()[ids[0]]['crmMatches'][0]['owner']==M[2]
 assert find(1)['resolution']['manager']==M[1]
 # Failure after removing record rolls back both trash and decision.
 with crm_store.connect() as db:
  original=db.execute('SELECT data,version FROM records WHERE id=?',(ids[1],)).fetchone()
  original_history=db.execute('SELECT * FROM history WHERE record_id=?',(ids[1],)).fetchall()
  db.execute("CREATE TRIGGER test_fail_decision BEFORE INSERT ON head_office_resolutions BEGIN SELECT RAISE(ABORT,'test failure'); END")
 try:head_office.resolve(2,dict(decision='other_branch',version=1,decisionKey='rollback-decision-key',confirm=True),'admin')
 except sqlite3.IntegrityError:pass
 else:raise AssertionError('Expected rollback')
 with crm_store.connect() as db:
  assert db.execute('SELECT data,version FROM records WHERE id=?',(ids[1],)).fetchone()==original
  assert db.execute('SELECT * FROM history WHERE record_id=?',(ids[1],)).fetchall()==original_history
  assert db.execute('SELECT count(*) FROM client_trash').fetchone()[0]==0
  db.execute('DROP TRIGGER test_fail_decision')
 assert decide(2,'other_branch').status_code==200 and decide(2,'other_branch').json['repeated']
 assert ids[1] not in companies() and ids[0] in companies() and not find(2)['active']
 assert trash().json['items'][0]['id']==ids[1]
 assert c.patch('/api/records/'+ids[1],headers=reader,json={'version':1,'changes':{'notes':'fail'}}).status_code==404
 assert c.post('/api/export/table/xlsx',headers=admin,json={'ids':[ids[1]]}).status_code==400
 assert c.post('/api/export/table/xlsx',headers=admin,json={'ids':[ids[1]],'working':True}).status_code==400
 assert ids[1] not in c.get('/companies/data.js',headers=admin).get_data(as_text=True)
 for path in ['/offices.csv','/companies/offices.csv','/providers.csv','/companies/providers.csv']:
  response=c.get(path,headers=admin);assert response.status_code==200 and response.get_data(as_text=True).count('Same name')==1
  assert c.get(path,headers=reader).status_code==403
 with crm_store.connect() as db:
  raw,version,history=db.execute('SELECT data,version,history FROM client_trash WHERE record_id=?',(ids[1],)).fetchone()
  assert (raw,version)==original and len(json.loads(history))==1
  assert db.execute('SELECT * FROM history WHERE record_id=?',(ids[1],)).fetchall()==original_history
  try:db.execute('INSERT INTO records VALUES(?,?,1)',(ids[1],raw))
  except sqlite3.IntegrityError:pass
  else:raise AssertionError('Exact tombstone insert was not blocked')
 # Other branch exact numeric ID even if no linked CRM field.
 assert decide(4,'other_branch').status_code==200
 # No seed re-creation.
 seed=Path(tmp)/'seed';seed.mkdir();(seed/'app').mkdir();(seed/'crm-seed.json').write_text(json.dumps([rows[1],rows[3]]))
 with patch.object(crm_store,'ROOT',seed):crm_store.init()
 assert ids[1] not in companies() and ids[3] not in companies()
 # Exact CRM link and generated record ID block a fresh and repeated import, even an allowed new ID.
 base=dict(format='osk-bitrix-company-import-v1',date='2026-12-24',sourceFile='test.xlsx',sheet='Companies')
 payload=dict(base,companies=[dict(crmId=i,name='Branch '+i,owner=M[0],row=2+j,raw={},location={},url='') for j,i in enumerate(['2','4'])])
 for mode in [None,'responsibles-only','linked-contacts-only','responsibles-and-contacts']:
  p=dict(payload,mode=mode) if mode else payload
  preview=bitrix_import.run(p,crm_store.DB,server.ROOT/'app')
  assert preview['trashBlockedCount']==2 and preview['addedRecords']==0
  applied=bitrix_import.run(p,crm_store.DB,server.ROOT/'app',True)
  assert applied['trashBlockedCount']==2 and applied['addedRecords']==0
  assert bitrix_import.run(p,crm_store.DB,server.ROOT/'app',True)['alreadyImported']
 details=dict(base,mode=bitrix_import.CLIENT_DETAILS_MODE,allowedNewIds=['2','4'],companies=[dict(crmId=i,name='Branch '+i,owner=M[0],row=2+j,companyFields={},contactFields={},url='https://test.bitrix24.ru/crm/company/details/'+i) for j,i in enumerate(['2','4'])])
 assert bitrix_import.run(details,crm_store.DB,server.ROOT/'app',True)['trashBlockedCount']==2
 assert ids[1] not in companies() and ids[3] not in companies()
 assert restore(ids[1],confirm=False).status_code==400 and restore(ids[1],version=2).status_code==409
 # Simulate a conflicting external ID insertion despite the guard: the restore must never overwrite it.
 with crm_store.connect() as db:
  db.execute('DROP TRIGGER prevent_trashed_client_insert')
  db.execute('INSERT INTO records VALUES(?,?,12)',(ids[1],json.dumps(dict(officeId=ids[1],name='Conflict'))))
 assert restore(ids[1]).status_code==409 and companies()[ids[1]]['name']=='Conflict'
 with crm_store.connect() as db:db.execute('DELETE FROM records WHERE id=?',(ids[1],))
 crm_store.init()
 # Restore failure rolls back marker and record insertion.
 with crm_store.connect() as db:db.execute("CREATE TRIGGER fail_restore_request BEFORE INSERT ON head_office_requests WHEN NEW.request_key LIKE 'restore-trash-%' BEGIN SELECT RAISE(ABORT,'test failure'); END")
 try:head_office.restore(ids[1],dict(confirm=True,version=1),'admin')
 except sqlite3.IntegrityError:pass
 else:raise AssertionError('Expected restore failure')
 assert ids[1] not in companies() and any(r['id']==ids[1] for r in trash().json['items'])
 with crm_store.connect() as db:db.execute('DROP TRIGGER fail_restore_request')
 assert restore(ids[1]).status_code==200 and restore(ids[1]).json['repeated']
 assert companies()[ids[1]]['notes']==rows[1]['notes'] and companies()[ids[1]]['version']==2 and companies()[ids[1]]['headOfficeTransmitted']
 assert find(2)['resolution']['restoredAt'] and not find(2)['active']
 restored=next(r for r in requests() if r['recordId']==ids[1] and r['active'])
 assert restored['canResolve'] and 'подтвердить или назначить' in restored['comment']
 assert len(export([ids[1]],True))==1
 assert decide(restored['id'],'assign',M[0],version=2).status_code==200
 assert len(export([ids[1]],True))==2
 assert decide(3,'assign',M[0],version=companies()[ids[2]]['version']).status_code==200 and companies()[ids[2]]['status']=='В работе'
 new=c.post('/api/head-office-requests',headers=reader,json={'recordId':ids[2],'requestKey':'new-test-request-again','comment':''})
 assert new.status_code==201 and companies()[ids[2]]['headOfficeTransmitted']
 assert len(export([ids[2]],True))==1
 print('PASS: owner-only current version/latest/request identity, legacy closed not auto approved, duplicate and rollback, assign/reopen, protected trash, exact link and ID import/seed block, restore on review and subsequent assignment, no collateral deletion')
