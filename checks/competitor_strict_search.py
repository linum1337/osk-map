"""Strict phrases/SKUs preserve literal forms and expose all matched suppliers."""
import os,sys,tempfile,base64
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as tmp:
 os.environ.update(DATA_DIR=tmp,APP_USER='admin',APP_PASSWORD='strict-fixture-password')
 import server,competitor_catalog as c
 with c.crm_store.connect() as db:
  for table in ['competitor_price_history','competitor_search','competitor_makers','competitor_products']:db.execute('DELETE FROM '+table)
 client=server.app.test_client();headers={'Authorization':'Basic '+base64.b64encode(b'admin:strict-fixture-password').decode()}
 def add(provider,name,sku,**extra):
  src=c.BY_SOURCE[provider];p=c.make(src,src['url']+'strict-'+sku,name);p.update(sku=sku,**extra);c.save(p);return p['id']
 ids={add('lanset','Муфта оптическая МТОК-Г3/216-1КТ3645-К','STRICT-42'),add('osk','Муфта оптическая МТОК-Г3/216-1КТ3645-К','STRICT-42')}
 long=add('osk','Муфты оптические МТОК-Г30/216','STRICT-420')
 compatibility=add('nk','Комплект крепления','OTHER',description='Для муфта оптическая МТОК-Г3/216-1КТ3645-К')
 def get(q,**args):
  response=client.get('/competitors/api/products',query_string=dict(q=q,perPage=200,**args),headers=headers);assert response.status_code==200,response.data;return response.json
 strict=get('муфта оптическая',match='exact');assert {p['id'] for p in strict['products']}==ids
 assert {s['id'] for s in strict['resultSuppliers']}=={'lanset','osk'}
 assert sum(s['count'] for s in strict['resultSuppliers'])==strict['total']==2
 assert {p['id'] for p in get('МТОК-Г3',match='exact')['products']}==ids,'G3 must not match G30'
 assert {p['id'] for p in get('STRICT-42',match='exact')['products']}==ids,'Whole SKU must not match a longer article'
 assert long in {p['id'] for p in get('STRICT-42',match='any')['products']}
 assert compatibility in {p['id'] for p in get('муфта оптическая',match='any')['products']}
 assert {p['id'] for p in get('оптическая муфта',match='exact')['products']}==ids,'All literal words, regardless of order'
 for p in get('МTОК-Г3',match='exact')['products']:
  hit=p['searchMatches'][0];assert any(hit['text'][a:b]=='МТОК-Г3' for a,b in hit['ranges'])
 assert get('муфта   оптическая',match='exact')['total']==2
 assert get('муфта оптическая',match='exact',provider='lanset')['supplierCount']==1
 broad=get('муфта',match='any');names=[p['name'] for p in broad['products']];assert names.index('Муфта оптическая МТОК-Г3/216-1КТ3645-К')<names.index('Комплект крепления')
 # The reported query must retain both old supplier catalogues, including cross-closures.
 samples=[('lanset','Оптическая кросс-муфта ОКМ-3223-16SC-164-М-36К'),('lanset','Оптическая муфта тупиковая МВОТ-3223-11-252-1К36/2М')]+[('osk','Оптическая кросс-муфта '+mark) for mark in ['ОКМ-3223 ЭРТХ','ОКМ-3223-16SC-164-М-36К','МОСК-3223-2SC-164-M-72К/LgxBox16','МОСК-3223-4SC-164-M-72К/2УСМ8','МОСК-3223-16SC-164-М-36К','МОСК-3223-24SC-164-М-36К']]
 samples += [('nag','Оптическая кросс-муфта ОКМ-3223-16SC-164-M-36К'),('component','Кросс-муфта оптическая ОКМ-3223-16SC-164-M-36К'),('kabis','Муфта оптическая МВОТ-3223-11-252-1К36/2М'),('komtel','Муфта оптическая тупиковая МВОТ-3223-11-252-1К36/2М (7171)'),('yotta','ОПТИЧЕСКАЯ КРОСС-МУФТА ОКМ-3223-16SC-164-M-36К')]
 expected={add(provider,name,'CASE3223-'+str(i)) for i,(provider,name) in enumerate(samples)}
 fake=add('anlan','Муфта кабельная zeta23223','ZETA23223')
 strict=get('муфта 3223',match='exact',category='Муфты');assert {p['id'] for p in strict['products']}==expected and fake not in expected
 assert {s['id']:s['count'] for s in strict['resultSuppliers']}=={'lanset':2,'osk':6,'nag':1,'component':1,'kabis':1,'komtel':1,'yotta':1}
 assert get('муфта 3223',match='exact',category='Кроссы и боксы')['total']==10
 broad=get('муфта 3223',match='all');assert broad['products'][-1]['id']==fake,'Complete model number precedes numeric substrings'
 with c.crm_store.connect() as db:before={r[0]:r[1:] for r in db.execute('select id,provider,name,sku,payload from competitor_products')}
 add('component','Новая муфта из дополнительного каталога','NEW-ADDITIONAL')
 with c.crm_store.connect() as db:after={r[0]:r[1:] for r in db.execute('select id,provider,name,sku,payload from competitor_products')}
 assert set(before)<set(after) and all(after[id]==value for id,value in before.items()),'New catalogue additions preserve every previous product and payload'
 print('PASS strict literal phrases, order/forms, exact SKU boundaries, mixed letters/highlights, name vs compatibility, Lanset/OSK facets and primary-name ranking')
