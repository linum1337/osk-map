"""Declared manufacturers/brands and verified product links, never inferred origin."""
import json,re
import competitor_closure_match as closure_reference
from urllib.parse import urlsplit
from pathlib import Path
ROOT=Path(__file__).resolve().parent
DATA=json.loads((ROOT/'app/competitors/manufacturer-links.json').read_text())
MAKERS={m['id']:m for m in DATA['manufacturers']}
_VERSION='manufacturer-v9-multipart-closures'
def norm(text):return re.sub(r'[^a-zа-я0-9]','',str(text).casefold().replace('ё','е'))
_ALIASES={}
for maker in MAKERS.values():
 for alias in [maker['name'],*maker.get('aliases',[])]:_ALIASES[norm(alias)]=maker['id']
_ALIASES.update({norm(k):v for k,v in {'МКФ':'mkf','МКЗ Минсккабель':'minsk','Интегра Кабель':'integra','СОЮЗ-КАБЕЛЬ':'integra','СОКК':'socc','СаранскКабель':'sarko','СаранскКабель-Оптика':'sarko','Еврокабель-1':'euro','Старлинк':'starlink','ССД':'ssd','ОСК':'osk'}.items()})
_BRAND_ONLY={norm(x) for x in ['COVLINE','SNR','NTSS','СКО','NETLAN','REXANT','NIKOLAN','NIKOMAX','PROconnect','IT.Rex','Cabeus','Hyperline','LANSET','ОСК','Volsip']}
_COUNTRIES={'китай':'Китай','кнр':'Китай','china':'Китай','россия':'Россия','рф':'Россия','беларусь':'Беларусь','республикабеларусь':'Беларусь'}
# A short brand is recognised only as a separate word, never from an ambiguous cable code.
_SHORT=[('ssd',re.compile(r'(?<![а-яa-z0-9])ССД(?![а-яa-z0-9])',re.I)),('snr',re.compile(r'(?<![a-z0-9])SNR(?![a-z0-9])',re.I))]
for maker in MAKERS.values():
 for alias in maker.get('titleAliases',[]):_SHORT.append((maker['id'],re.compile(r'(?<![а-яa-z0-9])'+re.escape(alias)+r'(?![а-яa-z0-9])',re.I)))
def resolve(value):return _ALIASES.get(norm(value),'')
def declaration(out,key,value):
 value=str(value or '').strip()
 if not value or value.casefold() in ('-','—','не указан','не указано','нет данных','n/a'):return
 key=re.sub(r'[:\s]+',' ',str(key).strip().casefold()).strip()
 if key in ['производитель','изготовитель','завод изготовитель','завод-изготовитель']:
  country=_COUNTRIES.get(norm(value))
  if country:out.update(originCountry=country,originEvidence='supplier-card')
  else:out['manufacturerDeclaration']=value
 elif key in ['бренд','торговая марка','марка производителя']:out['brandDeclaration']=value
 elif key in ['страна производства','страна происхождения','страна изготовитель','страна-изготовитель']:
  out.update(originCountry=_COUNTRIES.get(norm(value),value),originEvidence='supplier-card')

def read_claims(record,soup):
 out=dict(record);provider=record['provider'];roots=[]
 if provider=='lanset':roots=soup.select('.e-product-info.product_card .e-product-features__table')
 elif provider=='nk':roots=soup.select('#tab-additional_information, .woocommerce-product-attributes')
 elif provider=='nag':roots=soup.select('[itemprop="additionalProperty"]')
 elif provider=='osk':roots=soup.select('.main-section-block')
 elif provider=='install':roots=soup.select('.props_list, .item_main_info, .props_list__table')
 elif provider=='yotta':roots=soup.select('.woocommerce-product-attributes, article.node-product')
 elif provider=='pkk':roots=soup.select('.product-page')
 else:roots=soup.select('[itemprop="additionalProperty"]')
 for root in roots:
  rows=[root] if root.get('itemprop')=='additionalProperty' else root.select('tr')
  for row in rows:
   cells=[row.select_one('[itemprop="name"]'),row.select_one('[itemprop="value"]')] if row.get('itemprop')=='additionalProperty' else row.find_all(['th','td'],recursive=False)
   if len(cells)==2 and all(cells):declaration(out,*(e.get_text(' ',strip=True) for e in cells))
 if provider=='yotta':
  for root in roots:
   for label in root.select('.field-label'):
    parent=label.parent;value=parent.select_one('.field-items')
    if value:declaration(out,label.get_text(' ',strip=True),value.get_text(' ',strip=True))
 # Kdds places the current brand outside h1's Product subtree, in its own info panel.
 if provider=='kdds':
  heading=soup.select_one('h1')
  if heading is not None and norm(heading.get_text(' ',strip=True))==norm(record.get('name','')):
   for node in soup.select('.catalog_detail .item_main_info .brand [itemprop="brand"]'):
    if node.find_parent(class_=re.compile(r'recommend|viewed|similar|catalog_item')):continue
    value=node.get('content') or node.get_text(' ',strip=True)
    if value and len(value)<150:declaration(out,'бренд',value);break
 # A product breadcrumb explicitly groups SKP closures by the declared maker.
 if provider=='skp':
  heading=soup.select_one('h1')
  if heading is not None and norm(heading.get_text(' ',strip=True))==norm(record.get('name','')):
   for node in soup.select('a.pathway'):
    match=re.fullmatch(r'Муфты производства\s+(.+)',node.get_text(' ',strip=True),re.I)
    if match and resolve(match[1]):declaration(out,'бренд',match[1]);break
 # Schema manufacturer and brand are separate concepts.
 for key in ['manufacturer','brand']:
  for node in soup.select('[itemprop="'+key+'"]'):
   # Skip widgets/recommendations whose own Product differs from the page title.
   owner=node.find_parent(attrs={'itemtype':re.compile(r'/Product$')})
   heading=(owner.select_one('h1') or owner.select_one('[itemprop="name"]')) if owner else None
   if heading is None or norm(heading.get('content') or heading.get_text(' ',strip=True))!=norm(record.get('name','')):continue
   value=node.get('content') or node.get_text(' ',strip=True)
   if value and len(value)<150:
    declaration(out,'производитель' if key=='manufacturer' else 'бренд',value);break
 return out

def manufacturer_link(record,key):
 # Exact manufacturer articles have priority over series-name matching.
 articles=[]
 for value in [record.get('sku',''),record.get('name',''),str(record.get('url','')).replace('_','-')]:
  articles+=re.findall(r'(?<!\d)\d{6}-\d{5}(?!\d)',str(value))
 urls={DATA['ssdArticles'][a] for a in articles if a in DATA['ssdArticles']}
 if len(urls)==1 and (key=='ssd' or urlsplit(record.get('url','')).hostname in ('ssd.ru','www.ssd.ru')):return 'ssd',next(iter(urls)),'product'
 if not key:return '', '', ''
 title=norm(record.get('name',''));candidates={}
 for entry in DATA['entries']:
  if entry['maker']!=key:continue
  for mark in re.split(r',\s+(?=[А-ЯA-Zа-яa-z])|;',entry['mark']):
   code=norm(mark)
   if len(code)>=3 and code in title:candidates[entry['url']]=entry['kind']
 if len(candidates)==1:
  url=next(iter(candidates));return key,url,candidates[url]
 return key,'',''

def cable_mark_match(record):
 # Only reviewed factory-specific families; shared abbreviations are excluded.
 if record.get('category')!='Оптический кабель' or record.get('originCountry') in ('Китай','China','КНР'):return None
 if re.search(r'[,|]\s*(?:ОК|ОМЗ|ИК|СЛ-|ОР[ПК])',record.get('name',''),re.I):return None
 if re.search(r'зажим|муфт|разъ[её]м|ролик|инструмент|сборк|шнур|лента|колодец|кронштейн|гаситель|тестер|соединител',record.get('name',''),re.I):return None
 fields=[record.get('name',''),record.get('sku','')]
 fields.extend(p.get('label','') for p in record.get('prices',[]) if str(p.get('label','')).startswith('Исполнение:'))
 hits=[]
 for text in fields:
  text=re.sub('[–—−]','-',str(text)).upper()
  text=re.sub(r'(СЛ-ОКМБ)\s+(0[123])',r'\1-\2',text)
  matches=[]
  for rule in DATA.get('cableMarks',[]):
   code=rule['mark'].upper();pattern=re.escape(code).replace(r'\ ',r'\s*')
   for m in re.finditer(r'(?<![А-ЯA-Z0-9])'+pattern+r'(?=$|[^А-ЯA-Z]|НУ\b|НГ\b)',text):matches.append((m.start(),m.end(),rule))
  # A full СЛ-ОКПЦ-Д2к must not also match its shorter parent family.
  hits.extend(r for a,b,r in matches if not any(c<=a and d>=b and d-c>b-a for c,d,_ in matches))
 if len({r['maker'] for r in hits})!=1:return None
 # Different series at the same factory can share a product card; do not pick one.
 urls={r['url'] for r in hits}
 return dict(maker=hits[0]['maker'],url=next(iter(urls)) if len(urls)==1 else '',mark=', '.join(dict.fromkeys(r['mark'] for r in hits)))

def enrich(record):
 out={**record}
 if not out.get('manufacturerVersion'):
  # Earlier JSON-LD imports combined brand with manufacturer: retain it as a brand.
  if out.get('manufacturer') and not out.get('manufacturerDeclaration'):
   out.setdefault('brandDeclaration',out['manufacturer']);out.setdefault('manufacturerPrevious',out['manufacturer'])
  out['manufacturer']=''
 for field in ['manufacturerDeclaration','brandDeclaration','brand']:
  if str(out.get(field,'')).strip().casefold() in ('-','—','не указан','не указано','нет данных','n/a'):out.pop(field,None)
 source_claims={}
 for key,value in (out.get('properties') or {}).items():declaration(source_claims,key,value);declaration(out,key,value)
 # Earlier article-only inference wrote a synthetic factory declaration. A documented
 # different primary family corrects that legacy inference, never an actual source claim.
 family=closure_reference.family_match(out)
 if out.get('manufacturerEvidence')=='official-article' and resolve(out.get('manufacturerDeclaration'))=='ssd' and family and resolve(family['brand'])!='ssd' and not source_claims.get('manufacturerDeclaration') and not out.get('brandDeclaration'):
  out['manufacturerPreviousDerived']=out.pop('manufacturerDeclaration')
 # Derived labels are recalculated; they must not become supplier declarations.
 if out.get('manufacturerEvidence') in ('supplier-title','reference-closure-family','reference-closure-model','supplier-product-code','supplier-category','reference-mark','official-article') and not out.get('brandDeclaration'):
  out.pop('brand',None)
 out['manufacturer']=''
 raw=out.get('manufacturerDeclaration','');brand=out.get('brandDeclaration',out.get('brand',''))
 if norm(raw) in _COUNTRIES:
  out.update(originCountry=_COUNTRIES[norm(raw)],originEvidence='supplier-card');raw='';out.pop('manufacturerDeclaration',None)
 if brand:out['brand']=brand
 maker=resolve(raw) if raw else resolve(brand)
 evidence='supplier-card' if raw or brand else ''
 if not maker and not raw and not brand:
  # Only an explicit factory/brand name in the product title/category is used.
  label=str(out.get('name',''))+' '+str(out.get('categoryPath',''))+' '+str(out.get('sku',''))
  if out.get('category') in ('Муфты','Кроссы и боксы'):label=closure_reference.brand_title(label)
  for alias,key in _ALIASES.items():
   if len(alias)<4:continue
   if alias in norm(label):
    # Require the complete declared alias, not a short cable family code.
    original=next((a for a in [MAKERS[key]['name'],*MAKERS[key].get('aliases',[])] if norm(a)==alias),'')
    if original and re.search(r'(?<![а-яa-z0-9])'+re.escape(original)+r'(?![а-яa-z0-9])',label,re.I):maker=key;break
  if not maker:
   for key,pattern in _SHORT:
    if pattern.search(label):maker=key;break
  if maker:evidence='supplier-title'
 if not maker and not raw and not brand and out.get('provider')=='nag' and re.search(r'/product/\d+\.snr[-.]',out.get('url',''),re.I):
  maker='snr';brand='SNR';evidence='supplier-product-code'
 if out.get('provider')=='osk' and '/kabel-osk/' in out.get('url',''):maker='osk';brand='ОСК';evidence='supplier-category'
 match=cable_mark_match(out) if not raw and (not maker or maker=='altay') else None
 if match and (not maker or maker==match['maker']):
  maker=match['maker'];evidence='reference-mark'
 else:match=None
 closure=closure_reference.match(out) or closure_reference.family_match(out)
 for field in ['closureReferenceUrl','closureReferenceName','closureFamily']:out.pop(field,None)
 if closure:
  closure_key=resolve(closure['brand'])
  compatible=closure_key and (not raw or resolve(raw)==closure_key) and (not brand or resolve(brand)==closure_key) and (not maker or maker==closure_key)
  if compatible:
   maker=closure_key;evidence='reference-closure-family' if closure.get('kind')=='family' else 'reference-closure-model'
   if closure.get('family'):out['closureFamily']=closure['family']
   out.update(closureReferenceUrl=closure['url'],closureReferenceName=closure['name'])
  else:closure=None
 link_record=out
 if out.get('category') in ('Муфты','Кроссы и боксы'):
  link_record={**out,'name':closure_reference.identity_title(out.get('name','')),'sku':closure_reference.identity_title(out.get('sku',''))}
 key,url,kind=manufacturer_link(link_record,maker) if maker or not (raw or brand) else ('','','')
 if closure and closure.get('kind')=='family':url='';kind=''
 if closure and closure.get('kind')!='family' and closure['url'] and MAKERS.get(maker,{}).get('site') and urlsplit(closure['url']).hostname==urlsplit(MAKERS[maker]['site']).hostname:
  url=closure['url'];kind=closure.get('kind','product')

 if match:
  url=match['url'];kind='family' if url else '';out['manufacturerMatchedMark']=match['mark']
 else:out.pop('manufacturerMatchedMark',None)
 if key=='ssd' and url:
  maker=key
  if not closure:evidence='official-article'
 out['manufacturerProductUrl']='';out['brandProductUrl']='';out['manufacturerLinkKind']='';out['brandLinkKind']=''
 if maker:
  m=MAKERS[maker];label=m['name']
  is_brand=m.get('brandOnly') or norm(raw or brand or label) in _BRAND_ONLY or maker=='osk'
  if is_brand:
   out['brand']=brand or raw or label;out['manufacturer']=''
   if url:out.update(brandProductUrl=url,brandLinkKind=kind)
  else:
   out['manufacturer']=label
   if url:out.update(manufacturerProductUrl=url,manufacturerLinkKind=kind)
  out.update(manufacturerKey=maker,manufacturerLabel=label+(' (бренд)' if is_brand else ''),manufacturerEvidence=evidence)
 else:
  if raw and norm(raw) not in _BRAND_ONLY:out['manufacturer']=raw;label=raw;key='declared:'+norm(raw)
  else:
   if not brand and raw:brand=raw
   # Explicit private labels in the supplier title remain brands, not named factories.
   if not brand:
    for value in ['COVLINE','NTSS','NETLAN','REXANT','NIKOLAN','NIKOMAX','PROconnect','Hyperline','Cabeus','LANSET']:
     if re.search(r'(?<![a-zа-я0-9])'+re.escape(value)+r'(?![a-zа-я0-9])',closure_reference.identity_title(out.get('name','')),re.I):brand=value;break
   out['brand']=brand;label=(brand+' (бренд)') if brand else 'Не указан';key='brand:'+norm(brand) if brand else 'unknown'
  out.update(manufacturerKey=key,manufacturerLabel=label,manufacturerEvidence=evidence)
 if out.get('brand') and out.get('provider')=='nag' and resolve(out['brand'])=='snr':out.update(brandProductUrl=out['url'],brandLinkKind='product')
 if maker=='osk' and out.get('provider')=='osk' and '/kabel-osk/' in out.get('url',''):out.update(brandProductUrl=out['url'],brandLinkKind='family')
 out['manufacturerAliases']=[MAKERS[maker]['name'],*MAKERS[maker].get('aliases',[])] if maker else []
 out['manufacturerVersion']=_VERSION
 return out
