import os,sys,tempfile,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from bs4 import BeautifulSoup
import competitor_catalog as c
from competitor_sources_extended import component_offer,details
s=c.BY_SOURCE['component'];p=c.make(s,s['url']+'current','Шасси MCRC19-14PS')
def page(own=True):return '<div itemscope itemtype="https://schema.org/Product"><h1>Шасси MCRC19-14PS</h1>'+('<div itemprop=offers itemscope itemtype="https://schema.org/Offer"><meta itemprop=price content=8648><meta itemprop=priceCurrency content=RUB></div>' if own else '')+'<div class=recommendations itemscope itemtype="https://schema.org/Product"><h2 itemprop=name>Другой товар</h2><div itemprop=offers itemscope itemtype="https://schema.org/Offer"><meta itemprop=price content=99999><meta itemprop=priceCurrency content=RUB></div></div></div>'
assert component_offer(p,BeautifulSoup(page(),'html.parser'))[0]['amount']=='8648.00'
assert not component_offer(p,BeautifulSoup(page(False),'html.parser'))
assert not component_offer(p,BeautifulSoup(page().replace('<meta itemprop=priceCurrency content=RUB>','',1),'html.parser')),'A foreign nested currency is not the current offer currency'
assert not component_offer({**p,'name':'Другой товар'},BeautifulSoup(page(),'html.parser')),'A recommendation without current item identity must not become the page offer'
result=details(s,p,page());assert result['prices'][0]['amount']=='8648.00' and result['detailPriceEvidence']=='own-product-offer'
with tempfile.TemporaryDirectory() as tmp:
 os.environ['DATA_DIR']=tmp;Path(tmp).mkdir(exist_ok=True);c.crm_store.init();c.init();c.save(result);c.save(p)
 with c.crm_store.connect() as db:current=json.loads(db.execute('select payload from competitor_products where id=?',(p['id'],)).fetchone()[0]);assert current['prices']==result['prices'] and current['checkedAt']==result['checkedAt']
 c.save({**p,'priceText':'Цена по запросу'})
 with c.crm_store.connect() as db:assert not json.loads(db.execute('select payload from competitor_products where id=?',(p['id'],)).fetchone()[0])['prices']
print('PASS Component: own exact schema Offer, no recommendation price, explicit currency, proven price timestamp retained and request-only listing respected')
