import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scoped_closure_prices import parse
name='Муфта тест'
html='<h1>'+name+'</h1><div class="item_main_info"><span class="price_value"><span class="price-opt-value">100 ₽/шт</span><span class="opt-price-link">Оптовая цена</span></span><span class="price_value">150</span><span class="old_price"><span class="price_value">200</span></span></div><aside><span class="price_value">1</span></aside>'
assert [p['amount'] for p in parse('kdds',name,html)]==['100.00','150.00']
html='<h1>'+name+'</h1><div class="product-detail"><div class="product-block main-info"><div class="price-types"><div class="price-type"><span class="price-value">150</span><span class="type">Розница</span></div><div class="price-type"><span class="price-value">100</span><span class="type">Опт от 10 шт</span></div></div></div><aside class="price-types"><div class="price-type"><span class="price-value">1</span></div></aside></div>'
p=parse('lenservice',name,html);assert [x['amount'] for x in p]==['150.00','100.00'] and p[1]['condition']=='Опт от 10 шт'
try:parse('kdds','Другая муфта',html)
except ValueError:pass
else:raise AssertionError('Identity mismatch')
assert not parse('skp',name,'<h1>'+name+'</h1><div class="prod_price"><span id="block_price">0 руб.</span></div>')
print('PASS primary-product wholesale/retail tiers, quantity conditions, old/recommended price exclusion, exact identity and no zero-price offers')
