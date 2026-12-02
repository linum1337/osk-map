"""Scoped multi-tier prices, additive PDF offers and safe document identifiers."""
import os,sys,json,tempfile,base64
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as tmp:
 os.environ.update(DATA_DIR=tmp,APP_USER='admin',APP_PASSWORD='network-fixture-password')
 import server,competitor_catalog as c
 from competitor_sources_network import details,listing,allowed,crawl
 from scripts.import_optiktorg_prices import build,read_pdf,fingerprint
 client=server.app.test_client();auth={'Authorization':'Basic '+base64.b64encode(b'admin:network-fixture-password').decode(),'X-Requested-With':'OSK-Map'}
 assert fingerprint('Кабель 1,5 м')==fingerprint('Кабель 1.5 м') and fingerprint('Кабель 1,5 м')!=fingerprint('Кабель 15 м')
 assert c.category('Сплиттер 1x8')=='Пассивные компоненты' and c.category('УПМК-4')=='Арматура и крепёж'
 assert {'volsmart','optiktorg'} <= set(c.BY_SOURCE)
 assert c.PRESENCE['optiktorg']['regions']==['Краснодарский край'] and c.PRESENCE['volsmart']['regions']==['Московская область']
 v=c.BY_SOURCE['volsmart'];url=v['url']+'catalog/mufty_dlya_opticheskogo_kabelya/999/'
 record=c.make(v,url,'Муфта Тестовая')
 html='''<h1>Муфта Тестовая</h1><div class="breadcrumbs"><a>UNRELATED AdapterMenuFixture</a></div><a id="bx_breadcrumb_0">Каталог</a><a id="bx_breadcrumb_1">Муфты</a><div class="catalog_detail"><div class="item_main_info"><div class="article">Артикул V-999</div><div class="item-stock">Есть в наличии</div><div class="brand"><img alt="FixtureBrand"></div><div class="cost prices"><div class="price_name">Базовая цена</div><div class="price">123.45 руб. /шт</div><div class="price_name">Оптовая цена</div><div class="price">102.34 руб. /шт</div><div class="price_name">Цена Партнёрам</div><div class="price_name">По запросу</div></div></div><div class="catalog_item"><div class="cost prices"><div class="price_name">Базовая цена</div><div class="price">99999 руб.</div></div></div></div>'''
 out=details(v,record,html)
 assert [(p['label'],p['amount']) for p in out['prices']]==[('Базовая цена','123.45'),('Оптовая цена','102.34')]
 fetched=list(crawl(v,lambda src,target: '<urlset><url><loc>'+url+'</loc></url></urlset>' if target==v['sitemap'] else html))
 assert len(fetched)==1 and len(fetched[0]['prices'])==2
 assert out['categoryPath']=='Каталог / Муфты' and 'AdapterMenuFixture' not in out['categoryPath']
 assert out['sku']=='V-999' and out['brandDeclaration']=='FixtureBrand' and 'Партнёрам' in out['priceNotes']
 assert '99999' not in json.dumps(out['prices']) and out['availability']=='Есть в наличии'
 from urllib.error import HTTPError
 for retry in ['120','Thu, 01 Jan 1970 00:02:00 GMT']:
  c._REQUEST_AFTER.pop('volsmart',None)
  with patch.object(c,'build_opener') as opener,patch.object(c.time,'monotonic',return_value=100),patch.object(c.time,'time',return_value=0):
   opener.return_value.open.side_effect=HTTPError(url,503,'Busy',{'Retry-After':retry},None)
   try:c.fetch(v,url)
   except HTTPError:pass
   else:raise AssertionError('Expected HTTP rate limit')
   assert c._REQUEST_AFTER['volsmart']>=220
 c._REQUEST_AFTER.pop('volsmart',None)
 assert not allowed(v,v['url']+'catalog/sip/123/') and not allowed(v,v['url']+'catalog/elektrika/123/')
 o=c.BY_SOURCE['optiktorg'];p=c.make(o,o['url']+'product/fixture/','Адаптер SC/UPC ОПТИКТОРГ');p['sku']='FIX-1';p['detailCheckedAt']=c.now()
 rows=[dict(name=p['name'],sku='',group='Адаптеры',qty='20',unit='шт',tiers=[('РРЦ','11,5'),('ОПТ','8,5')],documentId='fixture-components',documentName='fixture-components.pdf',documentSha256='fixture',page=1)]
 products,ambiguous=build(rows,[p]);assert not ambiguous and products[0]['id']==p['id'] and len(products[0]['prices'])==2
 assert 'партия' not in products[0]['prices'][0]['condition'] and '20 шт' in products[0]['prices'][1]['condition']
 assert client.post('/competitors/api/import',headers=auth,json={'products':products}).status_code==200
 # A fresh crawl without document prices cannot erase imported tiers or history.
 refreshed={**p,'prices':[],'checkedAt':'2099-01-01T00:00:00+00:00','properties':{'Материал':'пластик'}};c.save(refreshed)
 got=client.get('/competitors/api/product/'+p['id'],headers=auth).json
 assert len(got['product']['prices'])==2 and len(got['history'])==1
 assert got['product']['checkedAt']!='2099-01-01T00:00:00+00:00' and got['product']['catalogueCheckedAt']=='2099-01-01T00:00:00+00:00'
 # A different document adds a third offer; updating the first preserves the second.
 row2={**rows[0],'documentId':'fixture-cable','documentName':'fixture-cable.pdf','tiers':[('Цена по прайсу','8,0')]}
 added,_=build([row2],[p]);c.save(added[0]);got=client.get('/competitors/api/product/'+p['id'],headers=auth).json;assert len(got['product']['prices'])==3
 updated,_=build([{**rows[0],'tiers':[('РРЦ','12'),('ОПТ','9')]}],[p]);c.save(updated[0]);got=client.get('/competitors/api/product/'+p['id'],headers=auth).json
 assert sorted(x['amount'] for x in got['product']['prices'])==['12.00','8.00','9.00']
 # A contradictory article must not assign a 24-fibre price to the 16-fibre product.
 mismatched={**row2,'name':'Кабель 24 волокна','sku':'FIX-1','identityConflict':True}
 extra,_=build([mismatched],[p]);assert extra[0]['id']!=p['id'] and extra[0]['sourceProductId'].startswith('pdf-') and extra[0]['sku']==''
 assert client.post('/competitors/api/import',headers=auth,json={'products':extra}).status_code==200
 # Legacy document source identifier checks remain strict.
 legacy=c.make(c.BY_SOURCE['anlan'],c.BY_SOURCE['anlan']['priceDocument'],'Legacy fixture');legacy['sourceProductId']='';legacy['prices']=[]
 assert client.post('/competitors/api/import',headers=auth,json={'products':[legacy]}).status_code==400
 # PDF merged-line extraction and units, without bundling real supplier prices.
 fixture=Path(tmp)/'fixture.pdf';fixture.write_bytes(b'fixture')
 class Page:
  def extract_tables(self):return [[['Наименование',None,'Артикул',None,'Кол-во',None,'Цена',None],['','Кабель оптический:', '', '', '', '', '', ''],['','Кабель тест,','SKU-1','SKU-1','100',None,'4,50',None],[None,'продолжение',None,None,None,'100',None,'4,50']]]
 class PDF:
  pages=[Page()]
  def __enter__(self):return self
  def __exit__(self,*args):pass
 with patch('pdfplumber.open',return_value=PDF()):
  parsed=read_pdf(fixture,'cable');assert len(parsed)==1 and parsed[0]['name']=='Кабель тест, продолжение' and parsed[0]['unit']=='м' and parsed[0]['tiers']==[('Цена по прайсу','4,50')]
 print('PASS network suppliers: own multi-tier prices/no related prices, availability/brand, scope, PDF RRP/wholesale simultaneously, document conditions and additive refresh/history, ambiguous articles, stable IDs and merged PDF rows')
