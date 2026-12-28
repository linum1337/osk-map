"""Activity attribution, safe fields, history migration, permissions, filtering and pagination."""
import os,sys,tempfile,base64,json,re,datetime as dt
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as tmp:
 os.environ.update(DATA_DIR=tmp,APP_USER='admin',APP_PASSWORD='activity-admin-fixture-password')
 import server,activity_store as a,crm_store,admin_store
 server.app.config['SESSION_COOKIE_SECURE']=False
 client=server.app.test_client()
 def auth(name,password):return {'Authorization':'Basic '+base64.b64encode((name+':'+password).encode()).decode(),'X-Requested-With':'OSK-Map'}
 admin=auth('admin',os.environ['APP_PASSWORD'])
 def post(path,body,headers=admin):return client.post(path,json=body,headers=headers)
 for name,role in [('Тест Менеджер','manager'),('Тест Склад','warehouse')]:assert post('/api/admin/accounts',dict(login=name,role=role,password='fixture-password')).status_code==201
 manager=auth('Тест Менеджер','fixture-password');warehouse=auth('Тест Склад','fixture-password')
 # Simulate an existing old history, migrate exactly once (including on subsequent boots).
 with crm_store.connect() as c:
  c.execute("DELETE FROM portal_activity_meta WHERE key='started'")
  c.execute("INSERT INTO admin_history(created_at,actor,action,target,description,details) VALUES(?,?,?,?,?,?)",(1700000000000,'Тест Менеджер','user_password','Test','Смена пароля',json.dumps({'password':'NEVER_COPY_THIS'})))
 a.init()
 with crm_store.connect() as c:count=c.execute("SELECT count(*) FROM portal_activity WHERE source='history'").fetchone()[0]
 a.init()
 with crm_store.connect() as c:assert c.execute("SELECT count(*) FROM portal_activity WHERE source='history'").fetchone()[0]==count
 assert client.get('/api/admin/activity').status_code==401
 for headers in [manager,warehouse]:assert client.get('/api/admin/activity',headers=headers).status_code==403
 # A delegated administration grant still must not expose statistics to a manager.
 u=next(x for x in admin_store.users('admin') if x['login']=='Тест Менеджер')
 assert post('/api/admin/accounts/change',dict(login=u['login'],version=u['version'],action='permissions',permissions={**u['permissions'],'administration':True,'competitors':True})).status_code==200
 assert client.get('/api/admin/activity',headers=manager).status_code==403
 page=client.get('/companies/',headers=manager);assert page.status_code==200 and b'/activity.js' in page.data
 assert client.get('/activity.js',headers=manager).status_code==200
 assert post('/api/activity',dict(kind='search',path='/companies/',label='Поиск',value='Муфта 3223'),manager).status_code==200
 assert post('/api/activity',dict(kind='search',path='/companies/',label='Поиск',value='Муфта 3223',actor='admin'),manager).status_code==400
 assert post('/api/activity',dict(kind='search',path='/companies/',label='Пароль',value='hidden'),manager).status_code==400
 assert post('/api/activity',dict(kind='search',path='/competitors/',label='Поиск',value='3223'),warehouse).status_code==403
 assert post('/api/activity',dict(kind='search',path='/companies/?password=secret',value='hidden'),manager).status_code==400
 assert client.get('/competitors/api/products?q=муфта+3223&match=exact',headers=manager).status_code==200
 # Search request repetition and static/poll requests do not create spurious events.
 client.get('/competitors/api/products?q=муфта+3223&match=exact',headers=manager)
 with crm_store.connect() as c:assert c.execute("SELECT count(*) FROM portal_activity WHERE actor=? AND kind='search' AND section='competitors'",('Тест Менеджер',)).fetchone()[0]==1
 before=client.get('/api/admin/activity',headers=admin).json['total']
 for path in ['/api/me','/api/records','/access.js','/admin/admin.js','/warehouse/api/items']:client.get(path,headers=manager)
 assert client.get('/api/admin/activity',headers=admin).json['total']==before
 # Log verified session identity for login/logout; never login form/password contents.
 session=server.app.test_client();html=session.get('/login').text;csrf=re.search('name="csrf" value="([^"]+)"',html)[1]
 assert session.post('/login',data=dict(login='Тест Менеджер',password='fixture-password',csrf=csrf)).status_code==303
 assert session.post('/logout',headers={'X-Requested-With':'OSK-Map'}).status_code==200
 # Real edit: only changed field names, not passwords, note contents or tokens.
 with crm_store.connect() as c:c.execute('INSERT INTO records VALUES(?,?,?)',('office-99999999',json.dumps({'officeId':'office-99999999','name':'Test'}),1))
 assert client.patch('/api/records/office-99999999',json={'version':1,'changes':{'notes':'PRIVATE-NOTE-NOT-IN-TELEMETRY'}},headers=manager).status_code==200
 report=client.get('/api/admin/activity?user='+__import__('urllib.parse',fromlist=['quote']).quote('Тест Менеджер'),headers=admin).json
 assert {e['kind'] for e in report['events']} >= {'visit','search','action','login','logout'}
 assert all(e['actor']=='Тест Менеджер' for e in report['events'])
 raw=json.dumps(report,ensure_ascii=False);assert not any(secret in raw for secret in ['fixture-password','NEVER_COPY_THIS','PRIVATE-NOTE-NOT-IN-TELEMETRY',csrf,'password_hash'])
 assert any(e['details'].get('fields')==['Заметки'] for e in report['events'])
 # Explicit company views, permission, safe identity, dedupe and deployment marker.
 view=dict(kind='view',path='/companies/',label='company',recordId='office-99999999')
 assert post('/api/activity',view,manager).status_code==200
 assert post('/api/activity',view,manager).status_code==200
 assert post('/api/activity',dict(view,recordId='not-in-db'),manager).status_code==404
 assert post('/api/activity',dict(view,value='PRIVATE-VIEW-TEXT'),manager).status_code==400
 assert post('/api/activity',dict(view,label='arbitrary-label'),manager).status_code==400
 assert post('/api/activity',dict(view,path='/warehouse/'),manager).status_code==400
 assert post('/api/activity',view,warehouse).status_code==403
 assert post('/api/activity',dict(view,actor='admin'),manager).status_code==400
 with crm_store.connect() as c:c.execute('INSERT INTO records VALUES(?,?,?)',('office-hidden-test',json.dumps({'officeId':'office-hidden-test','name':'Hidden','hiddenReason':'test'}),1))
 assert post('/api/activity',dict(view,recordId='office-hidden-test'),manager).status_code==404
 with crm_store.connect() as c:
  previous=c.execute("SELECT value FROM workspace_settings WHERE key='visibleIds'").fetchone()[0]
  c.execute("UPDATE workspace_settings SET value='[]' WHERE key='visibleIds'")
 assert post('/api/activity',view,manager).status_code==404
 with crm_store.connect() as c:c.execute("UPDATE workspace_settings SET value=? WHERE key='visibleIds'",(previous,))
 for label in ('company-edit','bitrix-details','bitrix-comment','related-contacts'):
  assert post('/api/activity',dict(view,label=label),manager).status_code==200
 table=dict(kind='view',path='/companies/',label='company-table')
 assert post('/api/activity',table,manager).status_code==200
 assert post('/api/activity',dict(table,recordId='office-99999999'),manager).status_code==400
 views=a.report({'user':'Тест Менеджер','kind':'view','section':'companies'},'admin')
 assert views['total']==6 and views['summary'][0]['views']==6
 assert views['companyViewsStartedAt']>0
 assert sum(e['details'].get('objectLabel')=='Test' for e in views['events'])==5
 assert all(e['actor']=='Тест Менеджер' for e in views['events'])
 assert not any('PRIVATE-' in json.dumps(e) for e in views['events'])
 # Date boundaries use Moscow calendar dates, not the host timezone.
 for hour in [20,21]:
  with crm_store.connect() as c:a.insert(c,'Граница','search','companies','Граница',created=int(dt.datetime(2026,11,29,hour,59,tzinfo=dt.timezone.utc).timestamp()*1000))
 result=a.report({'user':'Граница','from':'2026-11-30','to':'2026-11-30'},'admin');assert result['total']==1
 for i in range(57):
  with crm_store.connect() as c:a.insert(c,'Пагинация','search','companies','test '+str(i))
 ids=[]
 for page in range(1,4):
  result=a.report({'user':'Пагинация','page':str(page),'perPage':'25'},'admin');assert result['total']==57;ids.extend(e['id'] for e in result['events'])
 assert len(ids)==len(set(ids))==57
 for query in ['from=bad','from=2026-11-30&to=2026-11-29','kind=invalid','page=-1','perPage=999']:
  assert client.get('/api/admin/activity?'+query,headers=admin).status_code==400
 # A single search intent spans pagination, retries and page-size changes.
 def search_count():
  with crm_store.connect() as db:return db.execute("SELECT count(*) FROM portal_activity WHERE actor=? AND kind='search' AND section='competitors'",('Тест Менеджер',)).fetchone()[0]
 before=search_count();intent={**manager,'X-OSK-Search-Id':'fixture-search-intent-0001'}
 for suffix in ['page=1&perPage=20','page=2&perPage=20','page=1&perPage=100','page=1&perPage=20']:
  assert client.get('/competitors/api/products?q=муфта&'+suffix,headers=intent).status_code==200
 assert search_count()==before+1
 # A genuine repeated search with a fresh intent is counted even inside 15 seconds.
 assert client.get('/competitors/api/products?q=муфта&page=1',headers={**manager,'X-OSK-Search-Id':'fixture-search-intent-0002'}).status_code==200
 assert search_count()==before+2
 # Cached conditional requests must still serve instrumented documents and count each visit.
 with crm_store.connect() as db:before=db.execute("SELECT count(*) FROM portal_activity WHERE actor=? AND kind='visit'",('Тест Менеджер',)).fetchone()[0]
 for i in range(2):
  response=client.get('/companies/',headers={**manager,'If-Modified-Since':'Tue, 01 Jan 2030 00:00:00 GMT'})
  assert response.status_code==200 and b'/activity.js' in response.data
  assert 'no-store' in response.headers['Cache-Control'] and 'Last-Modified' not in response.headers
 with crm_store.connect() as db:assert db.execute("SELECT count(*) FROM portal_activity WHERE actor=? AND kind='visit'",('Тест Менеджер',)).fetchone()[0]==before+2
 assert post('/api/activity',dict(kind='visit',path='/companies/',label='Возврат в раздел'),manager).status_code==200
 assert post('/api/activity',dict(kind='visit',path='/companies/',label='Возврат в раздел'),manager).status_code==200
 with crm_store.connect() as db:assert db.execute("SELECT count(*) FROM portal_activity WHERE actor=? AND kind='visit'",('Тест Менеджер',)).fetchone()[0]==before+3
 print('PASS user activity: verified identity, admin-only API, safe payloads, old history once, login/logout/edit/search, dedupe, no polling noise, MSK filters and complete pagination')
