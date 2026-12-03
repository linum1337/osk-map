"""Owner-only synchronization preserves all other CRM and manager data."""
import copy,json,sqlite3,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import bitrix_import as b
with tempfile.TemporaryDirectory() as tmp:
 root=Path(tmp);db=root/'crm.sqlite3';app=root/'app';app.mkdir()
 base={'officeId':'office-1','name':'Одинаковое название','manager':b.MANAGERS[0],'notes':'Заметка менеджера','status':'В работе','website':'https://example.invalid','city':'Тест','hiddenReason':'Скрыта по просьбе владельца','bitrixReportDate':'2026-11-04','bitrixData':{'Ответственный менеджер':b.MANAGERS[0],'Последний комментарий':'Сохранить'},'crmMatches':[{'id':'42','owner':b.MANAGERS[0],'sourceFile':'old.xlsx','phone':'00123','period':'04.11.2026'}]}
 same_name={**base,'officeId':'office-2','crmMatches':[{'id':'99','owner':b.MANAGERS[0]}]}
 newer={**base,'officeId':'office-3','bitrixOwnerSource':{'date':'2026-12-04'}}
 conflict={**base,'officeId':'office-4','crmMatches':[{'id':'43','owner':b.MANAGERS[0]},{'id':'44','owner':b.MANAGERS[0]}]}
 with sqlite3.connect(db) as c:
  c.execute('CREATE TABLE records(id TEXT PRIMARY KEY,data TEXT,version INTEGER)');c.execute('CREATE TABLE history(id INTEGER PRIMARY KEY,record_id TEXT,changed_at TEXT DEFAULT CURRENT_TIMESTAMP,changes TEXT,actor TEXT)');c.execute('CREATE TABLE workspace_settings(key TEXT PRIMARY KEY,value TEXT)')
  for r in [base,same_name,newer,conflict]:c.execute('INSERT INTO records VALUES(?,?,3)',(r['officeId'],json.dumps(r)))
  c.execute('INSERT INTO workspace_settings VALUES(?,?)',('visibleIds','["office-2"]'))
 payload={'format':'osk-bitrix-company-import-v1','mode':'responsibles-only','date':'2026-12-03','sourceFile':'fixture.xlsx','sheet':'Компании','companies':[{'crmId':str(id),'name':base['name'],'owner':owner,'row':i} for i,(id,owner) in enumerate([(42,b.MANAGERS[1]),(43,b.MANAGERS[2]),(44,b.MANAGERS[3]),(100,b.MANAGERS[0])],2)]}
 before=db.read_bytes();preview=b.run(payload,db,app);assert db.read_bytes()==before
 assert preview['managerChangesCount']==1 and preview['addedRecords']==0 and preview['unmatchedCompaniesCount']==1 and preview['reviewCount']==1
 result=b.run(payload,db,app,True);assert Path(result['backup']).is_file()
 with sqlite3.connect(db) as c:
  rows={id:dict(json.loads(data),version=v) for id,data,v in c.execute('SELECT * FROM records')}
  history=c.execute('SELECT changes,actor FROM history WHERE record_id="office-1"').fetchall()
  assert c.execute('SELECT value FROM workspace_settings WHERE key="visibleIds"').fetchone()[0]=='["office-2"]'
 r=rows['office-1'];assert r['manager']==b.MANAGERS[1] and r['crmMatches'][0]['owner']==b.MANAGERS[1] and r['bitrixData']['Ответственный менеджер']==b.MANAGERS[1]
 for key in base:
  if key not in ('manager','crmMatches','bitrixData'):assert r[key]==base[key],key
 for key in base['crmMatches'][0]:
  if key!='owner':assert r['crmMatches'][0][key]==base['crmMatches'][0][key]
 assert r['bitrixData']['Последний комментарий']=='Сохранить' and rows['office-2']['version']==3 and rows['office-3']['version']==3
 assert rows['office-4']['manager']==base['manager'] and r['version']==4 and len(history)==1 and history[0][1]=='Ответственные Битрикс24 2026-12-03'
 assert b.run(payload,db,app,True)['alreadyImported']
 bad=copy.deepcopy(payload);bad['companies'][0]['owner']='Неизвестный';unchanged=db.read_bytes()
 try:b.run(bad,db,app)
 except ValueError:pass
 else:raise AssertionError('Unknown manager accepted')
 assert db.read_bytes()==unchanged
 print('PASS owner-only exact CRM IDs, separate duplicate names, hidden rows, newer owners, conflicting entities, unchanged notes/status/contacts/report/workspace, audit, backup and idempotency')
