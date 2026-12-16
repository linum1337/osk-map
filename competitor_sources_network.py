"""Product-scoped Optiktorg and Volsmart adapters; document prices stay in runtime storage."""
import re,html as html_lib,importlib.util
from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED
from urllib.error import HTTPError
from urllib.parse import urlsplit,urljoin
from bs4 import BeautifulSoup
import competitor_catalog as c

PARSER='lxml' if importlib.util.find_spec('lxml') else 'html.parser'
EXCLUDED_VOLS=r'^/catalog/(?:sip|elektrika)(?:/|$)'
def allowed(src,url):
 if not c.safe_url(src,url):return False
 p=urlsplit(url).path
 return bool(re.match(r'^/product/[^/]+/$',p)) if src['id']=='optiktorg' else bool(re.match(r'^/catalog/(?:[^/]+/)+\d+/$',p)) and not re.search(EXCLUDED_VOLS,p)

def volsmart_prices(root):
 offers=[];requests=[]
 for cost in root.select('.cost.prices'):
  # Only sibling labels/prices inside the current product price block.
  label='Цена на странице'
  for node in cost.find_all('div',recursive=False):
   classes=node.get('class',[]);raw=c.text(node)
   if 'price_name' in classes:
    if re.search('запрос|авторизац|войдите',raw,re.I):requests.append(label+': '+raw)
    else:label=raw or label
   elif 'price' in classes:
    m=re.search(r'(\d[\d\s\xa0]*(?:[.,]\d+)?)\s*(?:руб|₽)',raw)
    unit=re.search(r'/\s*([^\s]+)',raw)
    offer=c.price(label,m[1] if m else '',unit=unit[1] if unit else '',currency='RUB')
    if offer:c.dates.from_offer_node(offer,node)
    if offer and offer not in offers:offers.append(offer)
    elif re.search('запрос|авторизац|войдите',raw,re.I):requests.append(label+': '+raw)
 return offers,'; '.join(dict.fromkeys(requests))

def listing(src,url,html):
 soup=BeautifulSoup(html,PARSER);records=[];links=set()
 selector='.product-card' if src['id']=='optiktorg' else '.catalog_item'
 title=c.text(soup.select_one('h1'))
 for card in soup.select(selector):
  a=card.select_one('.product-title a' if src['id']=='optiktorg' else '.item-title a')
  if not a:continue
  link=c.canonical(src,urljoin(url,a.get('href','')))
  if not link or not allowed(src,link):continue
  p=c.make(src,link,c.text(a),category_path=title)
  sku=card.select_one('.product-sku, .article');p['sku']=re.sub(r'^(?:Арт\.?|Артикул)\s*:?\s*','',c.text(sku),flags=re.I)
  p['availability']=c.text(card.select_one('.product-stock, .item-stock'))
  if src['id']=='volsmart':p['prices'],p['priceNotes']=volsmart_prices(card)
  else:p['prices']=[]
  if p.get('priceNotes') and not p['prices']:p['priceText']=p['priceNotes']
  records.append(p)
 for a in soup.select('a[href]'):
  u=c.canonical(src,urljoin(url,a['href']))
  if not u:continue
  path=urlsplit(u).path
  if src['id']=='optiktorg' and (path.startswith('/shop/') or path.startswith('/product-category/')):links.add(u)
  elif src['id']=='volsmart' and path.startswith('/catalog/') and not re.search(EXCLUDED_VOLS,path) and not re.search(r'/\d+/$',path):links.add(u)
 return records,sorted(links)

def details(src,record,html):
 s=BeautifulSoup(html,PARSER);title=c.text(s.select_one('h1'))
 if not title or c.norm(title)!=c.norm(record['name']):raise ValueError('Different current product')
 root=s.select_one('.single-product-layout .product-info' if src['id']=='optiktorg' else '.catalog_detail > .item_main_info')
 if root is None:raise ValueError('Current product scope missing')
 out={**record,'properties':{},'detailCheckedAt':c.now(),'catalogueParser':'network-scoped-v1'}
 if src['id']=='volsmart':
  # Bitrix breadcrumbs contain hidden full-catalog menus; only active breadcrumb anchors belong to this product.
  out['categoryPath']=' / '.join(c.text(x) for x in s.select('a[id^="bx_breadcrumb_"]'))
 else:
  crumb=s.select_one('nav.woocommerce-breadcrumb');leaf=root.find('div',recursive=False)
  out['categoryPath']=c.text(crumb) if crumb else c.text(leaf) if leaf and not leaf.get('class') and len(c.text(leaf))<150 else ''
 out['availability']=c.text(root.select_one('.product-stock, .item-stock'))
 if src['id']=='optiktorg':
  meta=root.select_one('.product-meta strong');out['sku']=c.text(meta)
  out['prices']=[];out['priceText']=''
  if re.search(r'(?<![а-яa-z])ОПТИКТОРГ(?![а-яa-z])',title,re.I):out['brandDeclaration']='ОПТИКТОРГ'
  description=s.select_one('#tab-description, .product-description-full, .product-tabs .tab-content') or root.select_one('.product-description')
 else:
  out['sku']=re.sub(r'^Артикул\s*:?\s*','',c.text(root.select_one('.article')),flags=re.I)
  brand=root.select_one('.brand img[alt]')
  if brand and brand.get('alt','').strip():out['brandDeclaration']=brand['alt'].strip()
  out['prices'],out['priceNotes']=volsmart_prices(root)
  if not out['prices']:out['priceText']=out['priceNotes']
  description=s.select_one('.detail_text')
 for row in s.select('.props_list tr, .product-attributes tr, .woocommerce-product-attributes tr'):
  if row.find_parent(class_=re.compile('recommend|similar|viewed',re.I)):continue
  cells=row.find_all(['th','td'],recursive=False)
  if len(cells)==2:
   key,value=map(c.text,cells)
   if key and value and len(key)<100 and len(value)<1000:out['properties'][key]=value;c.makers.declaration(out,key,value)
 if description:out['description']=c.text(description)[:20000]
 if src['id']=='volsmart' and out.get('priceNotes'):out['properties']['Другие виды цен']=out['priceNotes']
 images=[]
 for img in s.select('.product-gallery img[src], .catalog_detail > .item_main_info .item_slider img[src]'):
  u=urljoin(record['url'],img.get('src',''))
  if c.safe_url(src,u) and u not in images:images.append(u)
 out['images']=images
 return c.makers.read_claims(out,s)

def crawl(src,fetch=c.fetch,progress=None):
 xml=fetch(src,src['sitemap']);urls=[]
 for raw in re.findall(r'<loc>(.*?)</loc>',xml):
  url=c.canonical(src,html_lib.unescape(raw))
  if url and allowed(src,url) and url not in urls:urls.append(url)
 if not urls:raise ValueError('No product links in sitemap')
 failed=[];completed=0
 def get(url):
  raw=fetch(src,url);heading=re.search(r'<h1\b[^>]*>([\s\S]*?)</h1>',raw,re.I);name=c.text(BeautifulSoup(heading[1],PARSER)) if heading else ''
  if not name:raise ValueError('Product title missing')
  record=c.make(src,url,name)
  return details(src,record,raw)
 pool=ThreadPoolExecutor(max_workers=4);iterator=iter(urls);pending={};rate_failures=0
 try:
  for url in list(urls[:4]):pending[pool.submit(get,url)]=url
  for _ in range(min(4,len(urls))):next(iterator)
  while pending:
   done,_=wait(pending,return_when=FIRST_COMPLETED)
   for future in done:
    url=pending.pop(future)
    try:
     record=future.result();rate_failures=0;yield record
    except Exception as error:
     failed.append({'url':url,'error':str(error)[:200]})
     if isinstance(error,HTTPError) and error.code in (403,429,503):
      rate_failures+=1
      if rate_failures>=3:raise PermissionError('Catalogue temporarily limits automated requests') from error
    completed+=1
    if progress:progress(completed,len(urls),failed)
    next_url=next(iterator,None)
    if next_url:pending[pool.submit(get,next_url)]=next_url
 finally:pool.shutdown(wait=True,cancel_futures=True)
 if failed:raise RuntimeError('Some product pages failed: '+str(len(failed)))
