"""Merge an offline Bitrix company payload into the portal without replacing user edits."""
from pathlib import Path
from urllib.parse import urlsplit
import argparse,collections,copy,csv,datetime,hashlib,json,os,re,sqlite3,sys,tempfile,unicodedata
import bitrix_contacts as contacts
MANAGERS=['Логинов Андрей','Скрынник Анна','Квашина Светлана','Коровина Любовь']
EDITABLE={'website','officePhone','generalPhone','email','status','notes'}
INACTIVE=re.compile(r'не\s*работа|не\s*действ|не\s*существ|закрыт|ликвидир|прекратил[аи]?\s+(?:работ|деятельност)',re.I)
NETWORK=re.compile(r'ростелеком|мегафон|билайн|(?<![а-яa-z0-9])(?:мтс|ттк|мгтс|t2|tele2)(?![а-яa-z0-9])|транстелеком|нетбайнет|нет.?бай.?нет|вайфаер|wifire|простор\s*телеком|prostor\s*telecom',re.I)
HIDDEN_REGION=re.compile(r'дагестан|кабардино[\s-]*балкар|чеч|ростов|ингуш',re.I)
def norm(v):
 s=unicodedata.normalize('NFKC',str(v or '')).lower().replace('ё','е');s=re.sub(r'(?<![а-яa-z])(?:ооо|оао|зао|пао|ао|ип|нпф|гк)(?![а-яa-z])',' ',s);return re.sub(r'[^a-zа-я0-9]','',s)
def aliases(v):
 s=re.sub(r'\([^)]*\)','',str(v or ''));return {norm(x) for x in [s,*re.split(r'\s*/\s*|\s*\|\s*',s)] if len(norm(x))>=4}
def phone_set(v):
 nums={re.sub(r'\D','',x)[-10:] for x in re.split(r'[;\n,]',str(v or '')) if len(re.sub(r'\D','',x))>=10}
 return {n for n in nums if not n.startswith('800')}
def clean(v):return '' if v in (None,False,'False','не указана') else str(v).strip()
def joined(*values):return '\n'.join(dict.fromkeys(clean(v) for v in values if clean(v)))
def host(v):
 try:
  value=clean(v);return (urlsplit(value if '://' in value else 'https://'+value).hostname or '').lower().removeprefix('www.')
 except ValueError:return ''
def website(v):
 value=clean(v)
 if not value:return ''
 value=value if '://' in value else 'https://'+value
 return value if urlsplit(value).scheme in ('http','https') and host(value) else ''
def excluded(x):
 name=x['name']
 if re.search('убрать',name,re.I):return 'В названии Битрикс24 указано «убрать»'
 if INACTIVE.search(name):return 'Битрикс24: компания не работает / закрыта'
 if NETWORK.search(name) or (re.search(r'дом[.\s]?ру',name,re.I) and not re.search('ринет',name,re.I)):return 'Ранее согласованное исключение федеральной сети'
 return ''
def visible(r,centres):
 if r.get('hiddenReason') or excluded({'name':r.get('name','')}):return False
 city=r.get('city','');p=centres.get(r['officeId'],{});region=' '.join([r.get('region',''),p.get('region','')])
 if HIDDEN_REGION.search(region) or re.search(r'санкт[\s-]*петербург|^спб$',city,re.I):return False
 lon=r.get('lon') if r.get('lon') is not None else p.get('lon')
 return city=='Екатеринбург' or lon is None or lon<=60.6

def initial_workspace(c,app_dir):
 exists=c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='workspace_settings'").fetchone()
 settings={k:json.loads(v) for k,v in c.execute('SELECT key,value FROM workspace_settings')} if exists else {};ids=settings.get('visibleIds');centres=settings.get('cityCentres')
 if 'visibleIds' not in settings:
  found=set()
  for name in ['scope-data.js','scope.js']:
   p=app_dir/name
   if p.exists():
    m=re.search(r'VISIBLE_OFFICE_IDS\s*=\s*new Set\((\[[\s\S]*?\])\)',p.read_text())
    if m:found.update(json.loads(m[1]))
  ids=sorted(found) if found else None
 if centres is None:
  centres={};p=app_dir/'city-centres.js'
  if p.exists():
   m=re.search(r'window.CITY_CENTRES\s*=\s*([\s\S]*?);?\s*$',p.read_text())
   if m:
    try:centres=json.loads(m[1].rstrip(';'))
    except ValueError:pass
 return set(ids) if ids is not None else None,centres

def meta(x,payload,reason,previous=None):
 raw=x['raw'];previous=previous or {};phone=joined(raw.get('Телефоны компании'),raw.get('Телефоны контактов'),raw.get('Телефон основного контакта'));email=joined(raw.get('E-mail компании'),raw.get('E-mail контактов'),raw.get('E-mail основного контакта'))
 value={'id':x['crmId'],'name':x['name'],'owner':x['owner'],'url':clean(x.get('url')) or previous.get('url',''),'sourceFile':payload['sourceFile'],'sheet':payload['sheet'],'row':x['row'],'period':datetime.date.fromisoformat(payload['date']).strftime('%d.%m.%Y'),'phone':phone or previous.get('phone',''),'email':email or previous.get('email',''),'matchReason':reason,'primaryContact':raw.get('Основной контакт'),'contacts':raw.get('Все контакты')}
 for field in ['phone','email']:
  if not value[field] and previous.get(field):value[field]=previous[field]
  if not (phone if field=='phone' else email) and previous.get(field):value[field+'SourceFile']=previous.get(field+'SourceFile',previous.get('sourceFile'))
 value['contactReports']=copy.deepcopy(previous.get('contactReports',[]))
 return contacts.attach(value,contacts.observation(raw,contacts.source(payload,x['row'])))

def owner_locked_ids(c):
 # Import lazily: standalone XLSX preparation must not initialize CRM DATA_DIR.
 from crm_store import owner_locked_ids as locked
 return locked(c)

def owners_plan(c,payload):
 """Refresh linked CRM owners only; leave client content and workspace untouched."""
 records={id:dict(json.loads(data),version=version) for id,data,version in c.execute('SELECT id,data,version FROM records')};before=copy.deepcopy(records)
 locked=owner_locked_ids(c)
 companies={x['crmId']:x for x in payload['companies']};matched=set();summary={'source':payload['sourceFile'],'date':payload['date'],'reportCompanies':len(companies),'addedCompanies':0,'addedRecords':0,'updatedRecords':0,'managerChanges':[],'excluded':[],'review':[],'unchangedNewerRecords':[],'newVisibleRecords':0}
 if any(x.get('owner') not in MANAGERS for x in companies.values()):raise ValueError('Unknown responsible manager')
 for id,r in records.items():
  matches=r.get('crmMatches',[]);linked=[m for m in matches if str(m.get('id')) in companies]
  if not linked:continue
  matched.update(str(m['id']) for m in linked)
  latest=max([r.get('bitrixReportDate',''),r.get('bitrixOwnerSource',{}).get('date','')]+[m.get('ownerSource',{}).get('date','') for m in linked])
  if latest>payload['date']:summary['unchangedNewerRecords'].append(id);continue
  for m in linked:
   x=companies[str(m['id'])]
   m.update(owner=x['owner'],ownerSource={'file':payload['sourceFile'],'sheet':payload['sheet'],'row':x['row'],'date':payload['date']})
  owners={m.get('owner') for m in matches if m.get('owner')}
  if len(owners)==1:
   owner=next(iter(owners))
   if r.get('manager')!=owner:
    if id in locked:summary['review'].append({'officeId':id,'name':r.get('name',''),'reason':'Ответственный подтверждён руководителем; в CRM другой ответственный','localManager':r.get('manager'),'crmOwner':owner})
    else:summary['managerChanges'].append({'officeId':id,'name':r.get('name',''),'before':r.get('manager'),'after':owner,'crmIds':[str(m['id']) for m in linked]});r['manager']=owner
   if isinstance(r.get('bitrixData'),dict) and 'Ответственный менеджер' in r['bitrixData']:r['bitrixData']['Ответственный менеджер']=owner
  else:summary['review'].append({'officeId':id,'name':r.get('name',''),'reason':'У связанных CRM-карточек разные ответственные'})
  r['bitrixOwnerSource']={'file':payload['sourceFile'],'sheet':payload['sheet'],'date':payload['date'],'rows':[companies[str(m['id'])]['row'] for m in linked]}
 changes={id:{k:v for k,v in r.items() if k!='version' and before[id].get(k)!=v} for id,r in records.items() if r!=before[id]}
 summary.update(updatedRecords=len(changes),recordsAfter=len(records),managerChangesCount=len(summary['managerChanges']),excludedCount=0,reviewCount=len(summary['review']),matchedById=len(matched),unmatchedCompanies=[{'id':x['crmId'],'name':x.get('name','')} for x in companies.values() if x['crmId'] not in matched])
 summary['unmatchedCompaniesCount']=len(summary['unmatchedCompanies'])
 return records,changes,None,None,summary

def contacts_plan(c,payload,update_owners=False):
 before={id:dict(json.loads(data),version=version) for id,data,version in c.execute('SELECT id,data,version FROM records')}
 if update_owners:records,_,_,_,summary=owners_plan(c,payload)
 else:
  records=copy.deepcopy(before);summary={'source':payload['sourceFile'],'date':payload['date'],'reportCompanies':len(payload['companies']),'addedCompanies':0,'addedRecords':0,'managerChanges':[],'managerChangesCount':0,'excluded':[],'excludedCount':0,'review':[],'reviewCount':0,'unchangedNewerRecords':[],'newVisibleRecords':0}
 companies={x['crmId']:x for x in payload['companies']};matched=set();with_contacts=set();updated_ids=set()
 for id,r in records.items():
  for i,m in enumerate(r.get('crmMatches',[])):
   crm_id=str(m.get('id'));x=companies.get(crm_id)
   if x is None:continue
   matched.add(crm_id);report=contacts.observation(x.get('contactFields',{}),contacts.source(payload,x['row']))
   if report is None:continue
   with_contacts.add(crm_id);fresh=contacts.attach(m,report)
   if fresh!=m:r['crmMatches'][i]=fresh;updated_ids.add(id)
 changes={id:{k:v for k,v in r.items() if k!='version' and before[id].get(k)!=v} for id,r in records.items() if r!=before[id]}
 summary.update(updatedRecords=len(changes),recordsAfter=len(records),contactCompaniesCount=len(with_contacts),contactRecordChangesCount=len(updated_ids),matchedById=len(matched),unmatchedCompanies=[{'id':x['crmId'],'name':x.get('name','')} for x in companies.values() if x['crmId'] not in matched])
 summary['unmatchedCompaniesCount']=len(summary['unmatchedCompanies'])
 return records,changes,None,None,summary

def plan(c,payload,app_dir):
 records={id:dict(json.loads(data),version=version) for id,data,version in c.execute('SELECT id,data,version FROM records')};before=copy.deepcopy(records);scope,centres=initial_workspace(c,app_dir)
 bootstrap=payload.get('workspaceBootstrap') or {}
 if scope is None and isinstance(bootstrap.get('visibleIds'),list):scope={id for id in bootstrap['visibleIds'] if isinstance(id,str) and id in records}
 if not centres and isinstance(bootstrap.get('cityCentres'),dict):
  for id,point in bootstrap['cityCentres'].items():
   if id in records and isinstance(point,dict) and isinstance(point.get('lat'),(int,float)) and isinstance(point.get('lon'),(int,float)) and -90<=point['lat']<=90 and -180<=point['lon']<=180:centres[id]=dict(point,approximate=True)
 locked=owner_locked_ids(c)
 old_ids=set(records);by_crm=collections.defaultdict(set);by_alias=collections.defaultdict(set);by_phone=collections.defaultdict(set);by_host=collections.defaultdict(set);edited=collections.defaultdict(set)
 for id,changes in c.execute('SELECT record_id,changes FROM history'):
  try:edited[id].update(set(json.loads(changes))&EDITABLE)
  except (ValueError,TypeError):continue
 for id,r in records.items():
  for m in r.get('crmMatches',[]):
   if m.get('id') is not None:by_crm[str(m['id'])].add(id)
  for a in aliases(r.get('name'))|aliases(r.get('brandName')):by_alias[a].add(id)
  phones=joined(r.get('phone'),r.get('officePhone'),r.get('generalPhone'),*(m.get('phone') for m in r.get('crmMatches',[])))
  for n in phone_set(phones):by_phone[n].add(id)
  if host(r.get('website')):by_host[host(r['website'])].add(id)
 summary={'source':payload['sourceFile'],'date':payload['date'],'reportCompanies':len(payload['companies']),'matchedById':0,'matchedByEvidence':0,'addedCompanies':0,'addedRecords':0,'updatedRecords':0,'managerChanges':[],'excluded':[],'review':[],'unchangedNewerRecords':[],'newVisibleRecords':0}
 consumed=collections.defaultdict(list)
 for x in payload['companies']:
  if x['owner'] not in MANAGERS:summary['review'].append({'id':x['crmId'],'name':x['name'],'reason':'Неизвестный ответственный'});continue
  reason='CRM ID';ids=set(by_crm[x['crmId']]);ex=excluded(x)
  if ids:summary['matchedById']+=1
  elif not ex:
   raw=x['raw'];loc=x['location'];candidates=collections.defaultdict(set)
   for a in aliases(x['name']):
    for id in by_alias[a]:
     if norm(loc['city'])==norm(records[id].get('city')) and loc['city']!='Город не указан':candidates[id].add('Название и город')
   for n in phone_set(joined(raw.get('Телефоны компании'),raw.get('Телефоны контактов'),raw.get('Телефон основного контакта'))):
    for id in by_phone[n]:
     if not loc.get('city') or loc['city']=='Город не указан' or norm(loc['city'])==norm(records[id].get('city')):candidates[id].add('Точный телефон')
   h=host(raw.get('Сайт'))
   if h:
    for id in by_host[h]:
     if norm(loc['city'])==norm(records[id].get('city')) and loc['city']!='Город не указан':candidates[id].add('Сайт и город')
   # A different already linked CRM entity is never silently merged.
   conflicts={id for id in candidates if records[id].get('crmMatches') and x['crmId'] not in {str(m.get('id')) for m in records[id]['crmMatches']}}
   candidates={id:v for id,v in candidates.items() if id not in conflicts}
   entities={records[id].get('key') or records[id].get('id') or id for id in candidates}
   if len(entities)>1 or conflicts:
    summary['review'].append({'id':x['crmId'],'name':x['name'],'reason':'Разные CRM ID / неоднозначное имя: сохранены отдельные карточки','candidates':sorted(set(candidates)|conflicts)})
   if len(entities)>1:candidates={}
   ids=set(candidates)
   if ids:reason='; '.join(sorted(set.union(*candidates.values())));summary['matchedByEvidence']+=1
  if ex:
   summary['excluded'].append({'id':x['crmId'],'name':x['name'],'reason':ex,'existingRecords':sorted(ids)})
   if not ids:continue
  if not ids:
   oid='office-'+str(2_000_000+int(x['crmId']))
   if oid in records:raise ValueError('New record ID collision: '+oid)
   loc=x['location'];r={'id':'bitrix-'+x['crmId'],'officeId':oid,'name':x['name'],'city':loc.get('city') or 'Город не указан','region':loc.get('region') or 'Требует уточнения','district':loc.get('district') or 'Не определён','lat':None,'lon':None,'address':loc.get('address',''),'office':bool(loc.get('address')),'officeType':'Компания из Битрикс24','precision':'Адрес из Битрикс24; координаты офиса не подтверждены','addressStatus':'Адрес из CRM — не проверен' if loc.get('address') else 'Адрес не указан','website':'','source':x.get('url') or '','group':'Компании из Битрикс24','services':['Профиль требует уточнения'],'checked':payload['date'],'visitNote':'Метка условно у центра города; это не координаты офиса. Адрес и приём посетителей уточняйте.','key':'bitrix:'+x['crmId'],'manager':x['owner'],'officePhone':'','generalPhone':'','phone':'','email':'','status':'Не обработан','notes':'','contactSources':[],'crmMatches':[],'fromBitrix':True,'version':1}
   records[oid]=r;ids={oid};reason='Новая компания из выгрузки';summary['addedCompanies']+=1;summary['addedRecords']+=1
  for id in ids:
   r=records[id]
   if max(r.get('bitrixReportDate',''),r.get('bitrixOwnerSource',{}).get('date',''))>payload['date']:summary['unchangedNewerRecords'].append(id);continue
   consumed[id].append(x)
   if len({v['owner'] for v in consumed[id]})>1:raise ValueError('Conflicting CRM owners for one record')
   if ex:r['hiddenReason']=ex
   matches=r.setdefault('crmMatches',[]);previous=next((m for m in matches if str(m.get('id'))==x['crmId']),None);updated=meta(x,payload,reason,previous)
   if previous and previous!=updated and previous not in r.setdefault('crmPreviousMatches',[]):r['crmPreviousMatches'].append(copy.deepcopy(previous))
   r['crmMatches']=[m for m in matches if str(m.get('id'))!=x['crmId']]+[updated]
   raw=x['raw'];r.update(bitrixData=raw,bitrixReportDate=payload['date'],bitrixSource={'file':payload['sourceFile'],'sheet':payload['sheet'],'row':x['row'],'date':payload['date']},bitrixDescription=clean(raw.get('Описание / комментарий')),bitrixLastComment=clean(raw.get('Последний комментарий')),bitrixCommentDate=raw.get('Дата последнего комментария'),bitrixCommentAuthor=raw.get('Автор комментария'),bitrixIndustry=raw.get('Отрасль'),bitrixStatus=raw.get('Статус [UF_CRM_1549960558846]'),bitrixProducts=raw.get('Продукты [UF_CRM_1549961739358]'),bitrixCities=x.get('cities',[]))
   r['crmCheck']='Найдена в отчёте';r['crmReportPeriod']=datetime.date.fromisoformat(payload['date']).strftime('%d.%m.%Y')
   if r.get('manager')!=x['owner']:
    if id in locked:summary['review'].append({'officeId':id,'name':r.get('name',''),'reason':'Ответственный подтверждён руководителем; в CRM другой ответственный','localManager':r.get('manager'),'crmOwner':x['owner']})
    else:summary['managerChanges'].append({'officeId':id,'name':r['name'],'before':r.get('manager'),'after':x['owner'],'crmId':x['crmId']});r['manager']=x['owner']
   # CRM contacts remain linked to people; only company-level blanks auto-fill portal fields.
   for field,value in [('website',website(raw.get('Сайт'))),('generalPhone',clean(raw.get('Телефоны компании'))),('email',clean(raw.get('E-mail компании')))]:
    if value and not r.get(field) and field not in edited[id]:r[field]=value
   loc=x['location']
   if r.get('fromBitrix'):r['name']=x['name']
   if r.get('city') in ('','Город не указан',None) and loc.get('city')!='Город не указан':r['city']=loc['city'];r['citySource']='Выгрузка Битрикс24 от '+payload['date']
   if r.get('region') in ('','Требует уточнения',None):r['region']=loc.get('region') or 'Требует уточнения'
   if r.get('district') in ('','Не определён',None):r['district']=loc.get('district') or 'Не определён'
   if not r.get('address') and loc.get('address'):
    r['address']=loc['address'];r['addressStatus']='Адрес из CRM — не проверен';r['office']=True
   if r.get('lat') is None and loc.get('lat') is not None and norm(r.get('city'))==norm(loc.get('city')) and id not in centres:centres[id]={'city':loc['city'],'region':loc['region'],'lat':loc['lat'],'lon':loc['lon'],'source':'Справочник города; город указан в Битрикс24','approximate':True}
   if r.get('services') in (None,[],['Профиль требует уточнения'],['Услуги требуют уточнения']) and clean(raw.get('Отрасль')):r['services']=[clean(raw['Отрасль'])]
   if scope is not None:
    if r.get('hiddenReason'):scope.discard(id)
    elif id not in old_ids and visible(r,centres):scope.add(id);summary['newVisibleRecords']+=1
 changes={id:{k:v for k,v in r.items() if k!='version' and (id not in before or before[id].get(k)!=v)} for id,r in records.items() if id not in before or r!=before[id]}
 summary['updatedRecords']=sum(id in before for id in changes);summary['newVisibleRecords']=sum(id not in old_ids and visible(records[id],centres) for id in changes)
 summary['recordsAfter']=len(records);summary['managerChangesCount']=len(summary['managerChanges']);summary['excludedCount']=len(summary['excluded']);summary['reviewCount']=len(summary['review']);summary['visibleAfter']=sum((scope is None or id in scope) and visible(r,centres) for id,r in records.items())
 return records,changes,scope,centres,summary

CLIENT_DETAILS_MODE='client-details-only'
CLIENT_COMPANY_FIELDS={'address','website','phone','email'}

def details_plan(c,payload,app_dir):
 """Refresh only client information and CRM links; protect workflow fields and ambiguous matches."""
 before={id:dict(json.loads(data),version=version) for id,data,version in c.execute('SELECT id,data,version FROM records')}
 records=copy.deepcopy(before);scope,centres=initial_workspace(c,app_dir)
 by_id=collections.defaultdict(list);by_alias=collections.defaultdict(set);by_phone=collections.defaultdict(set);by_host=collections.defaultdict(set);by_email=collections.defaultdict(set)
 edited=collections.defaultdict(set)
 for oid,value in c.execute('SELECT record_id,changes FROM history'):
  try:edited[oid].update(set(json.loads(value))&EDITABLE)
  except (ValueError,TypeError):continue
 def index(oid,r):
  owners=r.get('crmMatches') or []
  for m in owners:
   if str(m.get('id','')).isdigit():by_id[str(m['id'])].append((oid,m))
  for tok in set().union(*(aliases(x) for x in [r.get('name'),r.get('brandName'),*(m.get('name') for m in owners)])):by_alias[tok].add(oid)
  for tok in phone_set(joined(r.get('generalPhone'),r.get('officePhone'),r.get('phone'),*(m.get('phone') for m in owners))):by_phone[tok].add(oid)
  if (tok:=host(r.get('website'))):by_host[tok].add(oid)
  for tok in contacts.values(r.get('email'),email=True):by_email[tok].add(oid)
 for oid,r in records.items():index(oid,r)
 raw_allowed=payload.get('allowedNewIds',[])
 ids={x['crmId'] for x in payload['companies']}
 if not isinstance(raw_allowed,list) or any(not isinstance(i,str) or i not in ids for i in raw_allowed) or len(raw_allowed)!=len(set(raw_allowed)):
  raise ValueError('Некорректный список согласованных новых ID')
 allow=set(raw_allowed)
 validated=[];hosts=set();incoming_alias=collections.defaultdict(set);incoming_phone=collections.defaultdict(set);incoming_host=collections.defaultdict(set);incoming_email=collections.defaultdict(set)
 for x in payload['companies']:
  i=x['crmId'];name=x.get('name');owner=x.get('owner');raw=x.get('companyFields');cf=x.get('contactFields')
  if not re.fullmatch(r'[1-9]\d{0,19}',i) or not isinstance(name,str) or not 1<=len(name.strip())<=10000 or not isinstance(owner,str) or not 1<=len(owner.strip())<=200 or type(x.get('row')) is not int or x['row']<2:
   raise ValueError('Некорректные данные карточки компании')
  for fields,keys in [(raw,CLIENT_COMPANY_FIELDS),(cf,set(contacts.FIELDS))]:
   if not isinstance(fields,dict) or set(fields)-keys or any(not isinstance(v,str) or len(v)>100000 for v in fields.values()):
    raise ValueError('Файл содержит неподдерживаемые поля клиента')
  u=urlsplit(x.get('url',''));h=u.hostname or ''
  if u.scheme!='https' or not h.endswith('.bitrix24.ru') or u.netloc!=h or u.path.rstrip('/')!='/crm/company/details/'+i or u.query or u.fragment:
   raise ValueError('Некорректная ссылка на карточку Битрикс24')
  hosts.add(h);validated.append((x,raw,cf,h));an=aliases(name)
  p=phone_set(joined(raw.get('phone'),cf.get('Телефоны контактов'),cf.get('Телефон основного контакта')));wh=host(raw.get('website'))
  for v in an:incoming_alias[v].add(i)
  for v in p:incoming_phone[v].add(i)
  if wh:incoming_host[wh].add(i)
  for v in contacts.values(raw.get('email'),email=True):incoming_email[v].add(i)
 if len(hosts)>1:raise ValueError('В одном файле разрешён один портал Битрикс24')
 summary={'source':payload['sourceFile'],'date':payload['date'],'reportCompanies':len(ids),'matchedById':0,'matchedByEvidence':0,'managerChangesCount':0,'managerChanges':[],'addedCompanies':0,'addedRecords':0,'updatedRecords':0,'newVisibleRecords':0,'review':[],'excluded':[],'eligibleNewCompanies':[],'unchangedNewerRecords':[],'updatedLinks':0,'contactCompaniesCount':0}
 for x,raw,cf,h in validated:
  i=x['crmId'];name=x['name'];owner=x['owner'];ex=excluded(x);ref=by_id.get(i,[])
  if ref:summary['matchedById']+=1
  if not ref and not ex:
   # New CRM links require at least two unique, independent pieces of evidence on both sides.
   name_ids=set().union(*(by_alias[v] for v in aliases(name)))
   name_peers=set().union(*(incoming_alias[v] for v in aliases(name)))
   wh=host(raw.get('website'))
   direct_phones=phone_set(raw.get('phone'))
   mail=contacts.values(raw.get('email'),email=True)
   ph_ids=set().union(*(by_phone[v] for v in direct_phones if incoming_phone[v]=={i} and len(by_phone[v])==1))
   em_ids=set().union(*(by_email[v] for v in mail if incoming_email[v]=={i} and len(by_email[v])==1))
   web_ids=by_host[wh] if wh and incoming_host[wh]=={i} and len(by_host[wh])==1 else set()
   evidence=name_ids&(web_ids|(ph_ids&em_ids))
   conflicting=(web_ids|ph_ids|em_ids)-evidence
   if len(evidence)==1 and len(name_ids)==1 and name_peers=={i} and not conflicting:
    oid=next(iter(evidence));r=records[oid]
    if not r.get('crmMatches') and not r.get('hiddenReason') and (scope is None or oid in scope) and visible(r,centres) and (r.get('bitrixReportDate') or '')<=payload['date']:
     m={'id':i,'owner':owner,'matchReason':'Уникальные название и сайт или название, телефон и почта'}
     r['crmMatches']=[m];ref=[(oid,m)];summary['matchedByEvidence']+=1
  if not ref:
   # Require positive review for creating a new record; a plausible pre-existing match is never silently linked or duplicated.
   an=aliases(name);p=phone_set(joined(raw.get('phone'),cf.get('Телефоны контактов'),cf.get('Телефон основного контакта')));wh=host(raw.get('website'))
   mail=contacts.values(raw.get('email'),email=True)
   candidates=set().union(*(by_alias[v] for v in an),*(by_phone[v] for v in p),*(by_email[v] for v in mail),by_host[wh] if wh else set())
   peers=set().union(*(incoming_alias[v] for v in an),*(incoming_phone[v] for v in p),*(incoming_email[v] for v in mail),incoming_host[wh] if wh else set())-{i}
   if ex or owner not in MANAGERS:
    summary['excluded'].append({'id':i,'name':name,'reason':ex or 'Новый клиент вне четырёх менеджеров'});continue
   if candidates or peers:
    summary['review'].append({'id':i,'name':name,'reason':'Возможный дубль по названию, телефону, почте или сайту: нужно проверить вручную','candidates':sorted(candidates),'crmIds':sorted(peers)});continue
   if len(an)==0:
    summary['review'].append({'id':i,'name':name,'reason':'Короткое название: не удалось проверить дубли'});continue
   oid='office-'+str(2_000_000+int(i))
   if oid in records:
    summary['review'].append({'id':i,'name':name,'reason':'Внутренний ID уже занят'});continue
   summary['eligibleNewCompanies'].append({'id':i,'name':name,'owner':owner,'url':x['url']})
   if i not in allow:continue
   match={'id':i,'owner':owner}
   r={'id':'bitrix-'+i,'officeId':oid,'name':name,'city':'Город не указан','region':'Требует уточнения','district':'Не определён','lat':None,'lon':None,'address':'','office':False,'officeType':'Компания из Битрикс24','addressStatus':'Адрес не указан','website':'','group':'Компании из Битрикс24','services':['Профиль требует уточнения'],'key':'bitrix:'+i,'manager':owner,'officePhone':'','generalPhone':'','phone':'','email':'','status':'Не обработан','notes':'','contactSources':[],'crmMatches':[match],'fromBitrix':True,'version':1}
   records[oid]=r;ref=[(oid,match)];summary['addedCompanies']+=1;summary['addedRecords']+=1
   if scope is not None and visible(r,centres):scope.add(oid)
   if visible(r,centres):summary['newVisibleRecords']+=1
  obs=contacts.observation(cf,contacts.source(payload,x['row']))
  if obs:summary['contactCompaniesCount']+=1
  for oid,m in ref:
   r=records[oid]; prior=m.get('clientDetailsSource') or {};old_url=urlsplit(m.get('url') or '')
   old_host=old_url.hostname or ''
   if old_host and old_host!=h:
    summary['review'].append({'id':i,'name':name,'reason':'Связь указывает на другой портал Битрикс24','candidates':[oid]});continue
   if max(prior.get('date',''),r.get('bitrixReportDate','') or '')>payload['date']:
    summary['unchangedNewerRecords'].append(oid);continue
   if m.get('url')!=x['url']:summary['updatedLinks']+=1
   m.update(name=name,url=x['url'],clientDetailsSource=contacts.source(payload,x['row']))
   m['phone']=contacts.merge(m.get('phone'),raw.get('phone'))
   m['email']=contacts.merge(m.get('email'),raw.get('email'),email=True)
   if not m.get('sourceFile'):
    m.update(sourceFile=payload['sourceFile'],sheet=payload['sheet'],row=x['row'],period=datetime.date.fromisoformat(payload['date']).strftime('%d.%m.%Y'))
   idx=next(j for j,v in enumerate(r['crmMatches']) if v is m)
   r['crmMatches'][idx]=m=contacts.attach(m,obs)
   for field,value in [('website',website(raw.get('website'))),('generalPhone',clean(raw.get('phone'))),('email',clean(raw.get('email')))]:
    if value and not r.get(field) and field not in edited[oid]:r[field]=value
   if raw.get('address') and not r.get('address'):
    r.update(address=raw['address'],addressStatus='Адрес из CRM — не проверен',office=True)
  if ref and (ref[0][0] not in before or not before[ref[0][0]].get('crmMatches')):index(ref[0][0],records[ref[0][0]])
 changes={id:{k:v for k,v in r.items() if k!='version' and (id not in before or before[id].get(k)!=v)} for id,r in records.items() if id not in before or r!=before[id]}
 summary.update(updatedRecords=sum(id in before for id in changes),recordsAfter=len(records),reviewCount=len(summary['review']),excludedCount=len(summary['excluded']),eligibleNewCompaniesCount=len(summary['eligibleNewCompanies']))
 return records,changes,scope,centres,summary

def skip_trashed(c,payload):
 """A removed branch client cannot be re-created by its exact portal/CRM identity."""
 if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='client_trash'").fetchone():return payload,[]
 archived_ids=set();archived_crm=set()
 for record_id,raw in c.execute('SELECT record_id,data FROM client_trash WHERE restored_at IS NULL'):
  archived_ids.add(record_id);r=json.loads(raw)
  for m in r.get('crmMatches') or []:
   value=str(m.get('id',''))
   if value.isdigit():archived_crm.add(value)
  for field,prefix in [('key','bitrix:'),('id','bitrix-')]:
   v=str(r.get(field,''))
   if v.startswith(prefix) and v[len(prefix):].isdigit():archived_crm.add(v[len(prefix):])
 skipped=[];active=[]
 for x in payload['companies']:
  id=x['crmId']
  if id in archived_crm or 'office-'+str(2_000_000+int(id)) in archived_ids:
   skipped.append(dict(id=id,name=x.get('name',''),reason='Компания в корзине: работает другой филиал'))
  else:active.append(x)
 if not skipped:return payload,[]
 filtered=dict(payload,companies=active)
 if isinstance(payload.get('allowedNewIds'),list):
  blocked={x['id'] for x in skipped}
  filtered['allowedNewIds']=[id for id in payload['allowedNewIds'] if id not in blocked]
 return filtered,skipped

def run(payload,db,app_dir,apply=False):
 if payload.get('format')!='osk-bitrix-company-import-v1':raise ValueError('Unsupported report format')
 mode=payload.get('mode');limited=mode is not None
 if mode not in (None,'responsibles-only','linked-contacts-only','responsibles-and-contacts',CLIENT_DETAILS_MODE):raise ValueError('Unsupported import mode')
 try:report_date=datetime.date.fromisoformat(payload['date'])
 except (ValueError,TypeError,KeyError):raise ValueError('Invalid report date')
 if payload['date']!=report_date.isoformat():raise ValueError('Use an ISO report date')
 if not isinstance(payload.get('companies'),list) or len(payload['companies'])>20000:raise ValueError('Invalid company list')
 ids=[x['crmId'] for x in payload['companies']]
 if len(ids)!=len(set(ids)) or any(not isinstance(id,str) or not id.isdigit() for id in ids):raise ValueError('Duplicate/invalid CRM IDs')
 digest_payload={k:v for k,v in payload.items() if k!='workspaceBootstrap'}
 digest=hashlib.sha256(json.dumps(digest_payload,ensure_ascii=False,sort_keys=True).encode()).hexdigest();db=Path(db)
 if not db.is_file():raise ValueError('Working database not found')
 c=sqlite3.connect(db,timeout=30)
 if apply:c.execute('PRAGMA journal_mode=WAL')
 existing_tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
 if 'records' not in existing_tables:
  c.close();raise ValueError('Working database not found')
 if apply:
  backup=db.parent/'backups'/('before-bitrix-'+payload['date']+'-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d-%H%M%S-%f')+'.sqlite3');backup.parent.mkdir(exist_ok=True)
  with sqlite3.connect(backup) as dest:c.backup(dest)
 try:
  c.execute('BEGIN IMMEDIATE' if apply else 'BEGIN')
  if apply:
   c.execute('CREATE TABLE IF NOT EXISTS workspace_settings(key TEXT PRIMARY KEY,value TEXT NOT NULL)')
   c.execute('CREATE TABLE IF NOT EXISTS bitrix_import_runs(digest TEXT PRIMARY KEY,report_date TEXT NOT NULL,imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,summary TEXT NOT NULL)')
  has_runs=c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='bitrix_import_runs'").fetchone()
  prior=c.execute('SELECT summary FROM bitrix_import_runs WHERE digest=?',(digest,)).fetchone() if has_runs else None
  if prior:c.rollback();c.close();return dict(json.loads(prior[0]),alreadyImported=True)
  payload,trashed=skip_trashed(c,payload)
  if mode=='responsibles-only':records,changes,scope,centres,summary=owners_plan(c,payload)
  elif mode in ('linked-contacts-only','responsibles-and-contacts'):records,changes,scope,centres,summary=contacts_plan(c,payload,mode=='responsibles-and-contacts')
  elif mode==CLIENT_DETAILS_MODE:records,changes,scope,centres,summary=details_plan(c,payload,Path(app_dir))
  else:records,changes,scope,centres,summary=plan(c,payload,Path(app_dir))
  if trashed:
   summary['reportCompanies']=len(ids)
   summary.setdefault('excluded',[]).extend(trashed)
   summary['excludedCount']=len(summary['excluded'])
   summary['trashBlockedCount']=len(trashed)
  if apply:
   actor=('Ответственные Битрикс24 ' if mode=='responsibles-only' else 'Контакты Битрикс24 ' if mode=='linked-contacts-only' else 'Импорт Битрикс24 ')+payload['date'];has_actor='actor' in {r[1] for r in c.execute('PRAGMA table_info(history)')}
   for id,fields in changes.items():
    r=dict(records[id]);version=r.pop('version')
    if c.execute('SELECT 1 FROM records WHERE id=?',(id,)).fetchone():c.execute('UPDATE records SET data=?,version=version+1 WHERE id=?',(json.dumps(r,ensure_ascii=False),id))
    else:c.execute('INSERT INTO records(id,data,version) VALUES(?,?,1)',(id,json.dumps(r,ensure_ascii=False)))
    if has_actor:c.execute('INSERT INTO history(record_id,changes,actor) VALUES(?,?,?)',(id,json.dumps(fields,ensure_ascii=False),actor))
    else:c.execute('INSERT INTO history(record_id,changes) VALUES(?,?)',(id,json.dumps(fields,ensure_ascii=False)))
   if mode==CLIENT_DETAILS_MODE and summary['addedRecords'] and scope is not None:
    c.execute('INSERT OR REPLACE INTO workspace_settings VALUES(?,?)',('visibleIds',json.dumps(sorted(scope),ensure_ascii=False)))
   if not limited:
    for key,value in [('visibleIds',sorted(scope) if scope is not None else None),('cityCentres',centres)]:c.execute('INSERT OR REPLACE INTO workspace_settings VALUES(?,?)',(key,json.dumps(value,ensure_ascii=False)))
   c.execute('INSERT INTO bitrix_import_runs(digest,report_date,summary) VALUES(?,?,?)',(digest,payload['date'],json.dumps(summary,ensure_ascii=False)));c.commit();summary['backup']=str(backup)
  else:c.rollback()
  c.close();return summary
 except Exception:
  c.rollback();raise
 finally:c.close()

def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--payload',type=Path);parser.add_argument('--data-dir',type=Path,default=Path(os.environ.get('DATA_DIR','data')));parser.add_argument('--app-dir',type=Path,default=Path.cwd()/'app');parser.add_argument('--apply',action='store_true');parser.add_argument('--report',type=Path);args=parser.parse_args()
 payload=json.loads(args.payload.read_text() if args.payload else sys.stdin.read());summary=run(payload,args.data_dir/'crm.sqlite3',args.app_dir,args.apply)
 if args.report:args.report.write_text(json.dumps(summary,ensure_ascii=False,indent=2))
 print(json.dumps({k:v for k,v in summary.items() if not isinstance(v,list)},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
