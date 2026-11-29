"""Unicode-aware product fragment search and safe text highlight positions."""
import re,unicodedata
from competitor_manufacturers import MAKERS
_VISUAL=str.maketrans('авекмнорстух','abekmhopctyx')
_ALIASES={'osk':'оск','nag':'наг','lanset':'лансет','kn':'кн','ов':'волок','волокно':'волок','волокна':'волок','волокон':'волок','волоконный':'волок','оптика':'опти','оптический':'опти','оптическая':'опти','оптические':'опти','оптического':'опти'}
_ENDINGS=('иями','ями','ами','ого','ему','ыми','ими','ий','ый','ая','ое','ые','ой','ов','ев','ом','ем','ах','ях','ы','и','а','я','у','ю','е','о')
def word_value(raw):
 word=unicodedata.normalize('NFKC',raw).casefold().replace('ё','е');alias=_ALIASES.get(word)
 if alias:word=alias
 elif len(word)>=5 and re.fullmatch('[а-я]+',word):
  for suffix in _ENDINGS:
   if word.endswith(suffix) and len(word)-len(suffix)>=3:word=word[:-len(suffix)];break
 return word.translate(_VISUAL),bool(alias)

def normalized_map(value):
 text=str(value or '');out=[];positions=[]
 for match in re.finditer(r'[^\W_]+',text,re.UNICODE):
  raw=match.group();word,alias=word_value(raw)
  if out:out.append(' ');positions.append((match.start(),match.start()))
  out.extend(word)
  if alias:positions.extend([(match.start(),match.end())]*len(word))
  else:positions.extend([(match.start()+min(i,len(raw)-1),match.start()+min(i+1,len(raw))) for i in range(len(word))])
 return ''.join(out),positions

def normalize(value):return ' '.join(word_value(m.group())[0] for m in re.finditer(r'[^\W_]+',str(value or ''),re.UNICODE))
_STOP={normalize(w) for w in ['и','с','со','для','на','в','по','из']}
def terms(query):return list(dict.fromkeys(w for w in normalize(query).split() if w not in _STOP))[:16]
def fields(record,provider=''):
 values=[('name','Товар',record.get('name','')),('sku','Артикул',record.get('sku','')),('provider','Поставщик',provider),('manufacturer','Производитель',record.get('manufacturer','')),('brand','Бренд',record.get('brand','')),('originCountry','Страна по данным поставщика',record.get('originCountry','')),('category','Категория',record.get('category','')),('categoryPath','Раздел каталога',record.get('categoryPath','')),('availability','Наличие',record.get('availability','')),('description','Описание',record.get('description',''))]
 maker=MAKERS.get(record.get('manufacturerKey'),{});aliases=record.get('manufacturerAliases') or ([maker['name'],*maker.get('aliases',[])] if maker else [])
 if aliases:values.append(('manufacturerAliases','Производитель / бренд',' · '.join(dict.fromkeys(aliases))))
 if record.get('closureFamily'):values.append(('closureFamily','Серия',record['closureFamily']))
 for key,value in (record.get('properties') or {}).items():values.append(('property:'+str(key),'Характеристика',str(key)+': '+str(value)))
 for i,price in enumerate(record.get('prices') or []):
  values.append(('offer:'+str(i),'Исполнение', ' · '.join(str(price.get(k,'')) for k in ['label','sku','condition','availability'] if price.get(k))))
 return [(key,label,str(value)) for key,label,value in values if value]
def document(record,provider=''):
 values=[v for _,_,v in fields(record,provider)];compact=[]
 for value in values:
  for token in re.findall(r'[^\W_]+(?:[-/.,][^\W_]+)+',value,re.UNICODE):compact.append(normalize(token).replace(' ',''))
 sku=normalize(record.get('sku',''))
 if sku:compact.append(sku.replace(' ',''))
 return normalize(' '.join(values))+' '+' '.join(compact),normalize(record.get('name','')),sku
def ranges(value,words):
 normalized,mapping=normalized_map(value);found=[]
 for word in words:
  start=0
  while word and (at:=normalized.find(word,start))>=0:
   found.append((mapping[at][0],mapping[at+len(word)-1][1]));start=at+len(word)
 if words:
  compact=''.join(ch for ch in normalized if ch!=' ');locations=[pos for ch,pos in zip(normalized,mapping) if ch!=' ']
  for word in words:
   if word in normalized:continue
   start=0
   while word and (at:=compact.find(word,start))>=0:
    found.append((locations[at][0],locations[at+len(word)-1][1]));start=at+len(word)
 merged=[]
 for lo,hi in sorted(found):
  if merged and lo<=merged[-1][1]:merged[-1][1]=max(hi,merged[-1][1])
  elif hi>lo:merged.append([lo,hi])
 return merged
def highlights(record,words,provider=''):
 result=[]
 for key,label,value in fields(record,provider):
  spans=ranges(value,words)
  if spans:result.append({'key':key,'label':label,'text':value,'ranges':spans})
 return result


def literal_map(value):
 out=[];positions=[]
 for i,char in enumerate(str(value or '')):
  for char in unicodedata.normalize('NFKC',char).casefold().replace('ё','е').translate(_VISUAL):
   if char in '–—−':char='-'
   if char.isspace():
    if not out or out[-1]==' ':continue
    char=' '
   out.append(char);positions.append((i,i+1))
 if out and out[-1]==' ':out.pop();positions.pop()
 return ''.join(out),positions

def strict_pattern(query):
 parts=literal_map(query)[0].split()
 if not parts or not any(c.isalnum() for c in ''.join(parts)):return ()
 return tuple(re.compile((r'(?<![^\W_])' if part[0].isalnum() else '')+re.escape(part)+(r'(?![^\W_])' if part[-1].isalnum() else '')) for part in dict.fromkeys(parts))

def strict_highlights(record,patterns):
 if not patterns:return []
 result=[];found=set()
 for key,label,value in [('name','Товар',record.get('name','')),('sku','Артикул',record.get('sku',''))]:
  text,mapping=literal_map(value);spans=[]
  for i,pattern in enumerate(patterns):
   for match in pattern.finditer(text):
    found.add(i);spans.append([mapping[match.start()][0],mapping[match.end()-1][1]])
  merged=[]
  for lo,hi in sorted(spans):
   if merged and lo<=merged[-1][1]:merged[-1][1]=max(hi,merged[-1][1])
   else:merged.append([lo,hi])
  if merged:result.append(dict(key=key,label=label,text=str(value),ranges=merged))
 return result if len(found)==len(patterns) else []
