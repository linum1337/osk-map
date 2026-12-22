from pathlib import Path
import tempfile,sqlite3,json,copy,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import bitrix_import
from hashlib import sha256
with tempfile.TemporaryDirectory() as tmp:
 root=Path(tmp);db=root/'crm.sqlite3';app=root/'app';app.mkdir()
 def r(oid,name,mid=None,site='',email='',phone='',owner='Логинов Андрей',hidden=None):
  result={'officeId':oid,'id':oid,'name':name,'city':'Кострома','manager':owner,'status':'Связались','notes':'Ручная заметка','website':site,'email':email,'generalPhone':phone,'bitrixLastComment':'Старый комментарий','bitrixCommentDate':'2026-12-20','bitrixData':{'Последний комментарий':'Старый комментарий'},'crmMatches':[{'id':str(mid),'owner':'Фёдоров Фёдор','phone':'84959999999','url':''}] if mid else []}
  if hidden:result['hiddenReason']=hidden
  return result
 initial={x['officeId']:x for x in [
  r('office-1','Альфа',1,site='https://keep.example.org'),
  r('office-2','Однозначная сеть',site='https://unique.example.org'),
  r('office-3','Общий клиент',site='https://old.example.org'),
  r('office-4','Будущее',4),
  r('office-5','Чужая карточка',5),
  r('office-6','Телефон и почта',phone='84950000400',email='exact@unique.example.org'),
  r('office-7','Скрытая сеть',site='https://hidden.example.org',hidden='исключена')]}
 initial['office-4']['bitrixReportDate']='2026-12-22'
 initial['office-5']['crmMatches'][0]['url']='https://different.bitrix24.ru/crm/company/details/5/'
 with sqlite3.connect(db) as c:
  c.execute('create table records(id text primary key,data text,version integer)')
  c.execute('create table history(id integer primary key,record_id text,changed_at text default CURRENT_TIMESTAMP,changes text,actor text)')
  c.executemany('insert into records values(?,?,1)',[(oid,json.dumps(rec)) for oid,rec in initial.items()])
  c.execute('insert into history(record_id,changes,actor) values(?,?,?)',('office-1',json.dumps({'generalPhone':''},ensure_ascii=False),'User'))
  c.execute('create table workspace_settings(key text primary key,value text)')
  c.execute('insert into workspace_settings values(?,?)',('visibleIds',json.dumps(['office-1','office-2','office-3','office-4','office-5','office-6'])))
  c.execute('insert into workspace_settings values(?,?)',('cityCentres','{}'))
 def row(i,name,site='',phone='',email='',owner='Коровина Любовь'):
  return {'crmId':str(i),'name':name,'owner':owner,'row':i+1,'url':f'https://fixture.bitrix24.ru/crm/company/details/{i}/','companyFields':{'website':site,'phone':phone,'email':email,'address':''},'contactFields':{'Телефоны контактов':'84950000003'} if i==1 else {}}
 payload={'format':'osk-bitrix-company-import-v1','mode':'client-details-only','date':'2026-12-21','sourceFile':'fixture.xlsx','sheet':'Компании без дублей','companies':[row(1,'Альфа',site='https://other.example.org',phone='84950000001'),row(2,'Однозначная сеть',site='https://unique.example.org'),row(3,'Общий клиент'),row(4,'Будущее'),row(5,'Чужая карточка'),row(6,'Телефон и почта',phone='84950000400',email='exact@unique.example.org'),row(7,'Скрытая сеть',site='https://hidden.example.org'),row(8,'Безопасная новая'),row(9,'Вне четвёрки',owner='Другой Менеджер'),row(10,'Ростелеком')],'allowedNewIds':[]}
 before=db.read_bytes()
 view=bitrix_import.run(payload,db,app)
 assert view['matchedById']==3 and view['matchedByEvidence']==2 and view['eligibleNewCompaniesCount']==1, view
 assert view['addedRecords']==0 and view['updatedLinks']==3 and view['managerChangesCount']==0,view
 assert db.read_bytes()==before
 out=copy.deepcopy(payload); out['allowedNewIds']=['3','7','8','9','10']
 saved=bitrix_import.run(out,db,app,True)
 assert saved['addedRecords']==1 and saved['managerChangesCount']==0 and Path(saved['backup']).is_file(),saved
 with sqlite3.connect(db) as c:
  z={oid:json.loads(d) for oid,d in c.execute('select id,data from records')}
  settings=dict(c.execute('select key,value from workspace_settings'))
 assert set(z)-set(initial)=={'office-2000008'}
 for oid,base in initial.items():
  for fld in ['notes','status','manager','bitrixLastComment','bitrixCommentDate','bitrixData']:assert z[oid][fld]==base[fld],(oid,fld)
 assert z['office-1']['generalPhone']=='' and z['office-1']['website']=='https://keep.example.org'
 assert z['office-1']['crmMatches'][0]['url']==row(1,'Альфа')['url'] and z['office-1']['crmMatches'][0]['owner']=='Фёдоров Фёдор'
 assert z['office-1']['crmMatches'][0]['phone'].splitlines()==['84959999999','84950000001','84950000003']
 assert z['office-2']['crmMatches'][0]['id']=='2' and z['office-6']['crmMatches'][0]['id']=='6'
 assert not z['office-3']['crmMatches'] and not z['office-7']['crmMatches']
 assert z['office-4']==initial['office-4'] and z['office-5']==initial['office-5']
 assert 'bitrixLastComment' not in z['office-2000008'] and z['office-2000008']['status']=='Не обработан'
 assert json.loads(settings['visibleIds'])==['office-1','office-2','office-2000008','office-3','office-4','office-5','office-6']
 assert bitrix_import.run(out,db,app,True)['alreadyImported']
 print('PASS: exact ID, unique name+website and name+phone+email, scope, possible duplicates, link isolation, date protection, no manager/status/comment/note edits, preserve edited blank, manual new ID allowlist, backup, repeat')
 if len(sys.argv)>2:
  real=json.loads(Path(sys.argv[1]).read_text())
  current=bitrix_import.run(real,db,app)
  assert current['reportCompanies']==1818 and not current['addedRecords'],current
  print('PASS: actual 1818-row input on fixture, no new records without approval; review/excluded/candidates:',current['reviewCount'],current['excludedCount'],current['eligibleNewCompaniesCount'])
  limited=json.loads(Path(sys.argv[2]).read_text())
  current=bitrix_import.run(limited,db,app)
  assert current['reportCompanies']==1818 and not current['addedRecords'],current
  print('PASS: actual 1818-row contacts-only previews against fixture')
