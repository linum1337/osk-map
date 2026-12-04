"""Closed sections stay hidden in server HTML, late-created UI and direct access."""
import base64,json,os,subprocess,sys,tempfile
from pathlib import Path
from bs4 import BeautifulSoup
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root))
with tempfile.TemporaryDirectory() as tmp:
 os.environ.update(DATA_DIR=tmp,APP_USER='admin',APP_PASSWORD='visibility-fixture-password')
 import server,section_access,portal_visibility
 c=server.app.test_client();auth=lambda login:{'Authorization':'Basic '+base64.b64encode((login+':visibility-fixture-password').encode()).decode(),'X-Requested-With':'OSK-Map'}
 assert c.post('/api/admin/accounts',headers=auth('admin'),json={'login':'Limited User','role':'manager','password':'visibility-fixture-password'}).status_code==201
 user=next(x for x in c.get('/api/admin/accounts',headers=auth('admin')).json if x['login']=='Limited User');permissions={k:k in {'transport','suppliers','references','referenceCable','referenceClosures'} for k in section_access.KEYS}
 assert c.post('/api/admin/accounts/change',headers=auth('admin'),json={'login':user['login'],'version':user['version'],'action':'permissions','permissions':permissions}).status_code==200
 home=BeautifulSoup(c.get('/',headers=auth('Limited User')).data,'html.parser')
 for path in ['/companies/','/warehouse/','/requests/']:
  a=home.find('a',href=path);assert a.has_attr('hidden') and a.has_attr('data-access-denied'),path
 for path in ['/transport/','/suppliers/']:assert not home.find('a',href=path).has_attr('data-access-denied')
 assert 'display:none!important' in home.find('style',id='section-visibility-style').get_text()
 assert home.head.find('script',src='/access.js') and home.head.find('script',src='/section-visibility.js')
 assert home.find(id='portal-rights').has_attr('data-access-denied')
 for path in ['/companies/','/warehouse/','/competitors/','/admin/','/training/']:assert c.get(path,headers=auth('Limited User')).status_code==403,path
 admin=BeautifulSoup(c.get('/',headers=auth('admin')).data,'html.parser');assert not admin.select('[data-access-denied]')
 fixture='<!doctype html><html><button data-hq="office-1">HQ</button><a href="/companies/references/closures/closures.json">Муфты</a><a href="https://factory.example/companies/">Завод</a><script>const text="<a href=\'/companies/\'>";</script></html>'
 out=portal_visibility.render(fixture,{'permissions':permissions},'/suppliers/','portal.test');s=BeautifulSoup(out,'html.parser');assert s.find('button').has_attr('data-access-denied');assert not s.find('a',string='Муфты').has_attr('data-access-denied');assert not s.find('a',string='Завод').has_attr('data-access-denied');assert s.head.find(id='section-visibility-style');assert 'const text="<a href=\'/companies/\'>";' in out
 # Browser path policy must mirror the server, including aliases and price-download exception.
 paths=['/','/companies/','/api/records','/api/export/requests/xlsx','/api/contacts/preview','/suppliers/suppliers.csv','/warehouse/api/prices.xlsx','/warehouse/api/admin/stock.xlsx','/references/cables.json','/references/closures/closures.json','/companies/references/closures/closures.json','/training/optical-cable/','/admin/','/competitors/']
 js="const v=require('./app/section-visibility.js').PortalVisibility;const p=JSON.parse(process.argv[1]);console.log(JSON.stringify(p.map(path=>v.required(path))));"
 results=json.loads(subprocess.check_output(['node','-e',js,json.dumps(paths)],cwd=root,text=True));assert results==[section_access.required(p) for p in paths]
 print('PASS visibility: closed cards hidden before first paint despite flex CSS, preserved allowed links, admin visibility, direct denials, runtime helper, external/script content preserved and browser/server path policy parity')
