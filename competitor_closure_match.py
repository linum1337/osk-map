"""Exact closure models from the maintained reference; no supplier-to-factory guessing."""
import json,re,unicodedata
from pathlib import Path
ROOT=Path(__file__).resolve().parent
ENTRIES=json.loads((ROOT/'app/references/closures/closures.json').read_text())['entries']+json.loads((ROOT/'app/competitors/manufacturer-links.json').read_text()).get('closureModels',[])
_VISUAL=str.maketrans('ABCEHKMOPTXY','АВСЕНКМОРТХУ')
def code_text(value):
 text=unicodedata.normalize('NFKC',str(value)).upper().replace('Ё','Е')
 text=re.sub('[–—−]','-',text).translate(_VISUAL)
 text=re.sub(r'(?<=\))(?=МИНИ\b)',' ',text)
 return re.sub(r'\s*([/-])\s*',r'\1',text)
_CODE=re.compile(r'(?<![А-ЯA-Z0-9])((?:МОКС\s+)?[А-ЯA-Z]{2,12}[А-ЯA-Z0-9]*(?:(?:[-/][А-ЯA-Z0-9]+)|(?:\([А-ЯA-Z0-9]{1,4}\)))+)(?![А-ЯA-Z0-9./-])')
_SKIP={'IP','КС','КК','КТ','КУ','КДЗС','КД','ГОСТ'}
def models(name):
 result=[]
 for m in _CODE.finditer(code_text(name)):
  code=m[1];prefix=re.split(r'[-/(]',code)[0]
  if prefix not in _SKIP and not prefix.endswith('КС') and (any(c.isdigit() for c in code) or code.startswith(('SNR-','SНR-','МОГ-','МТОК-'))):result.append(code)
 return result
def identity_title(value):
 """Exclude replacement claims and parenthetical alternate models, not code variants."""
 text=re.split(r'\b(?:аналог\w*|совместим\w*|замен\w*|analog\w*|compatible|replacement)\b',str(value),maxsplit=1,flags=re.I)[0]
 spans=[];stack=[]
 for i,char in enumerate(text):
  if char=='(':stack.append(i)
  elif char==')' and stack:
   start=stack.pop()
   if not stack and models(text[:start]) and models(text[start+1:i]):spans.append((start,i+1))
 for start,end in reversed(spans):text=text[:start]+' '+text[end:]
 return text

def primary_models(value):return models(identity_title(value))[:1]

INDEX={};BY_URL={}
for entry in ENTRIES:
 BY_URL.setdefault(entry['url'].rstrip('/'),[]).append(entry)
 for model in primary_models(entry['name']):INDEX.setdefault(model,[]).append(entry)
_ACCESSORY=re.compile(r'^(?:комплект|набор|кассет|кронштейн|креп[её]ж|зажим|герметик|манжет|уплотн|держател|ввод|гильз|пластин|инструмент|заглуш)',re.I)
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
