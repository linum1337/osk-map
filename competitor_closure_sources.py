"""Offers scoped to exact closure cards already present in the reference."""
from bs4 import BeautifulSoup
from urllib.parse import urlsplit
from closure_prices import parse as closure_prices,text,now,money,norm
from closure_catalogue import load
SUPPLIERS={'volsip':'Volsip','ssd':'ССД','cav':'Volsip','tdf':'Fibertool','huatel':'Huatel','cableru':'SNR'}
def entry_for(src,url):
 return next((e for e in load()['entries'] if e['url'].rstrip('/')==url.rstrip('/')),None)
def listing(src,url,html):
 from competitor_catalog import make
 entry=entry_for(src,url)
 if not entry:return [],[]
 return [details(src,make(src,url,entry['name'],category_path='Кроссы и боксы' if entry.get('analogueKind')=='terminal' else 'Муфты'),html)],[]
def details(src,record,html):
 entry=entry_for(src,record['url'])
 if not entry:raise ValueError('Unknown closure product')
 soup=BeautifulSoup(html,'html.parser')
 heading=text(soup.select_one('h1') or (soup.select_one('h2') if src['id']=='huatel' else None))
 if not heading or not (norm(entry['name']) in norm(heading) or norm(heading) in norm(entry['name'])):raise ValueError('Different closure product heading')
 if src['id']=='tdf':
  prices=[];scope=soup.select_one('.c-prices')
  for group in scope.select('.c-prices__price') if scope else []:
   label=text(group.select_one('.c-prices__name')).rstrip(':');value=money(text(group.select_one('.c-prices__value')))
   if label and value:prices.append(dict(label=label,amount=value,currency='RUB',unit='шт',tax='',condition=label,sourceText=text(group)))
 else:prices=closure_prices({'name':entry['name'],'supplier':SUPPLIERS[src['id']]},html)
 out={**record,'prices':prices,'checkedAt':now(),'detailCheckedAt':now(),'brandDeclaration':entry.get('brand') or '', 'manufacturerDeclaration':entry.get('manufacturer') or '', 'properties':dict(entry['evidence']['propertyRows'])}
 scopes={'volsip':'.prod_price','cav':'.prod_price','ssd':'.product-aside','tdf':'.item_main_info','huatel':'.product','cableru':'.product'}
 scope=soup.select_one(scopes[src['id']])
 # Stock is read only from the current product, never from recommended goods.
 if scope:
  node=scope.select_one('.stock, .quantity, .availability, .item-stock')
  out['availability']=text(node)
 return out
