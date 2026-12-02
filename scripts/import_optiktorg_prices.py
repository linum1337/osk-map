"""Read both Optiktorg PDF tables and prepare additive competitor import JSON.
Usage: python scripts/import_optiktorg_prices.py --components FILE --cable FILE --catalogue JSON --output JSON --utp-unit coil
PDF support: pip install pdfplumber. No prices or document snapshots are bundled in source.
"""
import argparse,hashlib,json,re,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import competitor_catalog as c

def text(value):return ' '.join(str(value or '').split())
def amount(value):
 value=text(value).replace(' ','').replace(',','.').rstrip('*')
 return value if re.fullmatch(r'\d+(?:\.\d+)?',value) and float(value)>0 else ''
def fingerprint(value):
 value=value.casefold().replace('оптикторг','').replace('ё','е')
 value=value.translate(str.maketrans('авекмнорстух','abekmhopctyx'))
 # Decimal punctuation is significant: 1.5 m and 15 m must never share an identity.
 value=re.sub(r'(?<=\d)[.,](?=\d)','decimal',value)
 return re.sub(r'[^a-zа-я0-9]','',value)

def read_pdf(path,kind,utp_unit=None):
 import pdfplumber
 path=Path(path);digest=hashlib.sha256(path.read_bytes()).hexdigest();rows=[];group=''
 with pdfplumber.open(path) as pdf:
  for page_no,page in enumerate(pdf.pages,1):
   tables=page.extract_tables()
   if len(tables)!=1:raise ValueError('Expected one price table on page '+str(page_no))
   table=tables[0]
   if kind=='components':
    for row in table:
     if len(row)!=5:raise ValueError('Unexpected component columns')
     name,qty,rrp,_,wholesale=map(text,row)
     if amount(rrp) and amount(wholesale):
      if not name or not qty.isdigit():raise ValueError('Invalid component identity/quantity')
      rows.append(dict(name=name,sku='',group=group,qty=qty,unit='шт',tiers=[('РРЦ',rrp),('ОПТ',wholesale)],page=page_no))
     elif name and not name.startswith('Наименование'):group=name
   else:
    chunks=[];current=[]
    for row in table:
     if len(row)!=8:raise ValueError('Unexpected cable columns')
     if row[0] is not None:
      if current:chunks.append(current)
      current=[row]
     else:current.append(row)
    if current:chunks.append(current)
    for chunk in chunks:
     name=' '.join(text(r[1] if r[0] in ('',None) else r[0]) for r in chunk).strip()
     if name.startswith('Наименование'):continue
     values=list(dict.fromkeys(text(v) for r in chunk for v in r[6:8] if text(v)))
     if not values:group=name;continue
     if len(values)!=1 or not amount(values[0]):raise ValueError('Ambiguous price row: '+name)
     primary=next((text(r[2]) for r in chunk if text(r[2])),None)
     sku=primary or ' '.join(dict.fromkeys(text(r[3]) for r in chunk if text(r[3])))
     quantities=list(dict.fromkeys(text(v) for r in chunk for v in r[4:6] if text(v)))
     if len(quantities)>1:raise ValueError('Ambiguous quantity: '+name)
     qty=quantities[0] if quantities else ''
     utp='витая пара' in name.lower()
     if utp and utp_unit is None:raise ValueError('UTP price unit must be explicitly specified')
     unit=('бухта 305 м' if utp_unit=='coil' else 'м' if utp_unit=='meter' else '') if utp else 'м' if group.startswith('Кабель') else 'шт'
     row=dict(name=name,sku=sku,group=group,qty=qty,unit=unit,tiers=[('Цена по прайсу',values[0])],page=page_no)
     # Preserve the source's contradictory article separately; never use it to identify another cable.
     if 'ОТ-ОКСН-24' in name and 'ОТ-ОКСН-16' in sku or '16xG.652D-3кН' in name and 'G.657' in sku:row['identityConflict']=True
     if '*' in values[0]:row['promotion']=True
     rows.append(row)
 for row in rows:row.update(documentId='optiktorg-'+kind,documentName=path.name,documentSha256=digest)
 return rows

def build(rows,catalogue):
 src=c.BY_SOURCE['optiktorg'];by_sku={};by_name={};by_pdf={};result={};ambiguous=[]
 for p in catalogue:
  if p.get('sku'):by_sku.setdefault(fingerprint(p['sku']),[]).append(p)
  by_name.setdefault(fingerprint(p['name']),[]).append(p)
 for row in rows:
  key=fingerprint(row['name']);candidates=by_name.get(key,[])
  if not candidates and row['sku'] and not row.get('identityConflict'):candidates=by_sku.get(fingerprint(row['sku']),[])
  if len(candidates)==1:p=dict(candidates[0]);p['prices']=[]
  else:
   if len(candidates)>1:ambiguous.append(row['name'])
   stable=hashlib.sha256(key.encode()).hexdigest()[:24];p=c.make(src,'https://optiktorg.ru/shop/',row['name'],category_path=row['group'])
   p.update(sourceProductId='pdf-'+stable,id=c.product_id(src,p['url'],'pdf-'+stable),sku='' if row.get('identityConflict') else row['sku'],sourceLinkLabel='Каталог поставщика',availability='')
  pid=by_pdf.get(key,p['id']);by_pdf[key]=pid
  if pid not in result:result[pid]={**p,'prices':[],'documentUpdates':[],'properties':dict(p.get('properties',{})),'detailCheckedAt':c.now(),'checkedAt':c.now()}
  p=result[pid]
  if row['documentId'] not in p['documentUpdates']:p['documentUpdates'].append(row['documentId'])
  p['properties']['Прайс: '+row['documentName']]='Страница '+str(row['page'])
  if row.get('identityConflict'):p['properties']['Прайс: артикул и описание']='В описании: '+row['name']+'; в графе «Артикул»: '+row['sku']
  if 'ОПТИКТОРГ' in row['name']+' '+row['group']:p['brandDeclaration']='ОПТИКТОРГ'
  for label,value in row['tiers']:
   condition=[]
   if row['qty'] and label!='РРЦ':condition.append('Оптовая партия: '+row['qty']+' '+('бухты по 305 м' if row['unit']=='бухта 305 м' else row['unit']))
   if not row['unit']:condition.append('Единица цены требует уточнения; метраж в наименовании — 305 м')
   if row.get('promotion'):condition.append('Цена по акции')
   condition.extend([row['documentName'],'стр. '+str(row['page'])])
   offer=c.price(label,amount(value),unit=row['unit'],condition=' · '.join(condition),currency='RUB')
   if not offer:raise ValueError('Invalid document amount')
   offer.update(origin='document',documentId=row['documentId'],documentName=row['documentName'],documentSha256=row['documentSha256'],documentPage=row['page'])
   p['prices'].append(offer)
 return list(result.values()),ambiguous

def main():
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--components',required=True);ap.add_argument('--cable',required=True);ap.add_argument('--catalogue',required=True);ap.add_argument('--output',required=True);ap.add_argument('--utp-unit',choices=['coil','meter','unspecified'],required=True);args=ap.parse_args()
 rows=read_pdf(args.components,'components')+read_pdf(args.cable,'cable',args.utp_unit)
 products,ambiguous=build(rows,json.loads(Path(args.catalogue).read_text()))
 Path(args.output).write_text(json.dumps({'products':products},ensure_ascii=False,indent=2));print(json.dumps({'rows':len(rows),'products':len(products),'tiers':sum(len(p['prices']) for p in products),'ambiguous':len(ambiguous)},ensure_ascii=False))
if __name__=='__main__':main()
