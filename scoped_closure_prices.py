"""Published closure price tiers from the primary product only."""
from bs4 import BeautifulSoup
from closure_prices import money,norm,text
from competitor_price_dates import from_offer_node

def parse(provider,name,html):
 soup=BeautifulSoup(html,'html.parser');heading=text(soup.select_one('h1'))
 if not heading or norm(heading)!=norm(name):raise ValueError('Different current product')
 result=[]
 def add(label,value,condition='',unit='шт',node=None):
  value=money(value)
  if not value:return
  row=dict(label=label,amount=value,currency='RUB',unit=unit,tax='',condition=condition)
  from_offer_node(row,node)
  if row not in result:result.append(row)
 if provider=='kdds':
  scope=soup.select_one('.item_main_info')
  if scope:
   for node in scope.select('.price_value'):
    wholesale=node.select_one('.price-opt-value')
    if wholesale:add('Оптовая цена',text(wholesale),text(node.select_one('.opt-price-link')),node=node)
    elif not node.find_parent(class_=lambda c:c and ('old' in c or 'discount' in c)):add('Розничная цена',text(node),node=node)
 elif provider=='lenservice':
  scope=soup.select_one('.product-detail .product-block.main-info')
  if scope:
   for group in scope.select('.price-types .price-type'):
    label=text(group.select_one('.type'));add(label or 'Цена на странице',text(group.select_one('.price-value')),label if 'опт' in label.lower() else '',text(group.select_one('.unit')) or 'шт',node=group)
 elif provider=='skp':
  scope=soup.select_one('.prod_price #block_price')
  if scope:add('Цена на странице',text(scope),node=scope)
 return result
