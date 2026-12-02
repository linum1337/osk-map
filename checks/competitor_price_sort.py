"""Global price ordering across pages; valid positive tiers first, unknown prices last."""
import os,sys,tempfile,base64,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as tmp:
 os.environ.update(DATA_DIR=tmp,APP_USER='admin',APP_PASSWORD='price-sort-fixture-password')
 import server,competitor_catalog as c
 client=server.app.test_client();headers={'Authorization':'Basic '+base64.b64encode(b'admin:price-sort-fixture-password').decode()}
 records=[]
 for i in range(63):
  src=c.BY_SOURCE['nk'];p=c.make(src,src['url']+'sort-fixture-'+str(i),'PriceSortFixture Муфта '+str(i))
  if i%4:p['prices']=[c.price('РРЦ',str(100-i),unit='шт',currency='RUB'),c.price('ОПТ',str(80-i),unit='шт',currency='RUB',condition='От 100 шт')]
  c.save(p);records.append(p)
 def get(**params):
  r=client.get('/competitors/api/products',query_string={'q':'PriceSortFixture','perPage':20,**params},headers=headers);assert r.status_code==200,r.data;return r.json
 items=[]
 for page in range(1,5):items.extend(get(page=page)['products'])
 assert len(items)==len({p['id'] for p in items})==63
 priced=[p for p in items if p['prices']];empty=[p for p in items if not p['prices']]
 assert items==priced+empty
 amounts=[min(float(v['amount']) for v in p['prices']) for p in priced];assert amounts==sorted(amounts)
 assert all(len(p['prices'])==2 for p in priced),'Sorting must not hide either tier'
 assert get(priced='1')['total']==len(priced)
 # Different currencies are not numerically converted or interleaved as if equal.
 assert c.price_order([{'amount':'2','currency':'USD'},{'amount':'90','currency':'RUB'}])==('0:RUB',90)
 assert c.price_order([{'amount':'0','currency':'RUB'},{'amount':'-1','currency':'RUB'},{'amount':'NaN'}])==('',None)
 assert client.get('/competitors/api/products?sort=bad',headers=headers).status_code==400
 # Updating existing prices changes ordering immediately; removing prices sends a row to the end.
 p=items[-1];p.update(prices=[c.price('ОПТ','0.25',currency='RUB')],detailCheckedAt=c.now());c.save(p)
 assert get()['products'][0]['id']==p['id']
 p['prices']=[];c.save(p);assert p['id'] not in [r['id'] for r in get()['products']]
 # An old database gains the derived index once without rewriting product payloads/history.
 with c.crm_store.connect() as db:
  before=dict(db.execute('SELECT id,payload FROM competitor_products'));history=db.execute('SELECT count(*) FROM competitor_price_history').fetchone()[0]
  db.execute('DELETE FROM competitor_price_sort');db.execute("DELETE FROM competitor_migrations WHERE id='price-sort-v1'")
 c.init()
 with c.crm_store.connect() as db:
  assert all(dict(db.execute('SELECT id,payload FROM competitor_products'))[k]==v for k,v in before.items())
  assert db.execute('SELECT count(*) FROM competitor_price_history').fetchone()[0]==history
  assert db.execute('SELECT count(*) FROM competitor_price_sort').fetchone()[0]==db.execute('SELECT count(*) FROM competitor_products').fetchone()[0]
 assert get()['sort']=='price'
 print('PASS global cheapest-first ordering, minimum published tier, unpriced last across pages, stable pagination, both tiers preserved, currencies separate, updates and lossless index migration')
