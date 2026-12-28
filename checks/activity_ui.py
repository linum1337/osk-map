"""Optional Playwright smoke check: launch local portal with a synthetic database.
Install Playwright/Chromium separately or set PLAYWRIGHT_CHROMIUM_EXECUTABLE.
"""
import os,sys,tempfile,threading,base64,json,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright
with tempfile.TemporaryDirectory() as tmp:
 os.environ.update(DATA_DIR=tmp,APP_USER='qa-admin',APP_PASSWORD='qa-activity-fixture-not-production')
 import server,crm_store,activity_store
 server.app.config['SESSION_COOKIE_SECURE']=False
 c=server.app.test_client(); auth={'Authorization':'Basic '+base64.b64encode(b'qa-admin:qa-activity-fixture-not-production').decode(),'X-Requested-With':'OSK-Map'}
 assert c.post('/api/admin/accounts',json={'login':'QA Manager','password':'qa-fixture-manager-password','role':'manager'},headers=auth).status_code==201
 with crm_store.connect() as db:
  db.execute('UPDATE workspace_settings SET value=? WHERE key=?',('null','visibleIds'))
  row=dict(officeId='office-qa-view',name='Тест Альфа',city='Ставрополь',region='Ставропольский край',district='СКФО',group='Местные',services=['Интернет'],address='Тестовая улица',addressStatus='Тест',lat=45.04,lon=41.97,manager='Логинов Андрей',status='В работе',version=1,bitrixLastComment='Секретный тестовый комментарий',bitrixData={'Имя':'Тест'})
  db.execute('INSERT INTO records VALUES (?,?,?)',(row['officeId'],json.dumps(row,ensure_ascii=False),1))
 srv=make_server('127.0.0.1',0,server.app,threaded=True);threading.Thread(target=srv.serve_forever,daemon=True).start();base=f'http://127.0.0.1:{srv.server_port}'
 def events():return activity_store.report({'user':'QA Manager','kind':'view','section':'companies'},'qa-admin')['events']
 def wait_for(expected):
  for _ in range(50):
   if any(e['details'].get('label')==expected for e in events()):return
   time.sleep(.1)
  raise AssertionError((expected,events()))
 with sync_playwright() as pw:
  browser=pw.chromium.launch(executable_path=os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE'),headless=True,args=['--disable-background-networking','--disable-sync','--no-default-browser-check'])
  ctx=browser.new_context(viewport={'width':1440,'height':1000},http_credentials={'username':'QA Manager','password':'qa-fixture-manager-password'})
  ctx.route('**/*',lambda route:route.abort() if not route.request.url.startswith(base) or '/tiles/' in route.request.url else route.continue_())
  page=ctx.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.goto(base+'/companies/',wait_until='domcontentloaded');page.locator('#login').select_option('QA Manager');page.locator('#password').fill('qa-fixture-manager-password');page.locator('button[type=submit]').click();page.locator('article.card').filter(has_text='Тест Альфа').first.wait_for(timeout=15000)
  page.locator('article.card').filter(has_text='Тест Альфа').first.click();wait_for('company');page.locator('#crm-open').click();wait_for('company-table')
  page.locator('[data-bitrix-detail="office-qa-view"]').click();wait_for('bitrix-details');page.locator('dialog[open] button').click()
  page.locator('[data-company-view="bitrix-comment"] summary').click();page.wait_for_timeout(250);assert page.locator('[data-company-view="bitrix-comment"]').evaluate('(el)=>el.open');wait_for('bitrix-comment')
  page.locator('[data-edit="office-qa-view"]').click();wait_for('company-edit');page.locator('#crm-cancel').click()
  # Poll /api/records from browser and verify no company view is emitted by the refresh.
  before=len(events());page.evaluate("fetch('/api/records').then(r=>r.json())");page.wait_for_timeout(500);assert len(events())==before
  # Simulate the documented visibility lifecycle with a controlled clock, no 30-second test delay.
  page.evaluate("""()=>{let tm=Date.now();const real=Date.now;Date.now=()=>tm;let hidden=false;Object.defineProperty(document,'hidden',{configurable:true,get:()=>hidden});hidden=true;document.dispatchEvent(new Event('visibilitychange'));tm+=31000;hidden=false;document.dispatchEvent(new Event('visibilitychange'));Date.now=real;delete document.hidden;}""");page.wait_for_timeout(500)
  for i in range(30):
   if any(e['description'].startswith('Возврат в раздел:') for e in activity_store.report({'user':'QA Manager','kind':'visit'},'qa-admin')['events']):break
   time.sleep(.1)
  else:raise AssertionError(('No return visit',activity_store.report({'user':'QA Manager','kind':'visit'},'qa-admin')['events'],activity_store.report({'user':'QA Manager'},'qa-admin')['events']))
  assert all('Секретный тестовый комментарий' not in repr(x) for x in events())
  page.set_viewport_size({'width':393,'height':852});page.reload(wait_until='domcontentloaded');page.locator('#crm-open').click();assert page.locator('.crm-panel').is_visible();assert not errors,errors
  owner=browser.new_context(viewport={'width':1440,'height':1000});owner.route('**/*',lambda route:route.abort() if not route.request.url.startswith(base) else route.continue_());admin=owner.new_page();admin.goto(base+'/admin/#activity',wait_until='domcontentloaded');admin.locator('#login').select_option('qa-admin');admin.locator('#password').fill('qa-activity-fixture-not-production');admin.locator('button[type=submit]').click();admin.goto(base+'/admin/#activity');admin.locator('#activity-summary tr').filter(has_text='QA Manager').first.wait_for(timeout=15000);assert admin.locator('th').filter(has_text='Просмотров').first.is_visible();assert 'Подробные просмотры компаний' in admin.locator('#activity-start').inner_text();print('PASS browser: list card, table, Bitrix details, comment, edit, return after hidden, no poll events, desktop/mobile UI, admin summary')
  browser.close()
 srv.shutdown()
