"""Only deliberate sales opens, no background fetches, per-day dedupe, owner report and expiry."""
import os,sys,tempfile,base64,json,time,datetime as dt,io
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as tmp:
 os.environ.update(DATA_DIR=tmp,APP_USER='admin',APP_PASSWORD='news-fixture-password')
 import server,crm_store,activity_store as a,admin_store
 c=server.app.test_client()
 auth=lambda name:{'Authorization':'Basic '+base64.b64encode((name+':news-fixture-password').encode()).decode(),'X-Requested-With':'OSK-Map'}
 admin=auth('admin');reader=auth('Reader');other=auth('Other');warehouse=auth('Валерия Алексеева')
 post=lambda body,headers=reader:c.post('/api/activity/sales-news-open',json=body,headers=headers)
 report=lambda day,headers=admin:c.get('/api/admin/manager-desk/sales-news?day='+day,headers=headers)
 for name,role in [('Reader','manager'),('Other','manager'),('Валерия Алексеева','warehouse')]:
  assert c.post('/api/admin/accounts',headers=admin,json={'login':name,'role':role,'password':'news-fixture-password'}).status_code==201
 u=next(u for u in admin_store.users('admin') if u['login']=='Other')
 assert c.post('/api/admin/accounts/change',headers=admin,json={'login':u['login'],'version':u['version'],'action':'permissions','permissions':{**u['permissions'],'administration':True}}).status_code==200
 stamp=a.now(); today=a.sales_day(stamp).isoformat(); before=(a.sales_day(stamp)-dt.timedelta(days=1)).isoformat()
 with crm_store.connect() as db:
  for id,cat,created in [('a'*24,'sales',stamp//1000),('b'*24,'industry',stamp//1000),('c'*24,'sales',stamp//1000-864000*2),('d'*24,'sales',stamp//1000)]:
   db.execute('INSERT INTO industry_news VALUES(?,?,?,?)',(id,today,json.dumps(dict(id=id,published=today,title='Test '+id,category=cat,paragraphs=['Example'],sources=[],images=[])),created))
 assert c.get('/api/industry-news?category=sales',headers=reader).status_code==200
 assert report(today).json['managers']==[{'actor':'Other','articles':[],'unique':0},{'actor':'Reader','articles':[],'unique':0}]
 assert not report(before).json['available']
 assert report(today,reader).status_code==403 and report(today,other).status_code==403
 assert c.get('/api/admin/manager-desk/sales-news').status_code==401
 assert post({'id':'a'*24},warehouse).status_code==403
 assert post({'id':'a'*24},admin).status_code==403
 assert post({'id':'a'*24,'actor':'Other'}).status_code==400
 assert post({'id':'a'*24},{'Authorization':reader['Authorization']}).status_code==403
 assert post({'id':'a'*24},dict(reader,Origin='https://other.invalid')).status_code==403
 for id in ['b'*24,'c'*24,'e'*24]:assert post({'id':id}).status_code==404
 assert post({'id':'a'*24}).json=={'ok':True,'firstOpen':True}
 assert post({'id':'a'*24}).json=={'ok':True,'firstOpen':False}
 assert post({'id':'d'*24}).json['firstOpen']
 assert post({'id':'a'*24},other).json['firstOpen']
 stats=report(today).json;assert [m['unique'] for m in stats['managers']]==[1,2]
 assert set(stats['managers'][1]['articles'][0])=={'id','title','openedAt'}
 assert stats['partial']
 from openpyxl import load_workbook
 url='/api/admin/manager-desk/sales-news.xlsx?day='+today
 for auth_header in [reader,other,warehouse]:assert c.get(url,headers=auth_header).status_code==403
 response=c.get(url,headers=admin);assert response.status_code==200
 cells=list(load_workbook(io.BytesIO(response.data)).active.values)
 assert ('Reader',2,cells[-1][2],cells[-1][3])==cells[-1]
 assert 'attachment' in response.headers['Content-Disposition']
 tomorrow=(a.sales_day(stamp)+dt.timedelta(days=1)).isoformat()
 midnight=int(dt.datetime.fromisoformat(tomorrow).replace(tzinfo=a.MSK).timestamp()*1000)+1000
 with patch.object(a,'now',return_value=midnight):
  assert post({'id':'a'*24}).json['firstOpen']
  assert report(tomorrow).json['managers'][1]['unique']==1
 assert report('bad').status_code==400 and report(tomorrow).status_code==400
 with crm_store.connect() as db:
  assert db.execute('SELECT count(*) FROM sales_news_open').fetchone()[0]==4
  assert not db.execute("SELECT id FROM portal_activity WHERE details LIKE '%sales-news-open%'").fetchall()
  a.purge_sales_opens_in(db,stamp+32*86400*1000)
  assert db.execute('SELECT count(*) FROM sales_news_open').fetchone()[0]==0
 print('Sales news opens: explicit API, category, roles, CSRF, daily dedupe, timestamps, zero rows, owner report, retention PASS')
