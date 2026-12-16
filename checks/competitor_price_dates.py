"""Price-date provenance through actual competitor routes without network requests."""
import base64
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
fixture_directory = tempfile.TemporaryDirectory()
os.environ.update(DATA_DIR=fixture_directory.name,APP_USER="admin",APP_PASSWORD="price-date-fixture-password",CLOSURE_PRICES_AUTOMATIC="0")
from bs4 import BeautifulSoup
import competitor_catalog as c
import competitor_price_dates as dates


def rows(content, source='install'):
    return c.prices_in(BeautifulSoup(content, 'html.parser'), source)


prices = rows('''
 <time itemprop=dateModified>2026-12-01</time>
 <div class=price_group><i class=price_name>Розница</i><div class=price_matrix_wrapper>
 <div class=price data-currency=RUB data-price-date=2026-12-09><span class=price_value>120</span></div>
 <div class=price data-currency=RUB><span class=price_value>100</span><span class=price_interval>От 10 шт.</span><time class=price-date datetime=2026-12-08></time></div>
 <div class=price data-currency=RUB><span class=price_value>90</span><time itemprop=priceValidUntil>2027-01-01</time><small>Цены указаны за 1 шт.</small></div>
 <div class=price data-currency=RUB><span class=price_value>80</span><small>Дата формирования цены: 07.12.2026</small></div>
 </div></div>
''')
assert [p.get('priceSourceDate') for p in prices] == ['2026-12-09','2026-12-08',None,'2026-12-07']
assert [p['amount'] for p in prices] == ['120.00','100.00','90.00','80.00']
assert prices[1]['condition'] == 'От 10 шт.'
assert not dates.from_mapping({}, {'dateModified':'2026-12-15','updated_at':'2026-12-15','priceValidUntil':'2026-12-30'})
assert not dates.from_mapping({}, {'priceDate':'2026-02-31'})
assert not dates.from_mapping({}, {'priceDate':'2026-12-10', 'priceUpdatedAt':'2026-12-11'})
assert not dates.from_offer_node({}, BeautifulSoup('<div class=offer><div class=recommendation>Дата формирования цены: 13.12.2026</div><div itemtype="https://schema.org/Offer"><time class=price-date>14.12.2026</time></div></div>','html.parser').div)
assert not dates.valid_import_price({'priceSourceDate':'2026-12-09'})
assert dates.valid_import_price({'priceSourceDate':'2026-12-09','priceSourceDateEvidence':'Дата формирования цены: 09.12.2026','priceCheckedAt':'2026-12-16T08:00:00+00:00'})


def auth():
    return {'Authorization':'Basic '+base64.b64encode(b'admin:price-date-fixture-password').decode(),'X-Requested-With':'OSK-Map'}


def plain(price='450'):
    return c.price('Цена на странице',price,currency='RUB')


def raw_put(row):
    # Simulate untouched legacy tables; no new price dates at rest.
    with c.crm_store.connect() as db:
        raw = json.dumps(row['prices'], ensure_ascii=False, sort_keys=True)
        db.execute('UPDATE competitor_products SET payload=? WHERE id=?',(json.dumps(row,ensure_ascii=False),row['id']))
        db.execute('UPDATE competitor_price_history SET checked=?,prices=?,fingerprint=? WHERE product_id=?',(row['checkedAt'],raw,hashlib.sha256(raw.encode()).hexdigest(),row['id']))


import server
client=server.app.test_client()
install=c.BY_SOURCE['install']
oldtime='2026-12-13T04:30:00+00:00'
newtime='2026-12-16T11:00:00+00:00'
rec=c.make(install,install['url']+'catalog/price-date-fixture','Муфта тест даты')
rec.update(checkedAt=oldtime,detailCheckedAt=oldtime,prices=[plain()])
c.save(rec);raw_put(rec)
current=lambda:client.get('/competitors/api/product/'+rec['id'],headers=auth()).get_json()
assert current()['product']['prices'][0]['priceCheckedAt']==oldtime
assert current()['history'][0]['prices'][0]['priceCheckedAt']==oldtime
c.save({**rec,'checkedAt':newtime,'detailCheckedAt':None,'prices':[plain('500')]})
assert current()['product']['prices'][0] == dict(plain(),priceCheckedAt=oldtime),'updated listing must not re-date saved detail price'
assert len(current()['history'])==1

c.save({**rec,'checkedAt':newtime,'detailCheckedAt':newtime,'prices':[plain()]})
assert current()['product']['prices'][0]['priceCheckedAt']==newtime
assert current()['history'][0]['prices'][0]['priceCheckedAt']==oldtime
assert len(current()['history'])==1,'re-checking same amount is not a new price event'

manual={**rec,'checkedAt':newtime,'detailCheckedAt':newtime,'prices':[dict(prices[0], priceCheckedAt=oldtime),prices[2]]}
response=client.post('/competitors/api/import',headers=auth(),json={'products':[manual]})
assert response.status_code==200,response.get_data(as_text=True)
product=current()['product']
assert [p['priceCheckedAt'] for p in product['prices']]==[oldtime,newtime]
assert [p.get('priceSourceDate') for p in product['prices']]==['2026-12-09',None]
listed=client.get('/competitors/api/products?provider=install&q=тест+даты',headers=auth()).get_json()
assert listed['products'][0]['prices']==product['prices']
assert current()['history'][0]['prices']==product['prices']
bad={**manual,'prices':[dict(prices[0],priceSourceDate='2026-13-09')]}
assert client.post('/competitors/api/import',headers=auth(),json={'products':[bad]}).status_code==400
assert current()['product']['prices']==product['prices']

install['documentPrices']=True
try:
    # A newer document and older carried quote share a row, not a check time.
    rec.update(prices=[dict(plain(),origin='document',documentId='old')]);raw_put(rec)
    c.save({**rec,'checkedAt':newtime,'detailCheckedAt':newtime,'prices':[dict(plain('500'),origin='document',documentId='new')], 'documentUpdates':['new']})
    data=current()
    assert {p['documentId']:p['priceCheckedAt'] for p in data['product']['prices']} == {'old':None,'new':newtime}
    assert {p['documentId']:p['priceCheckedAt'] for p in data['history'][0]['prices']} == {'old':None,'new':newtime}
finally:
    install.pop('documentPrices')

osk=c.BY_SOURCE['osk']
osk_record=c.make(osk,osk['url']+'catalog/price-date-fixture','Кабель тест')
osk_record.update(prices=[plain()],checkedAt=oldtime)
detail='''<h1>Кабель тест</h1><main class=main-section-block><form id=product>
  <input name=product_id value=123><div id=product-sku><span>830HD</span></div></form></main>'''
fallback=c.details(osk,osk_record,detail)
assert fallback['checkedAt']==oldtime and fallback['prices'][0]['priceCheckedAt']==oldtime
assert c.date_product_prices({**osk_record,'detailCheckedAt':newtime})[0]['priceCheckedAt'] is None
print('PASS: narrow price date extraction, unchanged quote history, old / mixed document provenance, guarded import, details and list API')
