"""One-time consolidation of existing non-Bitrix branches; no client data in Git."""
import argparse,collections,datetime,json,os,re,sqlite3,unicodedata
from pathlib import Path
from urllib.parse import urlsplit
import crm_store

RUN='non-bitrix-branches-2026-12-03-v1'
SHARED={'vk.com','vk.ru','vk.link','t.me','telegram.me','2gis.ru','yandex.ru','ya.ru','google.com','google.ru','ok.ru','facebook.com','instagram.com','bitrix24.ru','mail.ru','zoon.ru','rusprofile.ru','list-org.com','youtube.com','youtu.be','taplink.cc','tilda.ws','wixsite.com','wordpress.com','blogspot.com','github.io'}
def protected(r):
 return bool(r.get('fromBitrix') or r.get('crmMatches') or r.get('bitrixData') or r.get('bitrixReportDate') or str(r.get('id','')).startswith('bitrix-') or str(r.get('key','')).startswith('bitrix:'))
def brand(value):
 value=unicodedata.normalize('NFKC',str(value or '')).casefold().replace('ё','е')
 value=re.sub(r'(?<![а-яa-z])(?:ооо|оао|зао|пао|ао|ип|гк)(?![а-яa-z])',' ',value)
 return re.sub(r'[^а-яa-z0-9]','',value)
def official_host(value):
 try:
  value=str(value or '').strip();url=urlsplit(value if '://' in value else 'https://'+value)
  host=(url.hostname or '').casefold().removeprefix('www.').rstrip('.')
  if url.scheme not in ('http','https') or url.username or url.password or '.' not in host:return ''
  if any(host==shared or host.endswith('.'+shared) for shared in SHARED):return ''
  return host
 except ValueError:return ''

def groups(records):
 parent={id:id for id in records};tokens={}
 def find(id):
  while parent[id]!=id:parent[id]=parent[parent[id]];id=parent[id]
  return id
 def join(a,b):
  a,b=find(a),find(b)
  if a!=b:parent[max(a,b)]=min(a,b)
 for id,r in sorted(records.items()):
  links=[];company=str(r.get('id') or '').strip()
  if company:links.append(('catalogue',company))
  elif match:=re.fullmatch(r'(.+):RU-[A-Za-z0-9-]+',str(r.get('key',''))):links.append(('catalogue',match[1]))
  name=brand(r.get('brandName') or r.get('name'));host=official_host(r.get('website'))
  if name and host:links.append(('name-and-site',name,host))
  for token in links:
   if token in tokens:join(id,tokens[token])
   else:tokens[token]=id
 result=collections.defaultdict(list)
 for id in records:result[find(id)].append(id)
 return sorted([sorted(ids) for ids in result.values() if len(ids)>1],key=lambda ids:(-len(ids),ids[0]))

def plan(records):
 managers=crm_store.MANAGERS;load=collections.Counter(r.get('manager') for r in records.values());changes={};resolved=[];review=[]
 for ids in groups(records):
  eligible=[id for id in ids if not protected(records[id])]
  if not eligible:continue
  anchors=[records[id] for id in ids if protected(records[id])];owners=set();problem=''
  for r in anchors:
   assigned=r.get('manager');crm_owners={m.get('owner') for m in r.get('crmMatches',[]) if m.get('owner')}
   if assigned not in managers or crm_owners and crm_owners!={assigned}:problem='Назначение Битрикс24 требует сверки';break
   owners.add(assigned)
  if len(owners)>1:problem='У связанных карточек Битрикс24 разные ответственные'
  if any(records[id].get('manager') and records[id]['manager'] not in managers for id in eligible):problem='Ответственный вне действующего списка менеджеров'
  if problem:review.append({'records':ids,'reason':problem});continue
  votes=collections.Counter(records[id].get('manager') for id in eligible if records[id].get('manager') in managers)
  candidates=[m for m in managers if votes[m]==max(votes.values(),default=0)]
  owner=next(iter(owners)) if owners else min(candidates,key=lambda m:(load[m],managers.index(m)))
  for id in eligible:
   before=records[id].get('manager')
   if before!=owner:
    changes[id]={'before':before,'after':owner,'company':ids[0]};load[before]-=1;load[owner]+=1
  resolved.append({'records':ids,'eligible':eligible,'owner':owner,'bitrixAnchored':bool(anchors)})
 return changes,{'companies':len(resolved),'branches':sum(len(g['eligible']) for g in resolved),'changedCompanies':len({v['company'] for v in changes.values()}),'changedRecords':len(changes),'reviewCount':len(review),'resolved':resolved,'review':review}

def counts(summary):return {k:summary[k] for k in ('companies','branches','changedCompanies','changedRecords','reviewCount')}
def run(db,apply=False,actor=''):
 db=Path(db)
 if not db.is_file():raise ValueError('Working company database not found')
 with sqlite3.connect(db,timeout=60) as c:
  tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
  if 'records' not in tables:raise ValueError('Company table not found')
  if 'company_assignment_runs' in tables:
   prior=c.execute('SELECT summary FROM company_assignment_runs WHERE id=?',(RUN,)).fetchone()
   if prior:return dict(json.loads(prior[0]),alreadyApplied=True)
  if not c.execute('SELECT 1 FROM records LIMIT 1').fetchone():return {'empty':True,'changedRecords':0,'verified':True}
  backup=None
  if apply:
   backup=db.parent/'backups'/('before-branch-assignments-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d-%H%M%S-%f')+'.sqlite3');backup.parent.mkdir(exist_ok=True)
   with sqlite3.connect(backup) as dest:c.backup(dest)
  c.execute('BEGIN IMMEDIATE' if apply else 'BEGIN')
  # Recheck after acquiring the write lock so concurrent deploys apply once.
  if apply and 'company_assignment_runs' in {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}:
   prior=c.execute('SELECT summary FROM company_assignment_runs WHERE id=?',(RUN,)).fetchone()
   if prior:c.rollback();return dict(json.loads(prior[0]),alreadyApplied=True)
  records={id:json.loads(data) for id,data in c.execute('SELECT id,data FROM records')};changes,summary=plan(records)
  if not apply:c.rollback();return summary
  c.execute('CREATE TABLE IF NOT EXISTS company_assignment_runs(id TEXT PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, actor TEXT NOT NULL, summary TEXT NOT NULL)')
  c.execute('CREATE TABLE IF NOT EXISTS company_assignment_changes(run_id TEXT NOT NULL, record_id TEXT NOT NULL, company_id TEXT NOT NULL, before_manager TEXT, after_manager TEXT NOT NULL, PRIMARY KEY(run_id,record_id))')
  for id,change in changes.items():
   record=records[id]
   if protected(record):raise ValueError('Refusing to alter a Bitrix assignment')
   updated=dict(record,manager=change['after'])
   c.execute('UPDATE records SET data=?,version=version+1 WHERE id=?',(json.dumps(updated,ensure_ascii=False),id))
   c.execute('INSERT INTO history(record_id,changes,actor) VALUES(?,?,?)',(id,json.dumps({'manager':change['after']},ensure_ascii=False),actor))
   c.execute('INSERT INTO company_assignment_changes VALUES(?,?,?,?,?)',(RUN,id,change['company'],change['before'],change['after']))
  after={id:json.loads(data) for id,data in c.execute('SELECT id,data FROM records')}
  for id,r in after.items():
   if {k:v for k,v in r.items() if k!='manager'}!={k:v for k,v in records[id].items() if k!='manager'}:raise ValueError('Client data changed unexpectedly')
   if protected(records[id]) and r!=records[id]:raise ValueError('Bitrix record changed unexpectedly')
  for group in summary['resolved']:
   if {after[id].get('manager') for id in group['records']}!={group['owner']}:raise ValueError('Branches still have different managers')
  summary.update(verified=True,backup=str(backup))
  c.execute('INSERT INTO company_assignment_runs(id,actor,summary) VALUES(?,?,?)',(RUN,actor,json.dumps(summary,ensure_ascii=False)));c.commit()
  return summary

def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--apply-once',action='store_true');parser.add_argument('--db',type=Path,default=crm_store.DB);args=parser.parse_args()
 summary=run(args.db,args.apply_once,os.environ.get('APP_USER','Администратор'))
 print('Branch assignments: '+json.dumps({k:v for k,v in summary.items() if k not in ('resolved','review','backup')},ensure_ascii=False),flush=True)
if __name__=='__main__':main()
