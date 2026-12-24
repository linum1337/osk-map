"""Exact transmission status and read-only working Excel from the same selected snapshot."""
import os,sys,tempfile,base64,json,io
from pathlib import Path
from openpyxl import load_workbook
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as tmp:
 os.environ.update(DATA_DIR=tmp,APP_USER='admin',APP_PASSWORD='hq-working-test-password')
 import server,crm_store,head_office,admin_store
 c=server.app.test_client();auth=lambda login:{'Authorization':'Basic '+base64.b64encode((login+':hq-working-test-password').encode()).decode(),'X-Requested-With':'OSK-Map'}
 admin=auth('admin');manager=auth('Reader')
 assert c.post('/api/admin/accounts',headers=admin,json={'login':'Reader','role':'manager','password':'hq-working-test-password'}).status_code==201
 ids=['office-91','office-92','office-93','office-94','office-95','office-96']
 records=[dict(officeId=id,name='Exact same name' if i in (0,5) else 'Fixture '+str(i),status=status,manager=crm_store.MANAGERS[0],notes='Preserve '+str(i),services=[]) for i,(id,status) in enumerate(zip(ids,['Не обработан','В работе','Завершён',crm_store.HEAD_OFFICE_STATUS,'В работе','Не обработан']))]
 records[0]['fieldOnlyOnExcluded']='sent-only field'
 with crm_store.connect() as db:
  for record in records:
   db.execute('INSERT INTO records VALUES(?,?,1)',(record['officeId'],json.dumps(record,ensure_ascii=False)))
   db.execute('INSERT INTO history(record_id,changes,actor) VALUES(?,?,?)',(record['officeId'],json.dumps({'notes':record['notes']}),'Reader'))
  for i,status in [(0,'Новый'),(1,'Новый'),(2,'Отработано')]:
   db.execute('INSERT INTO head_office_requests(record_id,snapshot,history,comment,created_by,status,request_key) VALUES(?,?,?,?,?,?,?)',(ids[i],json.dumps(records[i]),'[]','','Reader',status,'test-request-'+str(i)))
  before=db.execute('SELECT * FROM records ORDER BY id').fetchall();hist_before=db.execute('SELECT * FROM history ORDER BY id').fetchall();hq_before=db.execute('SELECT * FROM head_office_requests ORDER BY id').fetchall()
 def fresh():
  return {r['officeId']:r for r in c.get('/api/records',headers=manager).json}
 view=fresh()
 for i in range(4):
  assert view[ids[i]]['headOfficeTransmitted'] and view[ids[i]]['statusForDisplay']==crm_store.HEAD_OFFICE_STATUS
  assert view[ids[i]]['localStatus']==records[i]['status'] and view[ids[i]]['version']==1
 assert view[ids[2]]['headOfficeRequestStatus']=='Отработано'
 assert view[ids[3]]['headOfficeRequestNumber'] is None
 for id in ids[4:]:assert not view[id]['headOfficeTransmitted']
 endpoint='/api/export/table/xlsx'
 def export(ids,working=False,headers=admin,path=endpoint):
  return c.post(path,headers=headers,json={'ids':ids,'working':working})
 def book(response):
  assert response.status_code==200,response.data[:200]
  wb=load_workbook(io.BytesIO(response.data));return tuple(list(w.values) for w in wb.worksheets)
 full=book(export(ids));work=book(export(ids,True))
 assert full[0][0]==work[0][0] and full[1][0]==work[1][0]
 header=list(full[0][0]);assert 'fieldOnlyOnExcluded' in header
 full_rows={r[header.index('ID записи')]:dict(zip(header,r)) for r in full[0][1:]}
 for i in range(4):assert full_rows[ids[i]]['Статус']==crm_store.HEAD_OFFICE_STATUS and full_rows[ids[i]]['Локальный статус']==records[i]['status']
 assert [r[header.index('ID записи')] for r in work[0][1:]]==ids[4:]
 assert [r[1] for r in work[1][1:]]==ids[4:]
 assert len(full[1])==7
 assert len(book(export(ids[:4],True))[0])==1
 assert len(book(export([ids[-1]],True))[0])==2
 assert export(ids,True,manager).status_code==403
 user=next(u for u in admin_store.users('admin') if u['login']=='Reader')
 assert c.post('/api/admin/accounts/change',headers=admin,json={'login':'Reader','version':user['version'],'action':'permissions','permissions':{**user['permissions'],'exports':True,'administration':True}}).status_code==200
 assert export(ids,True,manager).status_code==403
 assert export(ids,False,manager).status_code==200
 assert export(ids,True,path='/api/export/table/csv').status_code==400
 assert export(ids,'yes').status_code==400
 assert export(['office-999999'],True).status_code==400
 assert export(ids,True,{'Authorization':admin['Authorization']}).status_code==403
 with crm_store.connect() as db:
  assert before==db.execute('SELECT * FROM records ORDER BY id').fetchall()
  assert hist_before==db.execute('SELECT * FROM history ORDER BY id').fetchall()
  assert hq_before==db.execute('SELECT * FROM head_office_requests ORDER BY id').fetchall()
 # A later local edit or completion does not put a transferred company back into the working file.
 upd=c.patch('/api/records/'+ids[0],headers=manager,json={'version':1,'changes':{'status':'Завершён'}})
 assert upd.status_code==200 and upd.json['localStatus']=='Завершён' and upd.json['statusForDisplay']==crm_store.HEAD_OFFICE_STATUS
 req=view[ids[1]]['headOfficeRequestNumber']
 assert c.post('/api/head-office-requests/'+str(req)+'/complete',headers=admin,json={}).status_code==200
 assert fresh()[ids[1]]['headOfficeRequestStatus']=='Отработано'
 new=c.post('/api/head-office-requests',headers=manager,json={'recordId':ids[-1],'comment':'Test','requestKey':'new-test-request-1234567'})
 assert new.status_code==201 and new.json['record']['headOfficeTransmitted']
 assert [r[header.index('ID записи')] for r in book(export(ids,True))[0][1:]]==[ids[4]]
 # Reproduce the live counts supplied by the owner from a synthetic 2583-record inventory.
 with crm_store.connect() as db:
  fixture_ids=['office-'+str(10000+i) for i in range(2583)]
  for i,id in enumerate(fixture_ids):
   status=crm_store.HEAD_OFFICE_STATUS if i<43 or 49<=i<96 else ('В работе' if 43<=i<48 else 'Не обработан')
   db.execute('INSERT INTO records VALUES(?,?,1)',(id,json.dumps(dict(officeId=id,status=status))))
   if i<49:db.execute('INSERT INTO head_office_requests(record_id,snapshot,history,comment,created_by,status,request_key) VALUES(?,?,?,?,?,?,?)',(id,'{}','[]','','Reader','Новый','count-fixture-'+str(i)))
 snapshot,_=crm_store.export_snapshot(fixture_ids,include_hq=True)
 assert sum(r['headOfficeRequestNumber'] is not None for r in snapshot)==49
 assert sum(r['headOfficeRequestNumber'] is not None and r['localStatus']!=crm_store.HEAD_OFFICE_STATUS for r in snapshot)==6
 assert sum(r['headOfficeTransmitted'] for r in snapshot)==96
 assert len([r for r in snapshot if not r['headOfficeTransmitted']])==2487
 print('PASS: 2583 total - 96 unique transferred/manual = 2487 working (synthetic exact counts)')
 print('PASS: exact legacy/new/completed and manual HQ statuses, same-name nonmatches, current filters/IDs, same header/style, filtered audit, zero rows, permissions, local data unchanged, later edits & completion')
