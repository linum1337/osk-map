"""Generic detail wrappers cannot contribute recommendation prices."""
import os,sys,tempfile,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as tmp:
 os.environ['DATA_DIR']=tmp
 import competitor_catalog as c
 from competitor_sources_extended import details
 c.init();s=c.BY_SOURCE['kdds'];p=c.make(s,s['url']+'fixture-product','Муфта тест');p.update(prices=[c.price('Цена','1269',currency='RUB')],catalogueParser='extended-v1')
 html='<h1>Муфта тест</h1><div class=item_main_info><div class=price data-value=1269></div><div class=recommendations><div class=price data-value=99999></div></div></div>'
 result=details(s,p,html);assert result['prices']==p['prices'] and result['checkedAt']==p['checkedAt'] and result['detailPriceParser']==c.DETAIL_PRICES
 legacy={**p,'prices':[c.price('Цена','99999',currency='RUB')],'listingPrices':p['prices'],'detailCheckedAt':c.now()};c.save(legacy)
 with c.crm_store.connect() as db:db.execute('delete from competitor_migrations where id=?',(c.DETAIL_PRICES,))
 c.init()
 with c.crm_store.connect() as db:
  restored=json.loads(db.execute('select payload from competitor_products where id=?',(p['id'],)).fetchone()[0]);assert c.dates.fingerprint_tiers(restored['prices'])==p['prices'];assert restored['prices'][0]['priceCheckedAt'] is None
  assert db.execute('select count(*) from competitor_price_quarantine where product_id=?',(p['id'],)).fetchone()[0]>=2
  assert all('99999' not in row[0] for row in db.execute('select prices from competitor_price_history where product_id=?',(p['id'],)))
 next_listing={**p,'prices':[c.price('Цена','1300',currency='RUB')]};c.save(next_listing)
 with c.crm_store.connect() as db:assert json.loads(db.execute('select payload from competitor_products where id=?',(p['id'],)).fetchone()[0])['prices'][0]['amount']=='1300.00'
 print('PASS detail offers: recommendation prices excluded, prior price evidence archived/restored, fresh scoped listing wins and original price timestamp preserved')
