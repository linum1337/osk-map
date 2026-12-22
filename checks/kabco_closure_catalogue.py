"""KABCO: additive entries, verified images, no guessed specifications or live prices."""
import base64, json, os, sys, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from closure_catalogue import load
from closure_prices import parse
p=ROOT/'app/references/closures/kabco-catalogue.json'
es=json.loads(p.read_text())['entries']
assert len(es)==13
all_entries=load()['entries']
assert len(all_entries)==244+102+239+13
assert len({x['id'] for x in all_entries})==len(all_entries)
for e in es:
 assert e['supplier']=='КАБКО' and e['url'].startswith('https://kabco.ru/catalog/')
 assert e['evidence']['source']==e['url'] and e['sourceHeading']
 assert e['image']['reviewed'] and e['image']['source'].startswith('https://kabco.ru/upload/')
 raw=(ROOT/'app'/e['image']['src'].lstrip('/')).read_text()
 assert '<svg' in raw and 'data:image/webp;base64,' in raw and '<script' not in raw
 assert not {'stock','price'} & set(e)
 if e['equipment']:assert e['equipmentEvidence']['confirmedForExactModification']
 if e['article'].startswith('FOSC'):
  assert 'capacity' not in e['fields'] and 'declaredConnections' not in e['fields']
 assert e in all_entries
a=es[0]
html='<h1>'+a['sourceHeading']+'</h1><div class="main_item_wrapper product-action"><div class="cost detail prices_block">'+''.join('<div class="price_group"><div class="price_name">'+label+'</div><div class="price" data-value="'+val+'" data-currency="RUB"><span class="price_value">'+val+'</span><span class="price_measure">/шт</span></div></div>' for label,val in [('Розничная цена','1600'),('Оптовая','1500'),('Проектная','1400')])+'</div>Цена указана с учетом НДС 22%</div><div id="payment">Минимальная сумма заказа - 10 000 рублей. Предоставляется всем операторам связи и монтажным организациям. при превышении суммы заказа 30 тыс.руб. заказы от 250тыс. руб.</div><aside class="cost detail prices_block"><div class="price_group"><div class="price_name">Розничная цена</div><div class="price" data-value="1" data-currency="RUB"><span class="price_value">1</span><span class="price_measure">/шт</span></div></div></aside>'
ps=parse(a,html)
assert [x['amount'] for x in ps]==['1600.00','1500.00','1400.00'] and all(x['tax']=='С НДС 22%' and x['condition'] for x in ps)
try:parse(a,html.replace(a['sourceHeading'],'Другой товар'))
except ValueError:pass
else:raise AssertionError('Identity mismatch')
with tempfile.TemporaryDirectory() as tmp:
 os.environ.update(DATA_DIR=tmp,APP_USER='admin',APP_PASSWORD='closure-fixture-password')
 import server
 c=server.app.test_client();auth=lambda login: {'Authorization':'Basic '+base64.b64encode((login+':closure-fixture-password').encode()).decode(),'X-Requested-With':'OSK-Map'}
 assert c.post('/api/admin/accounts',headers=auth('admin'),json={'login':'Closure manager','role':'manager','password':'closure-fixture-password'}).status_code==201
 for path in ['/references/closures/kabco-catalogue.json',a['image']['src']]:
  assert c.get(path).status_code==401
  assert c.get(path,headers=auth('Closure manager')).status_code==403
  r=c.get(path,headers=auth('admin'));assert r.status_code==200 and 'no-store' in r.headers['Cache-Control']
print('PASS 13 KABCO records, image coverage, conflict-safe capacity, exact three price tiers and owner-only access')
