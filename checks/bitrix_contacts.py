"""Linked contacts are additive, correctly scoped and never paired by list position."""
import copy,json,sqlite3,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import bitrix_import as b,bitrix_contacts as contacts,table_export
M=b.MANAGERS
raw={'Основной контакт':'Первый человек','Телефон основного контакта':'+7 (999) 111-22-33','E-mail основного контакта':'Primary@example.invalid','Все контакты':'Первый человек\nБез телефона\nТретий человек','Телефоны контактов':'79991112233\n79994445566','E-mail контактов':'primary@example.invalid\nthird@example.invalid'}
def seed(db):
 record={'officeId':'office-1','name':'Компания','manager':M[0],'status':'В работе','notes':'Ручная заметка','website':'https://example.invalid','generalPhone':'Телефон компании','email':'company@example.invalid','crmMatches':[{'id':'42','owner':M[0],'phone':'+7 (999) 111-22-33','email':'old@example.invalid','sourceFile':'old.xlsx'}]}
 with sqlite3.connect(db) as c:
  c.execute('CREATE TABLE records(id TEXT PRIMARY KEY,data TEXT,version INTEGER)');c.execute('CREATE TABLE history(id INTEGER PRIMARY KEY,record_id TEXT,changed_at TEXT DEFAULT CURRENT_TIMESTAMP,changes TEXT,actor TEXT)');c.execute('CREATE TABLE workspace_settings(key TEXT PRIMARY KEY,value TEXT)')
  c.execute('INSERT INTO records VALUES(?,?,5)',('office-1',json.dumps(record)));c.execute('INSERT INTO workspace_settings VALUES(?,?)',('visibleIds','["office-1"]'))
 return record
def saved(db):
 with sqlite3.connect(db) as c:return dict(json.loads(c.execute('SELECT data FROM records WHERE id="office-1"').fetchone()[0]))
payload={'format':'osk-bitrix-company-import-v1','mode':'linked-contacts-only','date':'2026-12-03','sourceFile':'contacts.xlsx','sheet':'Компании','companies':[{'crmId':'42','name':'Компания','owner':M[1],'row':2,'contactFields':raw},{'crmId':'99','name':'Не связана','owner':M[1],'row':3,'contactFields':raw}]}
with tempfile.TemporaryDirectory() as tmp:
 root=Path(tmp);db=root/'crm.sqlite3';old=seed(db)
 before=db.read_bytes();preview=b.run(payload,db,root);assert db.read_bytes()==before and preview['contactCompaniesCount']==1 and preview['managerChangesCount']==0 and preview['unmatchedCompaniesCount']==1
 result=b.run(payload,db,root,True);assert result['contactRecordChangesCount']==1
 r=saved(db);m=r['crmMatches'][0];assert m['owner']==M[0] and r['manager']==M[0]
 for key in old:
  if key!='crmMatches':assert r[key]==old[key],key
 report=m['contactReports'][0];assert report['fields']==raw and report['source']['date']=='2026-12-03' and report['source']['row']==2
 assert m['phone'].count('111-22-33')==1 and '79994445566' in m['phone'] and 'old@example.invalid' in m['email'] and 'third@example.invalid' in m['email']
 assert len(report['fields']['Все контакты'].splitlines())==3 and len(report['fields']['Телефоны контактов'].splitlines())==2
 assert 'third@example.invalid' in table_export.values(r)[7]
 assert b.run(payload,db,root,True)['alreadyImported']
 empty=copy.deepcopy(payload);empty.update(date='2026-12-04',sourceFile='empty.xlsx');empty['companies'][0]['contactFields']={k:'' for k in contacts.FIELDS}
 snapshot=saved(db);b.run(empty,db,root,True);assert saved(db)==snapshot
 combined=copy.deepcopy(payload);combined['mode']='responsibles-and-contacts';b.run(combined,db,root,True);r=saved(db)
 assert r['manager']==M[1] and r['crmMatches'][0]['owner']==M[1] and len(r['crmMatches'][0]['contactReports'])==1
 with sqlite3.connect(db) as c:assert c.execute('SELECT value FROM workspace_settings').fetchone()[0]=='["office-1"]'
 fresh={'crmId':'42','name':'Компания','owner':M[1],'row':2,'raw':raw}
 assert b.meta(fresh,payload,'CRM ID',r['crmMatches'][0])['contactReports']==r['crmMatches'][0]['contactReports']
with tempfile.TemporaryDirectory() as tmp:
 db=Path(tmp)/'crm.sqlite3';original=seed(db);original.update(bitrixData={'ID компании':'42',**raw},bitrixReportDate='2026-11-04',bitrixSource={'file':'old.xlsx','sheet':'Компании','row':2,'date':'2026-11-04'})
 ambiguous=copy.deepcopy(original);ambiguous['officeId']='office-2';ambiguous['bitrixData'].pop('ID компании');ambiguous['crmMatches'].append({'id':'43','owner':M[1]})
 with sqlite3.connect(db) as c:
  c.execute('UPDATE records SET data=? WHERE id="office-1"',(json.dumps(original),));c.execute('INSERT INTO records VALUES(?,?,5)',('office-2',json.dumps(ambiguous)))
 before=db.read_bytes();p=contacts.backfill(db);assert db.read_bytes()==before and p['updatedRecords']==1 and p['skippedAmbiguousRecords']==1
 with sqlite3.connect(db) as c:c.execute("CREATE TRIGGER fail_contacts BEFORE INSERT ON history BEGIN SELECT RAISE(ABORT,'test failure'); END")
 try:contacts.backfill(db,True)
 except sqlite3.IntegrityError:pass
 else:raise AssertionError('Expected rollback')
 assert saved(db)==original
 with sqlite3.connect(db) as c:c.execute('DROP TRIGGER fail_contacts')
 result=contacts.backfill(db,True);assert result['verified'] and result['updatedRecords']==1 and result['phones']==2 and result['emails']==2
 r=saved(db)
 for key in original:
  if key!='crmMatches':assert r[key]==original[key]
 assert r['crmMatches'][0]['owner']==M[0] and contacts.backfill(db,True)['alreadyApplied']
 assert len(list((db.parent/'backups').glob('before-bitrix-contacts-*.sqlite3')))==2
print('PASS additive linked contacts, primary-person evidence, unequal list lengths, deduplication, exact CRM IDs, empty cells, contact-only/combined modes, prior observations, unchanged company fields/owners/scope, export, backup, rollback and idempotent backfill')
