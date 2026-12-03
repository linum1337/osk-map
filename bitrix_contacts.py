"""Preserve literal linked-contact observations without guessing person/number pairs."""
import argparse,copy,datetime,json,os,re,sqlite3
from pathlib import Path
FIELDS=('Основной контакт','Телефон основного контакта','E-mail основного контакта','Все контакты','Телефоны контактов','E-mail контактов')
RUN='bitrix-linked-contacts-2026-12-03-v1'
def clean(value):return '' if value in (None,False,'False','None') else str(value).strip()
def values(value,email=False):
 result={}
 for token in re.split(r'[,;\n\r]+',clean(value)):
  token=token.strip();key=token.casefold() if email else re.sub(r'\D','',token)
  if token:result.setdefault(key or 'text:'+token.casefold(),token)
 return result
def merge(*items,email=False):
 result={}
 for value in items:
  for key,token in values(value,email).items():result.setdefault(key,token)
 return '\n'.join(result.values())
def observation(raw,source):
 fields={k:clean(raw.get(k)) for k in FIELDS}
 if not any(fields[k] for k in (FIELDS[1],FIELDS[2],FIELDS[4],FIELDS[5])):return None
 if any(len(v)>100000 for v in fields.values()):raise ValueError('Contact field too long')
 return {'source':dict(source),'fields':fields}
def attach(match,report):
 result=copy.deepcopy(match)
 reports=result.get('contactReports',[])
 if report is not None:
  reports=result.setdefault('contactReports',[])
  if report not in reports:reports.append(report)
 if not reports:return result
 result['phone']=merge(result.get('phone'),*(r['fields'].get(k) for r in reports for k in (FIELDS[1],FIELDS[4])))
 result['email']=merge(result.get('email'),*(r['fields'].get(k) for r in reports for k in (FIELDS[2],FIELDS[5])),email=True)
 return result
def source(payload,row):return {'file':payload['sourceFile'],'sheet':payload['sheet'],'row':row,'date':payload['date'],'sha256':payload.get('sourceSha256','')}
def backfill(db,apply=False):
 db=Path(db)
 if not db.is_file():raise ValueError('Working database not found')
 with sqlite3.connect(db,timeout=60) as c:
  tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
  if 'bitrix_contact_migrations' in tables:
   prior=c.execute('SELECT summary FROM bitrix_contact_migrations WHERE id=?',(RUN,)).fetchone()
   if prior:return dict(json.loads(prior[0]),alreadyApplied=True)
  if not c.execute('SELECT 1 FROM records LIMIT 1').fetchone():return {'empty':True,'updatedRecords':0,'verified':True}
  if apply:
   backup=db.parent/'backups'/('before-bitrix-contacts-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d-%H%M%S-%f')+'.sqlite3');backup.parent.mkdir(exist_ok=True)
   with sqlite3.connect(backup) as dest:c.backup(dest)
  c.execute('BEGIN IMMEDIATE' if apply else 'BEGIN')
  if apply and 'bitrix_contact_migrations' in {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}:
   prior=c.execute('SELECT summary FROM bitrix_contact_migrations WHERE id=?',(RUN,)).fetchone()
   if prior:c.rollback();return dict(json.loads(prior[0]),alreadyApplied=True)
  changes={};companies=set();phones=set();emails=set();skipped=0
  for id,data in c.execute('SELECT id,data FROM records').fetchall():
   record=json.loads(data);raw=record.get('bitrixData') or {};matches=record.get('crmMatches',[])
   src=record.get('bitrixSource') or {};report=observation(raw,{'file':src.get('file',''),'sheet':src.get('sheet',''),'row':src.get('row'),'date':src.get('date') or record.get('bitrixReportDate',''),'sha256':''})
   if report is None:continue
   crm_id=clean(raw.get('ID компании'))
   if not crm_id and len(matches)==1:crm_id=str(matches[0].get('id',''))
   linked=[i for i,m in enumerate(matches) if str(m.get('id'))==crm_id]
   if len(linked)!=1:skipped+=1;continue
   i=linked[0];updated=attach(matches[i],report)
   if updated==matches[i]:continue
   matches[i]=updated;companies.add(crm_id)
   f=report['fields'];phones.update((crm_id,k) for k in values(merge(f[FIELDS[1]],f[FIELDS[4]])));emails.update((crm_id,k) for k in values(merge(f[FIELDS[2]],f[FIELDS[5]],email=True),True))
   changes[id]=record
  summary={'updatedRecords':len(changes),'companies':len(companies),'phones':len(phones),'emails':len(emails),'skippedAmbiguousRecords':skipped}
  if not apply:c.rollback();return summary
  c.execute('CREATE TABLE IF NOT EXISTS bitrix_contact_migrations(id TEXT PRIMARY KEY, summary TEXT NOT NULL, applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)')
  for id,record in changes.items():
   c.execute('UPDATE records SET data=?,version=version+1 WHERE id=?',(json.dumps(record,ensure_ascii=False),id))
   c.execute('INSERT INTO history(record_id,changes,actor) VALUES(?,?,?)',(id,json.dumps({'crmMatches':record['crmMatches']},ensure_ascii=False),os.environ.get('APP_USER','Администратор')))
   if json.loads(c.execute('SELECT data FROM records WHERE id=?',(id,)).fetchone()[0])!=record:raise ValueError('Contact persistence verification failed')
  summary['verified']=True;c.execute('INSERT INTO bitrix_contact_migrations(id,summary) VALUES(?,?)',(RUN,json.dumps(summary)));c.commit();return summary
if __name__=='__main__':
 import crm_store
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--backfill-once',action='store_true');p.add_argument('--db',type=Path,default=crm_store.DB);a=p.parse_args();print('Bitrix linked contacts: '+json.dumps(backfill(a.db,a.backfill_once),ensure_ascii=False),flush=True)
