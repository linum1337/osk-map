"""Public network-product catalogues and price tiers from the seven configured suppliers."""
import json,re,ssl,certifi,time,hashlib,threading,uuid,os,collections,contextlib,math
import fcntl
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urljoin,urlsplit,urlunsplit,parse_qsl,urlencode
from urllib.request import Request,build_opener,HTTPRedirectHandler,HTTPSHandler
from concurrent.futures import ThreadPoolExecutor,as_completed
from urllib.error import HTTPError
from bs4 import BeautifulSoup
import crm_store
import competitor_search as search
import competitor_manufacturers as makers
import competitor_price_dates as dates
from closure_prices import money,now,text,norm
LANSET_PARSER='lanset-product-offers-v2'
DETAIL_PRICES='scoped-catalogue-offers-v1'
ROOT=Path(__file__).resolve().parent
SOURCES=json.loads((ROOT/'competitor_sources.json').read_text());BY_SOURCE={s['id']:s for s in SOURCES}
PRESENCE=json.loads((ROOT/'competitor_presence.json').read_text())
REGIONS=sorted(set(json.loads((ROOT/'competitor_regions.json').read_text()))|{r for p in PRESENCE.values() for r in p.get('regions',[])+p.get('salesRegions',[])})
def source_in_region(id,region):
 p=PRESENCE.get(id,{})
 return not region or (p.get('federal') if region=='federal' else not p.get('verified') if region=='unknown' else p.get('federal') or region in p.get('regions',[])+p.get('salesRegions',[]))
CATEGORIES=['Оптический кабель','Витая пара','Муфты и оптические боксы','Муфты','Кроссы и боксы','Арматура и крепёж','Пассивные компоненты','Сетевое оборудование','Инструмент и измерение','Шкафы и стойки','Колодцы и кабельная канализация','Прочие комплектующие']

def hostnames(src):
 host=urlsplit(src['url']).hostname;return {host,host.removeprefix('www.'),'www.'+host.removeprefix('www.')}
def safe_url(src,url):
 try:p=urlsplit(url);return p.scheme in ({'http','https'} if src['id']=='yotta' or src.get('allowHttp') else {'https'}) and p.hostname in hostnames(src) and not p.username and not p.password and p.port in (None,80 if p.scheme=='http' else 443)
 except ValueError:return False
def canonical(src,url):
 url=urljoin(src['url'],url);p=urlsplit(url)
 if not safe_url(src,url):return None
 query=[(k,v) for k,v in parse_qsl(p.query) if (k in ('page','PAGEN_1','PAGEN_2','start','limitstart') and v.isdigit() and 1<int(v)<100000) or (src['id']=='linesv' and k=='page' and v.isdigit() and 0<int(v)<100000) or (src['id']=='mircable' and k=='q' and len(v)<=500) or (src['id']=='kabis' and ((k=='view' and v=='product') or (k=='id' and v.isdigit())))]
 return urlunsplit((p.scheme,urlsplit(src['url']).netloc,p.path,urlencode(query),''))
class Redirect(HTTPRedirectHandler):
 def __init__(self,src):self.src=src
 def redirect_request(self,req,fp,code,msg,headers,newurl):
  if not safe_url(self.src,newurl):raise ValueError('Off-source redirect')
  return super().redirect_request(req,fp,code,msg,headers,newurl)
_REQUEST_LOCK=threading.Lock()
_REQUEST_AFTER={}
def fetch_bytes(src,url,with_charset=False):
 if not safe_url(src,url):raise ValueError('Unsupported source URL')
 interval=float(src.get('requestInterval',0))
 if interval:
  with _REQUEST_LOCK:
   delay=_REQUEST_AFTER.get(src['id'],0)-time.monotonic()
   if delay>0:time.sleep(delay)
   _REQUEST_AFTER[src['id']]=time.monotonic()+interval
 context=ssl.create_default_context();context.load_verify_locations(cafile=certifi.where())
 req=Request(url,headers={'User-Agent':src.get('userAgent','OSK-Product-Reference/1.0 (+https://osk.l1num.ru/)'),'Accept':src.get('accept','text/html'),'Accept-Language':src.get('acceptLanguage','ru,en;q=0.5')})
 try:r=build_opener(Redirect(src),HTTPSHandler(context=context)).open(req,timeout=15)
 except HTTPError as error:
  error.close()
  if interval and error.code in (429,503):
   retry=error.headers.get('Retry-After','')
   try:pause=max(60,int(retry) if retry.isdigit() else parsedate_to_datetime(retry).timestamp()-time.time())
   except (ValueError,TypeError,OverflowError):pause=60
   with _REQUEST_LOCK:_REQUEST_AFTER[src['id']]=max(_REQUEST_AFTER.get(src['id'],0),time.monotonic()+pause)
  raise
 with r:
  raw=r.read(10_000_001)
  if len(raw)>10_000_000:raise ValueError('Response too large')
  return (raw,r.headers.get_content_charset() or 'utf-8') if with_charset else raw
def fetch(src,url):
 raw,charset=fetch_bytes(src,url,True);return raw.decode(charset,errors='replace')
def category(name,path=''):
 s=name.lower();matches=[]
 # Subscriber boxes such as OKM-88 are enclosures, not optical cable markings.
 if re.search(r'\bабонентск[а-яё]*\s+коробк',s):return 'Кроссы и боксы'
 if re.match(r'^(?:оптическая\s+)?кабельная\s+сборка',s):return 'Пассивные компоненты'
 for value,pattern in [('Муфты',r'муфт|muft'),('Кроссы и боксы',r'кросс|бокс|крт|kross|box'),('Витая пара',r'витая|витой|utp|ftp|sftp|vitaya|mednye-kabeli'),('Оптический кабель',r'кабель.*оптич|оптич.*кабел|kabel.*optic|optic.*kabel|дроп.кабел|adss|flat.drop|(?:^|\s)(?:ок[а-я]{1,6}|о[тсцпд][а-я]{0,4})[-–\d]|\d+\s*(?:волокон|волокна|ов\b)'),('Арматура и крепёж',r'арматур|зажим|креплен|подвес|кронштейн|хомут|скрепа|упмк|креп[её]ж|armatur|kreplen|podves'),('Инструмент и измерение',r'инструмент|измер|сварочн|рефлектом|стриппер|скалывател|instrument|izmer'),('Шкафы и стойки',r'шкаф|стойк|shkaf|stoyk'),('Колодцы и кабельная канализация',r'колод|люк|узк|труб|kolod|kanaliz'),('Сетевое оборудование',r'коммутатор|трансивер|роутер|медиаконверт|gpon|gepon|xpon|sfp|switch|wdm'),('Пассивные компоненты',r'патч|пигтейл|адаптер|разветв|аттенюат|розет|коннектор|кдзс|кассет|сплиттер|patch|pigt|splitter')]:
  match=re.search(pattern,s)
  if match:matches.append((match.start(),value))
 if matches:return min(matches,key=lambda v:v[0])[1]
 return category(path) if path and not re.search(r'монтаж|строительство',path,re.I) else 'Прочие комплектующие'
def product_id(src,url,source_id=''):return hashlib.sha256((src['id']+'|'+url+('|'+source_id if source_id else '')).encode()).hexdigest()[:20]
def price(label,raw,unit='',tax='',condition='',currency=''):
 value=money(raw)
 if not value:return None
 currency=currency or ('USD' if '$' in str(raw) else 'EUR' if '€' in str(raw) else 'RUB' if re.search(r'₽|руб|\bр\.?\b',str(raw),re.I) else '')
 if currency=='RUR':currency='RUB'
 if re.match(r'^\s*от\s',str(raw),re.I):condition='от '+value+(' · '+condition if condition else '')
 return {'label':label or 'Цена на странице','amount':value,'currency':currency,'unit':unit,'tax':tax,'condition':condition,'sourceText':str(raw)}
def unit_from(raw):
 m=re.search(r'(?:/|за\s+)(шт\.?|м(?:етр)?\.?|км|бухт\w*|компл\w*|упак\w*)',raw,re.I);return m[1] if m else ''
def prices_in(scope,source):
 if scope is None:return []
 result=[]
 def add(label,raw,node=None,**kwargs):
  p=price(label,raw,**kwargs)
  if p:dates.from_offer_node(p,node)
  if p and p not in result:result.append(p)
 for group in scope.select('.price_group'):
  label=text(group.select_one('.price_name'))
  for block in group.select('.price_matrix_wrapper .price'):
   add(label,text(block.select_one('.price_value')) or block.get('data-value',''),node=block,currency=block.get('data-currency',''),unit=text(block.select_one('.price_measure')).lstrip('/'),condition=text(block.select_one('.price_interval')))
 if source=='nk':
  for block in scope.select('.price'):
   current=block.select_one('ins .amount') or block.select_one('.amount');raw=text(current)
   add('Опт' if 'ced_cwsm_price' in block.get('class',[]) else 'Цена на странице',raw,node=block,unit=unit_from(text(block)))
 if source=='nag':
  for block in scope.select('.our-price, .product-card-prices__price'):add('Цена на странице',text(block),node=block,unit=unit_from(text(block)))
 if source=='lanset':
  # Listing cards only. Product-page recommendations are never price sources.
  for block in scope.select('.e-products-card__price'):
   if block.find_parent(class_=lambda c:c and ('old' in c or 'compare' in c)):continue
   add('Цена на странице',text(block),node=block,unit=unit_from(text(block)))
 if source=='yotta':
  for block in scope.select('.views-field-field-price .field-content'):add('Цена на странице',text(block),node=block,unit=unit_from(text(block)))
 if source=='pkk':
  for block in scope.select('.price'):add('Цена на странице',text(block),node=block,unit=unit_from(text(block)))
 if source=='optikkom':
  for block in scope.select('[itemprop="price"], .price, .price__value'):add('Цена на странице',block.get('content') or text(block),node=block,unit=unit_from(text(block.parent)))
 return result

def lanset_stock(scope):
 if scope is None:return ''
 rows=[]
 for block in scope.select('.stocks_block'):
  city=text(block.select_one('.stocks_title'));value=text(block.select_one('.e-product-stock'))
  if value:rows.append((city+' '+value).strip())
 if rows:return '; '.join(dict.fromkeys(rows))
 value=text(scope.select_one('.e-products-card__stock, .e-product-stock'))
 if value:return value
 offer=scope.select_one('[itemprop="availability"]')
 return {'InStock':'В наличии','OutOfStock':'Нет в наличии','PreOrder':'Под заказ','BackOrder':'Под заказ','Discontinued':'Снят с производства'}.get((offer.get('href','').rsplit('/',1)[-1] if offer else ''),'')

def lanset_prices(form):
 result=[]
 for offer in form.select('[itemprop="offers"][itemtype$="/Offer"]'):
  amount=offer.select_one('[itemprop="price"]');currency=offer.select_one('[itemprop="priceCurrency"]')
  if amount is None or currency is None:continue
  # Each price belongs to its own SKU/Offer, not AggregateOffer or related cards.
  variant=text(offer.select_one('[itemprop="name"]'));sku=offer.select_one('input[name="sku_id"]')
  sku_id=sku.get('value','') if sku else '';sku_code=sku.get('data-sku-number','') if sku else ''
  stocks=form.select_one('.sku-'+sku_id+'-stock') if sku_id.isdigit() else None
  availability=lanset_stock(stocks if stocks is not None else offer)
  p=price('Исполнение: '+variant if variant else 'Цена на странице',amount.get('content') or text(amount),currency=currency.get('content') or text(currency))
  if not p:continue
  dates.from_offer_node(p,offer)
  p.update(sku=sku_code,skuId=sku_id,availability=availability)
  if sku_code:p['condition']='Артикул: '+sku_code
  if p not in result:result.append(p)
 return result

def make(src,url,name,scope=None,category_path=''):
 url=canonical(src,url)
 if not url or not name.strip():return None
 sku=text(scope.select_one('.sku, .e-products-card__sku, .setout__article-sku, .article')) if scope else ''
 sku=re.sub(r'^(?:Артикул|Арт\.?|Код товара)\s*[:—-]?\s*','',sku,flags=re.I)
 checked=now()
 return {'id':product_id(src,url),'provider':src['id'],'name':name.strip(),'sku':sku,'manufacturer':'','category':category(name,category_path),'categoryPath':category_path,'url':url,'properties':{},'prices':dates.stamped(prices_in(scope,src['id']),checked),'availability':text(scope.select_one('.availability, .e-products-card__stock, .setout__presence, .item-stock')) if scope else '', 'checkedAt':checked,'detailCheckedAt':None,**({'priceParser':LANSET_PARSER} if src['id']=='lanset' else {})}

def listing(src,url,html):
 if src.get('adapter')=='closure-factory':
  from competitor_closure_sources import listing as closure_listing
  return closure_listing(src,url,html)
 if src.get('adapter')=='network':
  from competitor_sources_network import listing as network_listing
  return network_listing(src,url,html)
 if src.get('adapter')=='extended':
  from competitor_sources_extended import listing as extended_listing
  return extended_listing(src,url,html)
 if src['id']=='osk':
  from competitor_sources_extra import osk_listing
  return osk_listing(src,url,html)
 s=BeautifulSoup(html,'html.parser');sid=src['id'];products=[];links=[];title=text(s.select_one('h1'));scopes=[]
 if re.search(r'архив|arhiv|archive',title+' '+url,re.I):return [],[]
 if sid=='lanset':scopes=s.select('.e-products-card__item')
 elif sid=='install':scopes=s.select('.catalog_item')
 elif sid=='nk':scopes=s.select('li.product')
 elif sid=='nag':scopes=s.select('.setout__item, .product-item')
 elif sid=='yotta':scopes=s.select('.view-catalog-taxonomy.catalog-products .views-row')
 elif sid=='pkk':
  for a in s.select('a[href]'):
   if re.search(r'/catalog/[^?#]+/\d+/?$',a['href']) and a.select_one('.name'):scopes.append(a)
 elif sid=='optikkom':scopes=s.select('[itemtype*="Product"], li.product')
 for card in scopes:
  selectors={'lanset':'.e-products-card__link','install':'.item-title a, .js-notice-block__title','nk':'a.woocommerce-loop-product__link','nag':'.setout__name a','yotta':'.views-field-title a','pkk':'a[href]','optikkom':'a[href*="/goods/"]'}
  a=card if sid=='pkk' else card.select_one(selectors[sid])
  if not a:continue
  n=card.select_one('.e-products-card__name, .woocommerce-loop-product__title, .name, .setout__name a, .views-field-title a, .item-title a, .js-notice-block__title')
  name=text(n) or a.get('title') or text(a)
  p=make(src,urljoin(url,a.get('href','')),name,card,title)
  if p:products.append(p)
 # Follow actual category and pagination links only. Never manufacture page ranges.
 for a in s.select('a[href]'):
  href=canonical(src,urljoin(url,a['href']))
  if not href:continue
  path=urlsplit(href).path;parent=urlsplit(url).path.rstrip('/');page=bool(urlsplit(href).query)
  allowed=False
  if sid=='lanset':allowed=path.startswith('/category/') and any(path.startswith(urlsplit(seed).path) for seed in src['seeds'])
  elif sid=='install':allowed=path.startswith('/catalog/telekommunikatsionnye_seti_1/') and not re.search(r'/\d+/?$',path)
  elif sid=='nk':allowed=path.startswith('/product-category/') and 'elektronnye-komponenty' not in path
  elif sid=='pkk':allowed=path.startswith('/catalog/') and not re.search(r'/\d+/?$',path)
  elif sid=='yotta':allowed=path.startswith('/katalog-tovarov')
  elif sid=='nag':
   allowed=page and path==urlsplit(url).path
   # Category cards are scoped to the body, not the global mega-menu.
   if a.find_parent(class_=lambda c:c and ('Categories' in c or 'subcategory' in c.lower())) and path.startswith('/catalog/') and 'elektricheskij-kabel' not in path:allowed=True
  elif sid=='optikkom':allowed=path.startswith('/catalog')
  if allowed and not re.search(r'/arhiv|/archive',path,re.I):links.append(href)
 return products,list(dict.fromkeys(links))

def details(src,record,html):
 out=_details(src,record,html)
 if out.get('prices') is record.get('prices'):
  # Some detail adapters only update specifications. Do not re-date a catalogue offer.
  out['checkedAt']=record.get('checkedAt')
  out['prices']=date_product_prices(record)
 else:
  out['checkedAt']=now()
  out['prices']=dates.stamped(out.get('prices',[]),out['checkedAt'])
 return out

def _details(src,record,html):
 if src['id']=='skp' and record.get('category') in ('Муфты','Кроссы и боксы'):
  from scoped_closure_prices import parse as scoped_prices
  return {**record,'prices':scoped_prices(src['id'],record['name'],html),'checkedAt':now(),'detailCheckedAt':now(),'detailPriceEvidence':'own-product-offer'}
 if src.get('adapter')=='closure-factory':
  from competitor_closure_sources import details as closure_details
  return closure_details(src,record,html)
 if src.get('adapter')=='network':
  from competitor_sources_network import details as network_details
  return network_details(src,record,html)
 if src.get('adapter')=='extended':
  from competitor_sources_extended import details as extended_details
  out=extended_details(src,record,html)
  if src['id'] in ('kdds','lenservice','skp') and out.get('category') in ('Муфты','Кроссы и боксы'):
   from scoped_closure_prices import parse as scoped_prices
   out.update(prices=scoped_prices(src['id'],record['name'],html),checkedAt=now(),detailPriceEvidence='own-product-offer')
  return out
 if src['id']=='osk':
  from competitor_sources_extra import osk_details
  return osk_details(src,record,html)
 s=BeautifulSoup(html,'html.parser');sid=src['id'];scope=None
 if sid in ('install',):scope=s.select_one('.item_main_info')
 elif sid=='nk':scope=s.select_one('.summary.entry-summary')
 elif sid=='nag':scope=s.select_one('.product-card__prices')
 elif sid=='yotta':scope=s.select_one('article.node-product')
 elif sid=='pkk':scope=s.select_one('.product-page')
 elif sid=='lanset':scope=s.select_one('.e-product-info.product_card')
 elif sid=='optikkom':scope=s.select_one('[itemtype*="/Product"]') or s.select_one('.product')
 if scope is None:raise ValueError('Product scope missing')
 title=text(s.select_one('.zag > .wrap > span' if sid=='pkk' else 'h1'))
 if title and norm(title)!=norm(record['name']) and not(norm(title) in norm(record['name']) or norm(record['name']) in norm(title)):raise ValueError('Different product heading')
 out={**record,'detailCheckedAt':now(),'checkedAt':now()};out['prices']=prices_in(scope,sid)
 if sid=='lanset':
  if not title or norm(title)!=norm(record['name']):raise ValueError('Different Lanset product heading')
  form=scope.select_one('form#cart-form');cart=form.select_one('#product-cart[data-id]') if form else None
  if form is None or cart is None:raise ValueError('Lanset current-product form missing')
  out['prices']=lanset_prices(form);out['priceParser']=LANSET_PARSER
  stocks=[p['availability'] for p in out['prices'] if p.get('availability')]
  out['availability']=stocks[0] if stocks and len(set(stocks))==1 else ('Зависит от исполнения' if stocks else lanset_stock(form))
  main_sku=form.select_one('.e-product-sku')
  if main_sku:out['sku']=re.sub(r'^Артикул:\s*','',text(main_sku))
 if sid=='nag':
  from closure_prices import parse as nag_prices
  out['prices']=nag_prices({**record,'supplier':'НАГ'},html,price_dates=True)
 # Product JSON-LD only when identity matches; never scrape recommendations as offers.
 for script in ([] if sid=='lanset' else s.select('script[type="application/ld+json"]')):
  try:payload=json.loads(script.string or script.get_text())
  except (ValueError,TypeError):continue
  stack=payload if isinstance(payload,list) else [payload]
  while stack:
   node=stack.pop()
   if not isinstance(node,dict):continue
   stack.extend(node.get('@graph',[]))
   if node.get('@type')!='Product' or norm(node.get('name'))!=norm(title or record['name']):continue
   if node.get('sku'):out['sku']=str(node['sku'])
   for field,target in [('manufacturer','manufacturerDeclaration'),('brand','brandDeclaration')]:
    value=node.get(field)
    if value:out[target]=value.get('name','') if isinstance(value,dict) else str(value)
   offers=node.get('offers',[]);offers=offers if isinstance(offers,list) else [offers]
   if not out['prices']:
    for offer in offers:
     if isinstance(offer,dict):
      p=price(offer.get('name','Цена на странице'),offer.get('price',''),unit=offer.get('unitText',''))
      if p:p['currency']=offer.get('priceCurrency','RUB');out['prices'].append(dates.from_mapping(p,offer))
 spec_root=s.select_one('#tab-additional_information') if sid=='nk' else scope
 if spec_root is None:spec_root=scope
 for tr in (s.select('[itemprop="additionalProperty"]') if sid=='nag' else spec_root.select('table tr, [itemprop="additionalProperty"]')):
  if tr.get('itemprop')=='additionalProperty':cells=[tr.select_one('[itemprop="name"]'),tr.select_one('[itemprop="value"]')]
  else:cells=tr.find_all(['td','th'],recursive=False)
  if len(cells)==2 and all(cells):
   k,v=map(text,cells)
   if k and v and len(k)<120 and len(v)<1000 and re.search(r'колич|число|волокон|диаметр|длина|ширина|высота|габарит|размер|масса|вес|материал|тип|категори|экран|оболоч|емкост|ёмкост|нагруз|усили|температур|защит|герметиз|кассет|разъем|разъём|затухан|коэффициент|частот|скорост|порт|мощност|питан|напряж|модель',k,re.I) and not re.search(r'цен|стоимост|налич|артикул|наименование',k,re.I):out['properties'][k]=v
 return makers.read_claims(out,s)

def price_order(prices):
 values=[]
 for offer in prices if isinstance(prices,list) else []:
  if not isinstance(offer,dict):continue
  try:value=float(money(offer.get('amount','')) or 0)
  except (ValueError,TypeError,OverflowError):continue
  if not math.isfinite(value) or value<=0:continue
  currency=str(offer.get('currency','')).upper()
  group='0:RUB' if currency in ('RUB','RUR') else '1:'+currency if currency else '2:'
  values.append((group,value))
 return min(values) if values else ('',None)

def init():
 with crm_store.connect() as c:
  c.execute('CREATE TABLE IF NOT EXISTS competitor_products(id TEXT PRIMARY KEY,provider TEXT,category TEXT,name TEXT,sku TEXT,payload TEXT,has_price INTEGER,updated TEXT)')
  c.execute('CREATE TABLE IF NOT EXISTS competitor_price_history(seq INTEGER PRIMARY KEY AUTOINCREMENT,product_id TEXT,checked TEXT,prices TEXT,fingerprint TEXT)')
  c.execute('CREATE TABLE IF NOT EXISTS competitor_jobs(id TEXT PRIMARY KEY,state TEXT,started REAL,finished TEXT,actor TEXT,phase TEXT,source TEXT)')
  c.execute('CREATE TABLE IF NOT EXISTS competitor_sources(id TEXT PRIMARY KEY,state TEXT,checked TEXT,last_success TEXT)')
  c.execute('CREATE TABLE IF NOT EXISTS competitor_price_sort(product_id TEXT PRIMARY KEY,currency_order TEXT NOT NULL,min_amount REAL)')
  c.execute('CREATE INDEX IF NOT EXISTS competitor_price_sort_order ON competitor_price_sort(currency_order,min_amount,product_id)')
  c.execute('CREATE TABLE IF NOT EXISTS competitor_makers(product_id TEXT PRIMARY KEY,maker_key TEXT NOT NULL,maker_label TEXT NOT NULL)')
  c.execute('CREATE INDEX IF NOT EXISTS competitor_maker_key ON competitor_makers(maker_key)')
  c.execute('CREATE TABLE IF NOT EXISTS competitor_search(id TEXT PRIMARY KEY,body TEXT NOT NULL,name TEXT NOT NULL,sku TEXT NOT NULL)')
  c.execute('CREATE INDEX IF NOT EXISTS competitor_provider ON competitor_products(provider)')
  c.execute('CREATE INDEX IF NOT EXISTS competitor_category ON competitor_products(category)')
  c.execute('CREATE INDEX IF NOT EXISTS competitor_history_product ON competitor_price_history(product_id,seq)')
 with crm_store.connect() as c:
  c.execute('CREATE TABLE IF NOT EXISTS competitor_price_quarantine(id INTEGER PRIMARY KEY AUTOINCREMENT,product_id TEXT,kind TEXT,payload TEXT,reason TEXT,quarantined TEXT)')
  c.execute('CREATE TABLE IF NOT EXISTS competitor_migrations(id TEXT PRIMARY KEY,applied TEXT)')
  if not c.execute('SELECT 1 FROM competitor_migrations WHERE id=?',(LANSET_PARSER,)).fetchone():
   ids=[]
   for id,payload in c.execute("SELECT id,payload FROM competitor_products WHERE provider='lanset'").fetchall():
    p=json.loads(payload)
    if p.get('priceParser')==LANSET_PARSER:continue
    ids.append(id);c.execute('INSERT INTO competitor_price_quarantine(product_id,kind,payload,reason,quarantined) VALUES(?,?,?,?,?)',(id,'product',payload,'Unscoped legacy Lanset parser',now()))
    p.update(prices=[],availability='',detailCheckedAt=None);p.pop('listingPrices',None)
    c.execute('UPDATE competitor_products SET payload=?,has_price=0 WHERE id=?',(json.dumps(p,ensure_ascii=False),id))
   for id in ids:
    for seq,checked,prices,fingerprint in c.execute('SELECT seq,checked,prices,fingerprint FROM competitor_price_history WHERE product_id=?',(id,)).fetchall():
     c.execute('INSERT INTO competitor_price_quarantine(product_id,kind,payload,reason,quarantined) VALUES(?,?,?,?,?)',(id,'history',json.dumps(dict(seq=seq,checked=checked,prices=json.loads(prices),fingerprint=fingerprint),ensure_ascii=False),'Unscoped legacy Lanset parser',now()))
    c.execute('DELETE FROM competitor_price_history WHERE product_id=?',(id,))
   c.execute('INSERT INTO competitor_migrations VALUES(?,?)',(LANSET_PARSER,now()))
 with crm_store.connect() as c:
  if not c.execute('SELECT 1 FROM competitor_migrations WHERE id=?',(DETAIL_PRICES,)).fetchone():
   for id,payload in c.execute('SELECT id,payload FROM competitor_products').fetchall():
    p=json.loads(payload);src=BY_SOURCE.get(p.get('provider'),{})
    if src.get('adapter')!='extended' or src.get('priceDocument') or src.get('id')=='kabis' or not p.get('detailCheckedAt') or p.get('catalogueParser')!='extended-v1' or p.get('detailPriceParser')==DETAIL_PRICES:continue
    reason='Unverified generic detail wrapper offers'
    c.execute('INSERT INTO competitor_price_quarantine(product_id,kind,payload,reason,quarantined) VALUES(?,?,?,?,?)',(id,'product',payload,reason,now()))
    for seq,checked,prices,fingerprint in c.execute('SELECT seq,checked,prices,fingerprint FROM competitor_price_history WHERE product_id=?',(id,)).fetchall():
     c.execute('INSERT INTO competitor_price_quarantine(product_id,kind,payload,reason,quarantined) VALUES(?,?,?,?,?)',(id,'history',json.dumps(dict(seq=seq,checked=checked,prices=json.loads(prices),fingerprint=fingerprint),ensure_ascii=False),reason,now()))
    c.execute('DELETE FROM competitor_price_history WHERE product_id=?',(id,))
    p['prices']=p.pop('listingPrices',[]);p['detailPriceParser']=DETAIL_PRICES
    p['prices']=dates.historic(p['prices'],p.get('listingCheckedAt'))
    if p.get('listingCheckedAt'):p['checkedAt']=p['listingCheckedAt']
    c.execute('UPDATE competitor_products SET payload=?,has_price=? WHERE id=?',(json.dumps(p,ensure_ascii=False),int(bool(p['prices'])),id))
    raw=json.dumps(p['prices'],ensure_ascii=False,sort_keys=True);fingerprint=hashlib.sha256(json.dumps(dates.fingerprint_tiers(p['prices']),ensure_ascii=False,sort_keys=True).encode()).hexdigest()
    c.execute('INSERT INTO competitor_price_history(product_id,checked,prices,fingerprint) VALUES(?,?,?,?)',(id,p.get('checkedAt'),raw,fingerprint))
   c.execute('INSERT INTO competitor_migrations VALUES(?,?)',(DETAIL_PRICES,now()))
 with crm_store.connect() as c:
  for id,name,path,payload in c.execute('SELECT id,name,category,payload FROM competitor_products').fetchall():
   p=json.loads(payload);group=category(name,p.get('categoryPath',''))
   if group!=path:
    p['category']=group;c.execute('UPDATE competitor_products SET category=?,payload=? WHERE id=?',(group,json.dumps(p,ensure_ascii=False),id))
 with crm_store.connect() as c:
  if not c.execute("SELECT 1 FROM competitor_migrations WHERE id='manufacturer-v2'").fetchone():
   for id,payload in c.execute('SELECT id,payload FROM competitor_products').fetchall():
    p=makers.enrich(json.loads(payload));c.execute('UPDATE competitor_products SET payload=? WHERE id=?',(json.dumps(p,ensure_ascii=False),id))
    c.execute('INSERT OR REPLACE INTO competitor_makers VALUES(?,?,?)',(id,p['manufacturerKey'],p['manufacturerLabel']))
    body,name,sku=search.document(p,BY_SOURCE.get(p['provider'],{}).get('name',''))
    c.execute('INSERT OR REPLACE INTO competitor_search VALUES(?,?,?,?)',(id,body,name,sku))
   c.execute('INSERT INTO competitor_migrations VALUES(?,?)',('manufacturer-v2',now()))
 with crm_store.connect() as c:
  if not c.execute("SELECT 1 FROM competitor_migrations WHERE id='manufacturer-v9-multipart-closures'").fetchone():
   for id,payload in c.execute("SELECT id,payload FROM competitor_products WHERE category IN ('Муфты','Кроссы и боксы')").fetchall():
    p=makers.enrich(json.loads(payload));c.execute('UPDATE competitor_products SET payload=? WHERE id=?',(json.dumps(p,ensure_ascii=False),id))
    c.execute('INSERT OR REPLACE INTO competitor_makers VALUES(?,?,?)',(id,p['manufacturerKey'],p['manufacturerLabel']))
    body,name,sku=search.document(p,BY_SOURCE.get(p['provider'],{}).get('name',''))
    c.execute('INSERT OR REPLACE INTO competitor_search VALUES(?,?,?,?)',(id,body,name,sku))
   c.execute('INSERT INTO competitor_migrations VALUES(?,?)',('manufacturer-v9-multipart-closures',now()))
 with crm_store.connect() as c:
  if not c.execute("SELECT 1 FROM competitor_migrations WHERE id='search-v3'").fetchone():
   for id,payload in c.execute('SELECT id,payload FROM competitor_products').fetchall():
    record=json.loads(payload);body,name,sku=search.document(record,BY_SOURCE.get(record['provider'],{}).get('name',''))
    c.execute('INSERT OR REPLACE INTO competitor_search VALUES(?,?,?,?)',(id,body,name,sku))
   c.execute('INSERT INTO competitor_migrations VALUES(?,?)',('search-v3',now()))
 with crm_store.connect() as c:
  if not c.execute("SELECT 1 FROM competitor_migrations WHERE id='price-sort-v1'").fetchone():
   for id,payload in c.execute('SELECT id,payload FROM competitor_products'):
    group,value=price_order(json.loads(payload).get('prices',[]));c.execute('INSERT OR REPLACE INTO competitor_price_sort VALUES(?,?,?)',(id,group,value))
   c.execute("INSERT OR IGNORE INTO competitor_migrations VALUES('price-sort-v1',?)",(now(),))
 bootstrap=ROOT/'app/competitors/bootstrap.json'
 if bootstrap.exists():
  for record in json.loads(bootstrap.read_text()):
   with crm_store.connect() as c:exists=c.execute('SELECT 1 FROM competitor_products WHERE id=?',(record['id'],)).fetchone()
   if not exists:save(record)

def date_product_prices(record):
 src=BY_SOURCE.get(record['provider'],{})
 checked=record.get('checkedAt')
 if record.get('provider')=='volsmart' and record.get('catalogueParser')=='network-scoped-v1' and record.get('detailCheckedAt'):
  # This adapter always replaces its prices on a successful detail parse.
  checked=record['detailCheckedAt']
 ambiguous=record.get('provider')=='osk' and bool(record.get('detailCheckedAt'))
 return dates.historic(record.get('prices',[]),checked,bool(src.get('documentPrices')),ambiguous)

def save(record,connection=None):
 record={**record,'category':category(record['name'],record.get('categoryPath',''))}
 if record.get('provider')=='lanset' and record.get('priceParser')!=LANSET_PARSER:
  record={**record,'prices':[],'availability':'','detailCheckedAt':None}
 record['prices']=dates.stamped(record.get('prices',[]),record.get('checkedAt'))
 listing_update=not record.get('detailCheckedAt')
 with (contextlib.nullcontext(connection) if connection is not None else crm_store.connect()) as c:
  old=c.execute('SELECT payload FROM competitor_products WHERE id=?',(record['id'],)).fetchone()
  if old:
   previous=json.loads(old[0]);previous['prices']=date_product_prices(previous)
   if BY_SOURCE.get(record['provider'],{}).get('documentPrices'):
    updates=set(record.get('documentUpdates',[]))
    kept=[p for p in previous.get('prices',[]) if p.get('origin')=='document' and p.get('documentId') not in updates]
    record['prices']=[p for p in record.get('prices',[]) if p.get('origin')=='document']
    if kept and not record['prices']:
     record['catalogueCheckedAt']=record.get('checkedAt');record['checkedAt']=previous.get('checkedAt')
    for offer in kept:
     if dates.fingerprint_tiers([offer])[0] not in dates.fingerprint_tiers(record['prices']):record['prices'].append(offer)
    record['properties']={**{k:v for k,v in previous.get('properties',{}).items() if k.startswith('Прайс:')},**record.get('properties',{})}
    for field in ['brandDeclaration','manufacturerDeclaration']:
     if not record.get(field) and previous.get(field):record[field]=previous[field]
   if not record.get('detailCheckedAt'):
    record['properties']=previous.get('properties',{});record['manufacturer']=previous.get('manufacturer','');record['detailCheckedAt']=previous.get('detailCheckedAt');record['sku']=record['sku'] or previous.get('sku','')
    if previous.get('detailCheckedAt'):
     src=BY_SOURCE.get(record['provider'],{})
     if src.get('adapter')=='extended' and not src.get('priceDocument') and src['id']!='kabis':
      record['detailPriceParser']=DETAIL_PRICES
      if src['id']=='component' and not record['prices'] and not record.get('priceText') and previous.get('detailPriceEvidence')=='own-product-offer':
       record.update(prices=previous['prices'],checkedAt=previous['checkedAt'],detailPriceEvidence='own-product-offer')
     else:
      record['listingPrices']=record['prices'];record['listingCheckedAt']=record['checkedAt'];record['prices']=previous.get('prices',[]);record['checkedAt']=previous['checkedAt']
   if listing_update:
    for field in ['manufacturerDeclaration','brandDeclaration','originCountry','originEvidence']:
     if field not in record and field in previous:record[field]=previous[field]
  group,value=price_order(record.get('prices',[]));c.execute('INSERT OR REPLACE INTO competitor_price_sort VALUES(?,?,?)',(record['id'],group,value))
  record=makers.enrich(record)
  c.execute('INSERT OR REPLACE INTO competitor_makers VALUES(?,?,?)',(record['id'],record['manufacturerKey'],record['manufacturerLabel']))
  serialized=json.dumps(record,ensure_ascii=False)
  c.execute('INSERT OR REPLACE INTO competitor_products VALUES(?,?,?,?,?,?,?,?)',(record['id'],record['provider'],record['category'],record['name'],record['sku'],serialized,int(bool(record['prices'])),record['checkedAt']))
  body,name,sku=search.document(record,BY_SOURCE.get(record['provider'],{}).get('name',''))
  c.execute('INSERT OR REPLACE INTO competitor_search VALUES(?,?,?,?)',(record['id'],body,name,sku))
  raw=json.dumps(record['prices'],ensure_ascii=False,sort_keys=True);fingerprint=hashlib.sha256(json.dumps(dates.fingerprint_tiers(record['prices']),ensure_ascii=False,sort_keys=True).encode()).hexdigest();prior=c.execute('SELECT fingerprint FROM competitor_price_history WHERE product_id=? ORDER BY seq DESC LIMIT 1',(record['id'],)).fetchone()
  if record.get('checkedAt') and (not prior or prior[0]!=fingerprint):c.execute('INSERT INTO competitor_price_history(product_id,checked,prices,fingerprint) VALUES(?,?,?,?)',(record['id'],record['checkedAt'],raw,fingerprint))

def save_many(records,add_only=False):
 imported=0
 with crm_store.connect() as connection:
  if add_only:connection.execute('BEGIN IMMEDIATE')
  for record in records:
   if add_only and connection.execute('SELECT 1 FROM competitor_products WHERE id=?',(record['id'],)).fetchone():continue
   save(record,connection);imported+=1
 return imported

def source_state(id,state):
 with crm_store.connect() as c:
  prior=c.execute('SELECT last_success FROM competitor_sources WHERE id=?',(id,)).fetchone();stamp=now();c.execute('INSERT OR REPLACE INTO competitor_sources VALUES(?,?,?,?)',(id,state,stamp,stamp if state=='ok' else prior[0] if prior else None))
def scrape_source(src,full=True,progress=None):
 if src.get('adapter')=='network':
  from competitor_sources_network import crawl
  try:
   for record in crawl(src):
    save(record)
    if progress:progress('catalog',src['id'])
   source_state(src['id'],'ok')
  except PermissionError:source_state(src['id'],'blocked')
  except Exception:source_state(src['id'],'partial')
  return
 if src['id']=='kabis':
  from competitor_sources_extended import kabis_products
  try:
   page=1
   while True:
    records,pagination=kabis_products(src,fetch(src,src['publicApi']+'?page='+str(page)+'&limit=100'))
    for record in records:save(record)
    if progress:progress('catalog',src['id'])
    if page>=int(pagination.get('totalPages') or pagination.get('pages') or 1):break
    page+=1;time.sleep(.15)
   source_state(src['id'],'ok')
  except Exception:source_state(src['id'],'partial')
  return
 if src.get('priceDocument'):
  from competitor_sources_extended import document_products
  try:
   for record in document_products(src,fetch_bytes(src,src['priceDocument'])):save(record)
   source_state(src['id'],'ok')
  except Exception:source_state(src['id'],'partial')
  return
 if src['id']=='mircable':
  from competitor_sources_extra import mircable
  try:
   for record in mircable(src,fetch(src,src['seeds'][0])):save(record)
   source_state(src['id'],'ok')
  except HTTPError as error:source_state(src['id'],'blocked' if error.code in (401,403,429) else 'partial')
  except Exception:source_state(src['id'],'partial')
  return
 queue=collections.deque(src['seeds']);scheduled=set(src['seeds']);seen=set();failed=False;found=0
 while queue:
  url=queue.popleft()
  if url in seen:continue
  seen.add(url)
  try:
   records,links=listing(src,url,fetch(src,url))
   found+=len(records)
   for record in records:save(record)
   for link in links:
    if link not in scheduled:queue.append(link);scheduled.add(link)
   if progress:progress('catalog',src['id'])
  except PermissionError:source_state(src['id'],'blocked');return
  except HTTPError as error:
   failed=True
   if error.code in (401,403,429):source_state(src['id'],'blocked');return
  except Exception:failed=True
  time.sleep(.15)
 if full:
  with crm_store.connect() as c:records=[json.loads(r[0]) for r in c.execute('SELECT payload FROM competitor_products WHERE provider=?',(src['id'],))]
  for record in records:
   try:save(details(src,record,fetch(src,record['url'])))
   except PermissionError:source_state(src['id'],'blocked');return
   except HTTPError as error:
    failed=True
    if error.code in (401,403,429):source_state(src['id'],'blocked');return
   except Exception:failed=True
   if progress:progress('details',src['id'])
   time.sleep(.15)
 source_state(src['id'],'partial' if failed or not found else 'ok')

def run(job,source_ids,full):
 def progress(phase,source):
  with crm_store.connect() as c:c.execute('UPDATE competitor_jobs SET phase=?,source=? WHERE id=?',(phase,source,job))
 try:
  with ThreadPoolExecutor(max_workers=7) as pool:
   for future in as_completed([pool.submit(scrape_source,BY_SOURCE[id],full,progress) for id in source_ids]):future.result()
  state='completed'
 except Exception:state='error'
 with crm_store.connect() as c:c.execute('UPDATE competitor_jobs SET state=?,finished=? WHERE id=?',(state,now(),job))

# Every worker and the CLI share this lock beside the persistent database.
# Keep the same inode: only close the descriptor; never delete the file.
_JOB_FIELDS=('id','state','started','finished','phase','source')

def _job_lock():
 lock=crm_store.DB.with_name('competitor-refresh.lock').open('a')
 try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 except BlockingIOError:
  lock.close()
  return None
 except BaseException:
  lock.close()
  raise
 return lock

def _latest_job(c):
 return c.execute('SELECT '+','.join(_JOB_FIELDS)+' FROM competitor_jobs ORDER BY started DESC LIMIT 1').fetchone()

def _mark_interrupted(c):
 c.execute("UPDATE competitor_jobs SET state='interrupted',finished=? WHERE state='running'",(now(),))

def current_job():
 with crm_store.connect() as c:
  prior=_latest_job(c)
  if not prior or prior[1]!='running':return prior
  lock=_job_lock()
  if lock is None:return prior
  with lock:
   # The live job may have finished between the read and lock acquisition.
   _mark_interrupted(c)
   result=_latest_job(c)
   c.commit()
   return result

def _run_holding_lock(lock,job,source_ids,full):
 with lock:
  run(job,source_ids,full)

def start(actor,source_ids=None,full=True,background=True):
 if source_ids is None:source_ids=list(BY_SOURCE)
 if not isinstance(source_ids,list) or not source_ids or any(id not in BY_SOURCE for id in source_ids):raise ValueError('Unknown source')
 lock=_job_lock()
 if lock is None:
  # If another caller acquired the lock but has not written a row yet,
  # report busy without starting another crawl.
  with crm_store.connect() as c:prior=_latest_job(c)
  return prior[0] if prior and prior[1]=='running' else None
 try:
  with crm_store.connect() as c:
   _mark_interrupted(c)
   prior=_latest_job(c)
   if prior and prior[1]!='interrupted' and time.time()-prior[2]<30:return prior[0]
   job=uuid.uuid4().hex;c.execute('INSERT INTO competitor_jobs VALUES(?,?,?,?,?,?,?)',(job,'running',time.time(),None,actor,'catalog',''))
  args=(lock,job,list(dict.fromkeys(source_ids)),full)
  if background:
   threading.Thread(target=_run_holding_lock,args=args,name='competitors-refresh',daemon=True).start()
   lock=None  # The worker now owns the descriptor.
  else:_run_holding_lock(*args)
  return job
 finally:
  if lock is not None:lock.close()

def schedule_due():
 row=current_job()
 return not row or (row[1]!='running' and time.time()-row[2]>=86400)

def register(app,owner):
 from flask import jsonify,request,g,send_from_directory,redirect
 init()
 @app.get('/competitors')
 def competitors_redirect():return redirect('/competitors/')
 @app.get('/competitors/')
 def competitors_index():return send_from_directory(ROOT/'app/competitors','index.html')
 @app.get('/competitors/api/products')
 def competitor_products():
  try:page=max(1,min(100000,int(request.args.get('page','1'))))
  except ValueError:return jsonify(error='Некорректная страница'),400
  try:per_page=int(request.args.get('perPage','20'))
  except ValueError:return jsonify(error='Некорректное количество результатов'),400
  if per_page not in (20,50,100,200):return jsonify(error='Выберите 20, 50, 100 или 200 результатов'),400
  sort=request.args.get('sort','price')
  if sort not in ('price','relevance'):return jsonify(error='Некорректная сортировка'),400
  mode=request.args.get('match','all')
  if mode not in ('all','any','exact'):return jsonify(error='Некорректный режим поиска'),400
  clauses=[];args=[]
  for key in ['provider','category']:
   value=request.args.get(key,'')
   if key=='category' and value=='Муфты и оптические боксы':
    clauses.append('p.category IN (?,?)');args.extend(['Муфты','Кроссы и боксы'])
   elif key=='category' and value=='Муфты':
    clauses.append("(p.category=? OR (p.category=? AND instr(s.name,?)>0))");args.extend(['Муфты','Кроссы и боксы',search.normalize('муфт')])
   elif value:clauses.append('p.'+key+'=?');args.append(value)
  region=request.args.get('region','')
  if region:
   ids=[s['id'] for s in SOURCES if source_in_region(s['id'],region)]
   if ids:clauses.append('p.provider IN ('+','.join('?' for _ in ids)+')');args.extend(ids)
   else:clauses.append('0')
  q=request.args.get('q','').strip()[:200];words=search.terms(q)
  if q and not words:clauses.append('0')
  if words:
   clauses.append('('+(' OR ' if mode=='any' else ' AND ').join('instr(s.body,?)>0' for word in words)+')');args.extend(words)
  if request.args.get('priced')=='1':clauses.append('ps.min_amount IS NOT NULL')
  manufacturer=request.args.get('manufacturer','')
  if manufacturer:clauses.append('m.maker_key=?');args.append(manufacturer)
  pattern=search.strict_pattern(q) if mode=='exact' else None
  if q and mode=='exact':clauses.append('strict_product_match(p.name,p.sku)=1')
  rank_args=[];rank='p.name,p.provider'
  if words:
   phrase=search.normalize(q);rank_args=[phrase,phrase,phrase,phrase]
   rank="(CASE WHEN replace(s.sku,' ','')=replace(?,' ','') THEN 10000 ELSE 0 END+CASE WHEN s.name=? THEN 80 ELSE 0 END+CASE WHEN instr(s.name,?)>0 THEN 40 ELSE 0 END+CASE WHEN instr(s.name,?)=1 THEN 70 ELSE 0 END"
   for word in words:
    rank+='+CASE WHEN instr(s.sku,?)>0 THEN 20 ELSE 0 END+CASE WHEN instr(s.name,?)>0 THEN 30 ELSE 0 END';rank_args.extend([word,word])
    if word.isdigit():rank+="+CASE WHEN instr(' '||s.name||' ',?)>0 THEN 40 ELSE 0 END";rank_args.append(' '+word+' ')
   rank+=') DESC,p.name,p.provider'
  rank='CASE WHEN ps.min_amount IS NULL THEN 1 ELSE 0 END,'+('ps.currency_order,ps.min_amount,' if sort=='price' else '')+rank
  rank+=',p.id'
  source_sql=' FROM competitor_products p LEFT JOIN competitor_price_sort ps ON ps.product_id=p.id JOIN competitor_search s ON s.id=p.id JOIN competitor_makers m ON m.product_id=p.id'+(' WHERE '+' AND '.join(clauses) if clauses else '')
  sql='SELECT p.payload'+source_sql+' ORDER BY '+rank+' LIMIT ? OFFSET ?'
  with crm_store.connect() as c:
   c.create_function('strict_product_match',2,lambda name,sku:int(bool(search.strict_highlights(dict(name=name,sku=sku),pattern))))
   manufacturer_options=[{'id':key,'name':label} for key,label in c.execute('SELECT DISTINCT m.maker_key,m.maker_label FROM competitor_makers m JOIN competitor_products p ON p.id=m.product_id ORDER BY m.maker_label')]
   result_suppliers=[dict(id=id,name=BY_SOURCE.get(id,{}).get('name',id),count=count) for id,count in c.execute('SELECT p.provider,count(*)'+source_sql+' GROUP BY p.provider',args)]
   total=sum(s['count'] for s in result_suppliers);supplier_count=len(result_suppliers)
   total_pages=max(1,(total+per_page-1)//per_page);page=min(page,total_pages)
   rows=c.execute(sql,args+rank_args+[per_page+1,(page-1)*per_page]).fetchall();states={r[0]:dict(zip(['state','checkedAt','lastSuccess'],r[1:])) for r in c.execute('SELECT * FROM competitor_sources')}
  job=current_job()
  products=[json.loads(r[0]) for r in rows[:per_page]]
  for p in products:
   p['searchMatches']=search.strict_highlights(p,pattern) if mode=='exact' else search.highlights(p,words,BY_SOURCE.get(p['provider'],{}).get('name','')) if words else []
   p['supplierPresence']=PRESENCE.get(p['provider'],{})
   p['prices']=date_product_prices(p)
  return jsonify(products=products,hasNext=len(rows)>per_page,page=page,perPage=per_page,total=total,totalPages=total_pages,supplierCount=supplier_count,resultSuppliers=result_suppliers,sort=sort,match=mode,categories=CATEGORIES,regions=REGIONS,manufacturers=manufacturer_options,sources=[{**s,'presence':PRESENCE.get(s['id'],{}),'matchesRegion':source_in_region(s['id'],region),'status':states.get(s['id'])} for s in SOURCES],job=dict(zip(_JOB_FIELDS,job)) if job else None,canRefresh=g.user.get('role')=='admin' and g.user.get('login')==owner)
 @app.get('/competitors/api/product/<id>')
 def competitor_product(id):
  with crm_store.connect() as c:
   row=c.execute('SELECT payload FROM competitor_products WHERE id=?',(id,)).fetchone();history=[dict(zip(['checkedAt','prices'],(r[0],json.loads(r[1])))) for r in c.execute('SELECT checked,prices FROM competitor_price_history WHERE product_id=? ORDER BY seq DESC LIMIT 100',(id,))]
  if not row:return jsonify(error='Товар не найден'),404
  product=json.loads(row[0]);product['prices']=date_product_prices(product)
  mixed=bool(BY_SOURCE.get(product['provider'],{}).get('documentPrices'))
  for item in history:item['prices']=dates.historic(item['prices'],item['checkedAt'],mixed,product['provider'] in ('osk','volsmart'))
  return jsonify(product=product,history=history)
 @app.post('/competitors/api/manufacturers')
 def competitor_manufacturer_metadata():
  if g.user.get('role')!='admin' or g.user.get('login')!=owner:return jsonify(error='Доступно только владельцу портала'),403
  payload=request.get_json(silent=True);allowed={'manufacturerDeclaration','brandDeclaration','originCountry','originEvidence','manufacturerClaimsCheckedAt'}
  if not isinstance(payload,dict) or not isinstance(payload.get('items'),list) or len(payload['items'])>1000:return jsonify(error='Некорректные данные'),400
  items=payload['items']
  if any(not isinstance(item,dict) or set(item)-({'id'}|allowed) or not re.fullmatch(r'[a-f0-9]{20}',str(item.get('id',''))) or any(not isinstance(v,str) or len(v)>200 for k,v in item.items() if k!='id') for item in items):return jsonify(error='Некорректные поля'),400
  with crm_store.connect() as c:
   c.execute('BEGIN IMMEDIATE');records=[]
   for item in items:
    row=c.execute('SELECT payload FROM competitor_products WHERE id=?',(item['id'],)).fetchone()
    if row is None:return jsonify(error='Товар не найден'),404
    record=json.loads(row[0]);record.update({k:v for k,v in item.items() if k in allowed});records.append(makers.enrich(record))
   for record in records:
    c.execute('UPDATE competitor_products SET payload=? WHERE id=?',(json.dumps(record,ensure_ascii=False),record['id']))
    c.execute('INSERT OR REPLACE INTO competitor_makers VALUES(?,?,?)',(record['id'],record['manufacturerKey'],record['manufacturerLabel']))
    body,name,sku=search.document(record,BY_SOURCE.get(record['provider'],{}).get('name',''))
    c.execute('INSERT OR REPLACE INTO competitor_search VALUES(?,?,?,?)',(record['id'],body,name,sku))
  return jsonify(updated=len(records))

 @app.post('/competitors/api/refresh')
 def competitor_refresh():
  if g.user.get('role')!='admin' or g.user.get('login')!=owner:return jsonify(error='Доступно только владельцу портала'),403
  payload=request.get_json(silent=True)
  if payload is None:payload={}
  if not isinstance(payload,dict):return jsonify(error='Некорректный запрос'),400
  try:job=start(g.user['login'],payload.get('sources'),True)
  except (ValueError,TypeError):return jsonify(error='Неизвестный источник'),400
  if job is None:return jsonify(error='Обновление уже запускается'),409
  return jsonify(jobId=job),202

 @app.post('/competitors/api/import')
 def competitor_import():
  if g.user.get('role')!='admin' or g.user.get('login')!=owner:return jsonify(error='Доступно только владельцу портала'),403
  request.max_content_length=10_000_000
  payload=request.get_json(silent=True)
  if not isinstance(payload,dict) or not isinstance(payload.get('products'),list) or len(payload['products'])>20000:return jsonify(error='Некорректные данные'),400
  records=[]
  for record in payload['products']:
   if not isinstance(record,dict) or record.get('provider') not in BY_SOURCE:return jsonify(error='Неизвестный источник'),400
   src=BY_SOURCE[record['provider']]
   if src['id']=='etm':
    from competitor_sources_extended import scope_allowed
    if not scope_allowed(src,record.get('sourceCategoryUrl','')):return jsonify(error='Товар вне разрешённого раздела ЭТМ'),400
   if not safe_url(src,record.get('url','')) or not isinstance(record.get('name'),str) or not record['name'].strip() or not dates.valid_checked(record.get('checkedAt')):return jsonify(error='Некорректный товар'),400
   source_id=record.get('sourceProductId','') if src['id']=='mircable' or src.get('priceDocument') or src.get('documentPrices') else ''
   if (src['id']=='mircable' or src.get('priceDocument') or src.get('documentPrices')) and (not isinstance(source_id,str) or not source_id and not src.get('documentPrices') or source_id and not re.fullmatch(r'[a-zA-Z0-9_-]{1,160}',source_id)):return jsonify(error='Некорректный идентификатор'),400
   if record.get('id')!=product_id(src,canonical(src,record['url']),source_id):return jsonify(error='Некорректный идентификатор'),400
   if not isinstance(record.get('prices'),list) or len(record['prices'])>1000:return jsonify(error='Некорректные цены'),400
   for row in record['prices']:
    if not isinstance(row,dict) or not money(row.get('amount','')) or row.get('currency','') not in ('','RUB','RUR','USD','EUR') or not dates.valid_import_price(row):return jsonify(error='Некорректная цена'),400
   records.append(record)
  imported=save_many(records,add_only=payload.get('addOnly') is True)
  return jsonify(imported=imported,skipped=len(records)-imported)
