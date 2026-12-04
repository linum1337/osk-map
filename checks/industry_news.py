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
 print('PASS digest: ZIP/HTML schema, plain text, source/license links, owner management boundary, CSRF, preview-before-publish, idempotence, invalid archives/URLs/dates, manager reading and Valeria denial')
