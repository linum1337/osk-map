"""Whole-company assignment with strict identity and untouched Bitrix/client content."""
import copy,json,sqlite3,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import branch_assignments as b
M=b.crm_store.MANAGERS
def row(id,company,owner,name='Компания',website='',**extra):return dict(officeId=id,id=company,manager=owner,name=name,website=website,city='Город',notes='Заметка '+id,status='В работе',**extra)
records={r['officeId']:r for r in [
 row('office-1','family',M[0],key='family:RU-A',hiddenReason='Скрыт'),row('office-2','family',M[1],key='family:RU-B'),row('office-3','family',M[0],key='family:RU-C'),
 row('office-4','old-brand',M[2],name='Уфанет',website='https://www.ufanet.example.invalid'),row('office-5','new-brand',M[3],name='УФАНЕТ',website='https://ufanet.example.invalid/contacts'),row('office-6','new-brand',M[3],name='Уфанет'),
 row('office-7','crm-family',M[1],crmMatches=[{'id':'42','owner':M[1],'phone':'00123'}]),row('office-8','crm-family',M[0]),
 row('office-9','same-name-one',M[0],name='Интерком',website='https://one.example.invalid'),row('office-10','same-name-two',M[1],name='Интерком',website='https://two.example.invalid'),
 row('office-11','social-one',M[0],website='https://vk.com/one'),row('office-12','social-two',M[1],website='https://vk.com/two'),
 row('office-13','shared-domain-one',M[0],name='Другой бренд',website='https://ufanet.example.invalid'),
 row('office-14','conflict',M[1],crmMatches=[{'id':'43','owner':M[1]}]),row('office-15','conflict',M[2],fromBitrix=True),row('office-16','conflict',M[0]),
 row('office-17','new-manager',M[0]),row('office-18','new-manager','Другой менеджер'),
 row('office-19','source-only',M[2],key='bitrix:50'),row('office-20','source-only',M[0]),
 row('office-21','mismatch',M[0],crmMatches=[{'id':'44','owner':M[1]}]),row('office-22','mismatch',M[3]),
]}
before=copy.deepcopy(records);changes,s=b.plan(records);assert records==before
assert changes['office-2']['after']==M[0] and changes['office-4']['after']==M[3]
assert changes['office-8']['after']==M[1] and changes['office-20']['after']==M[2]
assert s['reviewCount']==3
for id in ['office-7','office-9','office-10','office-11','office-12','office-13','office-14','office-15','office-16','office-17','office-18','office-19','office-21','office-22']:assert id not in changes,id
assert b.plan(dict(reversed(list(records.items()))))[0]==changes
with tempfile.TemporaryDirectory() as tmp:
 db=Path(tmp)/'crm.sqlite3'
 with sqlite3.connect(db) as c:
  c.execute('CREATE TABLE records(id TEXT PRIMARY KEY,data TEXT,version INTEGER)');c.execute('CREATE TABLE history(id INTEGER PRIMARY KEY,record_id TEXT,changed_at TEXT DEFAULT CURRENT_TIMESTAMP,changes TEXT,actor TEXT)');c.execute('CREATE TABLE workspace_settings(key TEXT PRIMARY KEY,value TEXT)')
  for id,r in records.items():c.execute('INSERT INTO records VALUES(?,?,5)',(id,json.dumps(r)))
  c.execute('INSERT INTO workspace_settings VALUES(?,?)',('visibleIds','["office-2"]'))
 raw=db.read_bytes();preview=b.run(db);assert db.read_bytes()==raw and preview['changedRecords']==len(changes)
 with sqlite3.connect(db) as c:c.execute("CREATE TRIGGER fail_assignment BEFORE INSERT ON history BEGIN SELECT RAISE(ABORT,'test failure'); END")
 try:b.run(db,True,'owner')
 except sqlite3.IntegrityError:pass
 else:raise AssertionError('Expected transactional failure')
 with sqlite3.connect(db) as c:
  assert {id:json.loads(data) for id,data in c.execute('SELECT id,data FROM records')}==before
  assert not c.execute("SELECT 1 FROM sqlite_master WHERE name='company_assignment_runs'").fetchone()
  c.execute('DROP TRIGGER fail_assignment')
 result=b.run(db,True,'owner');assert result['verified'] and Path(result['backup']).is_file()
 with sqlite3.connect(db) as c:
  after={id:dict(json.loads(data),version=v) for id,data,v in c.execute('SELECT * FROM records')}
  assert c.execute('SELECT COUNT(*) FROM history').fetchone()[0]==len(changes)
  assert c.execute('SELECT COUNT(*) FROM company_assignment_changes').fetchone()[0]==len(changes)
  assert {r[0] for r in c.execute('SELECT DISTINCT actor FROM history')}=={'owner'}
  assert c.execute('SELECT value FROM workspace_settings').fetchone()[0]=='["office-2"]'
 for id,r in before.items():
  expected=dict(r,version=5)
  if id in changes:expected.update(manager=changes[id]['after'],version=6)
  assert after[id]==expected,id
 assert b.run(db,True,'owner')['alreadyApplied']
 # Later deployments preserve a deliberate manual reassignment.
 with sqlite3.connect(db) as c:
  edited=dict(before['office-2'],manager=M[3]);c.execute('UPDATE records SET data=?,version=version+1 WHERE id=?',(json.dumps(edited),'office-2'))
 b.run(db,True,'owner')
 with sqlite3.connect(db) as c:assert json.loads(c.execute('SELECT data FROM records WHERE id="office-2"').fetchone()[0])['manager']==M[3]
with tempfile.TemporaryDirectory() as tmp:
 db=Path(tmp)/'empty.sqlite3'
 with sqlite3.connect(db) as c:c.execute('CREATE TABLE records(id TEXT PRIMARY KEY,data TEXT,version INTEGER)')
 assert b.run(db,True)['empty']
 print('PASS company IDs across regions, exact brand+official site, distinct similar names/social pages, Bitrix anchors/conflicts, majority and deterministic allocation, preview, backup/audit, atomic rollback, preserved data/scope, once-only execution and future manual changes')
