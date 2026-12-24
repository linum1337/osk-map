"""Digest imports are previewed, atomic, idempotent and safe for restricted users."""
import io,os,sys,tempfile,base64,json,zipfile
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root))
html='''<!doctype html><main><header><h1>Выпуск</h1><p><time datetime="2026-12-04">Дата</time></p><p>Обзор</p></header><article><h2>Оптическая линия</h2><p><time datetime="2026-12-03">Дата</time></p><p>Текст &amp; данные<script>alert(1)</script></p><p>Источник: <a href="https://factory.example/news/1">Завод</a></p><figure><img src="https://factory.example/photo.jpg" onerror="alert(1)" alt="Фото"><figcaption>Автор <a href="https://factory.example/license">Лицензия</a></figcaption></figure></article></main>'''
def archive(text=html,name='digest.html'):
 out=io.BytesIO()
 with zipfile.ZipFile(out,'w') as z:z.writestr(name,text)
 return out.getvalue()
with tempfile.TemporaryDirectory() as tmp:
 os.environ.update(DATA_DIR=tmp,APP_USER='admin',APP_PASSWORD='news-fixture-password')
 import server,news_store,crm_store
 c=server.app.test_client();auth=lambda login:{'Authorization':'Basic '+base64.b64encode((login+':news-fixture-password').encode()).decode(),'X-Requested-With':'OSK-Map'}
 for name,role in [('News Reader','manager'),('Валерия Алексеева','warehouse')]:assert c.post('/api/admin/accounts',headers=auth('admin'),json={'login':name,'role':role,'password':'news-fixture-password'}).status_code==201
 assert c.get('/api/industry-news').status_code==401
 assert c.get('/api/industry-news',headers=auth('Валерия Алексеева')).status_code==403
 assert c.get('/api/industry-news',headers=auth('News Reader')).status_code==200
 assert c.post('/api/admin/news/preview',headers=auth('News Reader')).status_code==403
 assert c.post('/api/admin/news/preview',headers={'Authorization':auth('admin')['Authorization']}).status_code==403
 def preview(raw):return c.post('/api/admin/news/preview',headers=auth('admin'),data={'file':(io.BytesIO(raw),'digest.zip')})
 p=preview(archive());assert p.status_code==200,p.data;d=p.json;assert d['new']==1 and d['articles'][0]['paragraphs']==['Текст & данные'];assert 'onerror' not in json.dumps(d)
 assert c.get('/api/industry-news',headers=auth('admin')).json['articles']==[]
 body={'token':d['token'],'confirm':True};assert c.post('/api/admin/news/apply',headers=auth('admin'),json=body).json=={'added':1,'skipped':0}
 assert c.post('/api/admin/news/apply',headers=auth('admin'),json=body).json=={'added':1,'skipped':0}
 p=preview(archive()).json;assert p['new']==0
 assert c.post('/api/admin/news/apply',headers=auth('admin'),json={'token':p['token'],'confirm':True}).json=={'added':0,'skipped':1}
 for bad in [archive(html,'../digest.html'),archive(html.replace('https://factory.example/news/1','javascript:alert(1)')),b'bad zip',archive(html.replace('2026-12-03','bad-date'))]:assert preview(bad).status_code==400
 with crm_store.connect() as db:assert db.execute('SELECT COUNT(*) FROM industry_news').fetchone()[0]==1
 assert c.get('/api/industry-news?page=0',headers=auth('admin')).status_code==400
 assert c.get('/api/industry-news',headers=auth('News Reader')).json['articles'][0]['sources'][0]['url']=='https://factory.example/news/1'
 home=c.get('/',headers=auth('News Reader')).get_data(as_text=True);assert 'id="industry-news"' in home
 # The ten-day deadline uses portal insertion time, not the source's date.
 from unittest.mock import patch
 from time import time
 now=int(time());cutoff=now-news_store.RETENTION_SECONDS
 article_id=d['articles'][0]['id']
 with crm_store.connect() as db:
  db.execute('UPDATE industry_news SET created=?,published=? WHERE id=?',(cutoff+1,'2000-01-01',article_id))
 with patch.object(news_store.time,'time',return_value=now):
  assert len(c.get('/api/industry-news',headers=auth('News Reader')).json['articles'])==1
  assert news_store.purge_expired(now)==0
  with crm_store.connect() as db:db.execute('UPDATE industry_news SET created=? WHERE id=?',(cutoff,article_id))
  assert c.get('/api/industry-news',headers=auth('News Reader')).json['articles']==[]
  assert news_store.purge_expired(now)==1 and news_store.purge_expired(now)==0
  with crm_store.connect() as db:
   assert db.execute('SELECT COUNT(*) FROM industry_news').fetchone()[0]==0
   assert db.execute('SELECT id FROM news_retired_ids').fetchall()==[(article_id,)]
   assert db.execute('SELECT COUNT(*) FROM news_imports').fetchone()[0]==1
  p=preview(archive()).json;assert p['new']==0
  assert c.post('/api/admin/news/apply',headers=auth('admin'),json={'token':p['token'],'confirm':True}).json=={'added':0,'skipped':1}
  assert c.get('/api/industry-news',headers=auth('News Reader')).json['articles']==[]
 print('PASS retention: portal timestamp cutoff, physical deletion, unrelated import history preserved and expired content not restored')
 print('PASS digest: ZIP/HTML schema, plain text, source/license links, owner management boundary, CSRF, preview-before-publish, idempotence, invalid archives/URLs/dates, manager reading and Valeria denial')

 # Distinct feeds preserve all original grants and globally deduplicate sources.
 def news_page(category=None,page=1,login='News Reader'):
  url='/api/industry-news?page='+str(page)+('' if category is None else '&category='+category)
  return c.get(url,headers=auth(login))
 assert news_page('sales',login='Валерия Алексеева').status_code==403
 assert news_page('invalid').status_code==400
 def digest(title,src,day='2026-12-24',main_attr='',article_attr=''):
  return (f'<main {main_attr}><header><h1>Выпуск</h1><time datetime="{day}"></time></header>'
          f'<article {article_attr}><h2>{title}</h2><time datetime="{day}"></time>'
          f'<figure><img src="https://upload.wikimedia.org/wikipedia/commons/7/77/Fiberkabel.jpg" alt="Фото"><figcaption>Старая подпись</figcaption></figure>'
          f'<p>Проверяемый текст</p><p>Источник: <a href="{src}">Прямой источник</a></p></article></main>')
 def upload(text,category=None):
  data={'file':(io.BytesIO(archive(text)),'test.zip')}
  if category is not None:data['category']=category
  return c.post('/api/admin/news/preview',headers=auth('admin'),data=data)
 def publish(text,category=None):
  res=upload(text,category);assert res.status_code==200,res.data
  data=res.json;result=c.post('/api/admin/news/apply',headers=auth('admin'),json={'token':data['token'],'confirm':True})
  assert result.status_code==200,result.data
  return data,result.json
 assert upload(digest('Проверка','https://fixture.example/bad',main_attr='data-category="unknown"')).status_code==400
 assert upload(digest('Проверка','https://fixture.example/bad'),'unknown').status_code==400
 assert upload(digest('Проверка','https://fixture.example/bad',article_attr='data-category="unknown"')).status_code==400
 a,r=publish(digest('Отраслевой выпуск','https://fixture.example/industry'));assert a['articles'][0]['category']=='industry' and r['added']==1
 a,r=publish(digest('Рыночный выпуск','https://fixture.example/sales',main_attr='data-category="sales"'));assert a['articles'][0]['category']=='sales' and r['added']==1
 a,r=publish(digest('Выбор в админке','https://fixture.example/sales-ui'),'sales');assert a['articles'][0]['category']=='sales' and r['added']==1
 a,r=publish(digest('Индивидуальный выбор','https://fixture.example/sales-article',article_attr='data-category="sales"'));assert a['articles'][0]['category']=='sales' and r['added']==1
 a,r=publish(digest('Явный выбор отрасли','https://fixture.example/forced-industry',main_attr='data-category="sales"'),'industry');assert a['articles'][0]['category']=='industry' and r['added']==1
 a,r=publish(digest('Рыночный выпуск','https://fixture.example/sales'),'industry');assert r=={'added':0,'skipped':1}
 assert [x['title'] for x in news_page('sales').json['articles']]==['Индивидуальный выбор','Выбор в админке','Рыночный выпуск']
 assert {x['title'] for x in news_page().json['articles']}=={'Отраслевой выпуск','Явный выбор отрасли'}
 # Simulate the real pre-update data format (no category) for all ten exact keys, preserving insertion metadata.
 originals={}
 for published,title,source in news_store.SALES_ARTICLE_KEYS:
  a,r=publish(digest(title,source,published));assert r['added']==1
  article_id=a['articles'][0]['id']
  with crm_store.connect() as db:
   row=db.execute('SELECT published,data,created FROM industry_news WHERE id=?',(article_id,)).fetchone()
   payload=json.loads(row[1]);payload.pop('category')
   db.execute('UPDATE industry_news SET data=? WHERE id=?',(json.dumps(payload,ensure_ascii=False),article_id))
   originals[article_id]=(row[0],payload,row[2])
 a,r=publish(digest(news_store.SALES_ARTICLE_KEYS[0][1],'https://fixture.example/different-source'));assert r['added']==1
 lookalike_id=a['articles'][0]['id']
 # A source ID by itself is insufficient: date/title must both match.
 with crm_store.connect() as db:
  sample_id=next(iter(originals));p,exact,created=originals[sample_id]
  wrong={**exact,'title':exact['title']+' extra'}
  db.execute('UPDATE industry_news SET data=? WHERE id=?',(json.dumps(wrong,ensure_ascii=False),sample_id))
  assert news_store.reclassify_sales(db)==9
  assert json.loads(db.execute('SELECT data FROM industry_news WHERE id=?',(sample_id,)).fetchone()[0])==wrong
  db.execute('UPDATE industry_news SET data=?,published=? WHERE id=?',(json.dumps(exact,ensure_ascii=False),'2026-12-20',sample_id))
  assert news_store.reclassify_sales(db)==0
  db.execute('UPDATE industry_news SET published=? WHERE id=?',(p,sample_id))
  assert news_store.reclassify_sales(db)==1
  assert news_store.reclassify_sales(db)==0
  assert json.loads(db.execute('SELECT data FROM industry_news WHERE id=?',(lookalike_id,)).fetchone()[0])['category']=='industry'
  for article_id,(published,old,created) in originals.items():
   row=db.execute('SELECT published,data,created FROM industry_news WHERE id=?',(article_id,)).fetchone()
   assert row[0]==published and row[2]==created
   new=json.loads(row[1]);assert new.pop('category')=='sales'
   if old['title']=='Кабель НАГ на 8 волокон — 33,71 ₽/м':
    photo=new.pop('images')[0];old={k:v for k,v in old.items() if k!='images'}
    assert photo['url']=='https://www.optik-sk.ru/image/cache/catalog/kabel-osk/opticheskij-drop-oskd-k-2-400x400.jpg'
    assert 'не изделие НАГ' in photo['caption'][0]['text']
   assert new==old,(article_id,new,old)
 # Independent page sequences: 13 sales, three other articles; no duplicate/lost records.
 sales=[];page_no=1
 while True:
  d=news_page('sales',page_no).json;sales.extend(x['id'] for x in d['articles'])
  if not d['hasNext']:break
  page_no+=1
 industry=news_page('industry').json['articles']
 assert len(sales)==13==len(set(sales)) and set(sales).isdisjoint(x['id'] for x in industry)
 assert len(industry)==3
 assert home.index('id="sales-news"')<home.index('id="industry-news"')
 print('PASS sales: UI/API category selection, explicit HTML category, unknown category rejection, 10 exact date/title/source migration, unchanged article metadata, guarded cable photo, duplicate source and independent pagination')

