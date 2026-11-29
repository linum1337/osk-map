"""Exact closure models from the maintained reference; no supplier-to-factory guessing."""
import json,re,unicodedata
from pathlib import Path
ROOT=Path(__file__).resolve().parent
REFERENCE=json.loads((ROOT/'app/references/closures/closures.json').read_text())['entries']
LINKS=json.loads((ROOT/'app/competitors/manufacturer-links.json').read_text())
ENTRIES=REFERENCE+LINKS.get('closureModels',[])
_VISUAL=str.maketrans('ABCEHKMOPTXY','АВСЕНКМОРТХУ')
def code_text(value):
 text=unicodedata.normalize('NFKC',str(value)).upper().replace('Ё','Е')
 text=re.sub('[–—−]','-',text).translate(_VISUAL)
 text=re.sub(r'(?<=\))(?=МИНИ\b)',' ',text)
 return re.sub(r'\s*([/-])\s*',r'\1',text)
_CODE=re.compile(r'(?<![А-ЯA-Z0-9])((?:МОКС\s+)?[А-ЯA-Z]{2,12}[А-ЯA-Z0-9]*(?:(?:[-/][А-ЯA-Z0-9]+)|(?:\([А-ЯA-Z0-9]{1,4}\)))+)(?![А-ЯA-Z0-9./-])')
_HEAD=re.compile(r'(?<![А-ЯA-Z0-9])(?:МОКС\s+)?[А-ЯA-Z]{2,12}[А-ЯA-Z0-9]*(?:[-/][А-ЯA-Z0-9]+)+')
_SKIP={'IP','КС','КК','КТ','КУ','КДЗС','КД','ГОСТ'}
def models(name):
 result=[]
 for m in _CODE.finditer(code_text(name)):
  code=m[1];prefix=re.split(r'[-/(]',code)[0]
  if prefix not in _SKIP and not prefix.endswith('КС') and (any(c.isdigit() for c in code) or code.startswith(('SNR-','SНR-','МОГ-','МТОК-'))):result.append(code)
 return result
def brand_title(value):return re.split(r'\b(?:аналог\w*|совместим\w*|замен\w*|analog\w*|compatible|replacement)\b',str(value),maxsplit=1,flags=re.I)[0]

def identity_title(value):
 """Exclude replacement claims and parenthetical alternate models, not code variants."""
 text=brand_title(value)
 spans=[];stack=[]
 for i,char in enumerate(text):
  if char=='(':stack.append(i)
  elif char==')' and stack:
   start=stack.pop()
   if not stack and _HEAD.search(code_text(text[:start])) and _HEAD.search(code_text(text[start+1:i])):spans.append((start,i+1))
 for start,end in reversed(spans):text=text[:start]+' '+text[end:]
 return text

def primary_models(value):return models(identity_title(value))[:1]

INDEX={};BY_URL={}
for entry in ENTRIES:
 BY_URL.setdefault(entry['url'].rstrip('/'),[]).append(entry)
 for model in primary_models(entry['name']):INDEX.setdefault(model,[]).append(entry)
FAMILIES={}
for entry in ENTRIES:
 if not entry.get('brand'):continue
 for model in primary_models(entry['name']):
  family=None
  if entry['brand']=='Volsip':family=re.match(r'(МВОТ-\d{4}|ОКМ-\d{4}|МВОТ-(?:84|108|144|216))(?=[-/(]|$)',model)
  elif entry['brand']=='ССД':family=re.match(r'((?:МТОК|МКО|МПО|МОПГ|МОГ)-[А-ЯA-Z]+\d*)(?=[-/(]|$)',model)
  elif entry['brand']=='INSTALL':family=re.match(r'(МОКС\s+[А-ЯA-Z]{2}-[А-ЯA-Z]\d+)(?=[-/(]|$)',model)
  if family:FAMILIES.setdefault(family[1],[]).append(entry)
for entry in LINKS.get('closureFamilies',[]):FAMILIES.setdefault(code_text(entry['name']),[]).append(entry)

def family_match(record):
 name=str(record.get('name',''))
 if record.get('category') not in ('Муфты','Кроссы и боксы') or _ACCESSORY.search(name):return None
 if not re.search(r'муфта|closure|fosc|мвот|мток|мко|мокс',name,re.I) or re.search(r'для\s+(?:оптических\s+)?муфт',name,re.I):return None
 identity=code_text(identity_title(name));heads=[h for h in _HEAD.finditer(identity) if re.split(r'[-/(]',h[0])[0] not in _SKIP and (any(c.isdigit() for c in h[0]) or h[0].startswith('МОГ-'))]
 if not heads:return None
 token=identity[heads[0].start():]
 candidates=[]
 for token in [token]:
  for family,entries in FAMILIES.items():
   if token==family or token.startswith(tuple(family+c for c in '-/( ')):candidates.extend((family,e) for e in entries)
 if len({e['brand'] for _,e in candidates})!=1:return None
 if not candidates:return None
 # The family identifies a brand, not the full kit, capacity, or exact product URL.
 family,entry=max(candidates,key=lambda x:len(x[0]))
 return dict(brand=entry['brand'],url=entry['url'],name=entry['name'],models=[],kind='family',family=family)

_ACCESSORY=re.compile(r'^(?:комплект|набор|кассет|кронштейн|креп[её]ж|зажим|герметик|манжет|уплотн|держател|ввод|гильз|пластин|инструмент|заглуш|ключ|изолент|фитинг|защитный корпус)',re.I)
def match(record):
 name=str(record.get('name',''))
 if record.get('category') not in ('Муфты','Кроссы и боксы') or _ACCESSORY.search(name) or not re.search(r'муфта|closure|fosc|мвот|мток',name,re.I):return None
 exact=BY_URL.get(str(record.get('url','')).rstrip('/'),[])
 candidates=exact or [entry for model in (primary_models(name) or primary_models(record.get('sku',''))) if not model.startswith(('GJS-','GРJ-','GPJ-','FОSС-','FOSC-')) for entry in INDEX.get(model,[])]
 # Exact whole model tokens, including the full variant; never a shorter family prefix.
 if not candidates:return None
 brands={entry['brand'] for entry in candidates if entry.get('brand')}
 if len(brands)!=1:return None
 brand=next(iter(brands));direct=[entry for entry in candidates if entry.get('kind')!='catalogue'];links=direct or candidates;urls={entry['url'] for entry in links}
 return {'brand':brand,'url':next(iter(urls)) if len(urls)==1 else '', 'name':candidates[0]['name'],'models':models(candidates[0]['name']),'kind':'catalogue' if all(entry.get('kind')=='catalogue' for entry in links) else 'product'}
