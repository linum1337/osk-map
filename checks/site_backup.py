"""End-to-end private backup, access control and restore into a new directory."""
import os,sys,tempfile,base64,json,tarfile,io,subprocess,copy,secrets
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as tmp:
 data=Path(tmp)/'live';data.mkdir()
 password=secrets.token_urlsafe(24)
 os.environ.update(DATA_DIR=str(data),APP_USER='admin',APP_PASSWORD=password)
 import server,crm_store,auth_store,warehouse_store as stock,warehouse_prices
 from bakery import engine as bakery
 from portable_restore import verify,setup
 c=server.app.test_client();endpoint='/api/admin/backup/portable'
 passphrase=secrets.token_hex(4)
 new_password=secrets.token_urlsafe(24)
 staff_password=secrets.token_urlsafe(24)
 warehouse_password=secrets.token_urlsafe(24)
 def auth(name,pw):return {'Authorization':'Basic '+base64.b64encode((name+':'+pw).encode()).decode(),'X-Requested-With':'OSK-Map'}
 admin=auth('admin',password)
 # Include a recipe created after deployment, not just the starter files.
 from contextlib import closing
 assert c.get('/baking/api/catalog').status_code==200
 with closing(bakery.connect()) as bakery_db, bakery_db:
  bakery_db.execute('INSERT INTO items VALUES(?,?,?,?,?,?)',(
   'backup-recipe', 'recipe', json.dumps({'title':'Restored recipe fixture'}),
   'published', 1000, 1,
  ))
  bakery_db.execute('INSERT INTO items VALUES(?,?,?,?,?,?)',(
   'backup-draft', 'recipe', json.dumps({'title':'Private draft fixture'}),
   'draft', 1001, 1,
  ))
 (data/'bakery'/'session.key').write_text('omit bakery session canary')
 from bakery.editor_auth import EditorAuth
 EditorAuth(data/'bakery').provision('editor-fixture','fixture-only-password')
 assert auth_store.provision({'login':'Тест Новый','password':staff_password},'admin')[0]==201
 assert stock.provision({'login':'Тест Склад','password':warehouse_password})[0]==201
 with crm_store.connect() as db:
  db.execute('INSERT INTO records VALUES(?,?,1)',('backup-client',json.dumps({'officeId':'backup-client','name':'Fixture company','notes':'Manager note retained','status':'В работе'})))
  db.execute('INSERT INTO history(record_id,changes,actor) VALUES(?,?,?)',('backup-client',json.dumps({'notes':'Manager note retained'}),'Тест Новый'))
 row=dict(sourceRow=2,pallet='1',reel='TEST-1',length=100,construction='ОКПД-4А-(1,5)-1/4,8',marking='fixture marking',note='fixture source note',rod='1.2 ROD',location='Fixture storage')
 assert stock.import_stock(dict(format='osk-krasnodar-stock-v1',source='fixture.xlsx',sourceDigest='a'*64,items=[row]),{'login':'admin','role':'admin'})[0]==201
 item=stock.snapshot(True)['items'][0]
 assert stock.change(item['id'],dict(action='sell',version=1,requestKey='backup-sale-request-0001',orderNumber='BACKUP-ORDER-42'),{'login':'Тест Новый','role':'manager'})[0]==200
 assert warehouse_prices.import_prices(dict(format='osk-warehouse-prices-v1',source='fixture-price.xlsx',sourceDigest='b'*64,title='Fixture price',rows=[dict(sourceRow=7,construction=row['construction'],rod=row['rod'],category='Без клея',cableDiameter='4.8',weight='20',type='round',pricePerKm='10000')]),{'login':'admin','role':'admin'})[0]==201
 (data/'modules/suppliers/fixture.json').write_text('{"data":"Supplier data retained"}')
 (data/'modules/transport/terminals-data.json').write_text('[{"city":"Fixture city","name":"Terminal fixture"}]')
 (data/'tiles').mkdir(exist_ok=True);(data/'tiles/cache-canary').write_text('omit cache')
 (data/'backups').mkdir(exist_ok=True);(data/'backups/old-canary').write_text('omit old backup')
 assert c.post(endpoint,json={}).status_code==401
 for user,pw in [('Тест Новый',staff_password),('Тест Склад',warehouse_password)]:assert c.post(endpoint,headers=auth(user,pw),json={}).status_code==403
 assert c.post(endpoint,headers={'Authorization':admin['Authorization']},json={}).status_code==403
 assert c.post(endpoint,headers=admin|{'Origin':'https://other.invalid'},json={}).status_code==403
 assert c.post('/api/admin/backup',headers=admin,json={}).status_code==403
 assert c.post(endpoint,headers=admin,json={'passphrase':passphrase[:-1]}).status_code==400
 response=c.post(endpoint,headers=admin,json={'passphrase':passphrase});assert response.status_code==200
 assert response.mimetype=='application/octet-stream' and response.headers['Cache-Control']=='private, no-store'
 restore=Path(tmp)/'restore';restore.mkdir()
 keyring=Path(tmp)/'gpg';keyring.mkdir(mode=0o700)
 encrypted=Path(tmp)/'archive.gpg';encrypted.write_bytes(response.data)
 command=['gpg','--homedir',str(keyring),'--batch','--no-tty','--pinentry-mode','loopback','--no-symkey-cache','--passphrase-fd','0','--decrypt',str(encrypted)]
 assert subprocess.run(command,input=(secrets.token_urlsafe(24)+'\n').encode(),capture_output=True).returncode!=0
 plain=subprocess.run(command,input=(passphrase+'\n').encode(),capture_output=True,check=True).stdout
 with tarfile.open(fileobj=io.BytesIO(plain),mode='r:gz') as archive:
  names=archive.getnames();assert not any('editor-auth.sqlite3' in n for n in names);assert any(n.endswith('bakery/editor_auth.py') for n in names)
  names=archive.getnames();assert len(names)==len(set(names))
  assert 'osk-portal/catalogues/tsap-terminals.json' in names
  assert 'osk-portal/database_dump.py' in names
  assert 'osk-portal/bakery/gateway.py' in names
  assert 'osk-portal/bakery/public/index.html' in names
  assert 'osk-portal/data/bakery/bakery.sqlite3' in names
  assert 'osk-portal/data/bakery/session.key' not in names
  # Проверяем не только наличие, но и точное содержимое инструкций в архиве.
  source_root=Path(__file__).resolve().parents[1]
  for guide in ('ВОССТАНОВЛЕНИЕ.txt','MAINTAINING.md'):
   with archive.extractfile('osk-portal/'+guide) as included:
    assert included.read()==(source_root/guide).read_bytes()
  guide_text=(source_root/'ВОССТАНОВЛЕНИЕ.txt').read_text(encoding='utf-8')
  assert all(step in guide_text for step in ('portable_restore.py verify','portable_restore.py setup','compose.restore.yaml up -d --build'))
  assert all(n.startswith('osk-portal/') and '..' not in Path(n).parts for n in names)
  assert not any('/.git/' in n or '/data/tiles/' in n or '/data/backups/' in n for n in names)
  assert all(m.isfile() for m in archive.getmembers())
  archive.extractall(restore,filter='data')
 root=restore/'osk-portal';result=verify(root)
 assert {'ВОССТАНОВЛЕНИЕ.txt','MAINTAINING.md'}<=set(result['files'])
 assert result['databases']['data/bakery/bakery.sqlite3']['items'] >= 2
 # Older exports could be internally consistent yet omit the entire bakery package.
 manifest_path=root/'BACKUP-MANIFEST.json'
 original_manifest=manifest_path.read_bytes()
 incomplete=copy.deepcopy(result)
 for name in tuple(incomplete['files']):
  if name.startswith(('bakery/', 'data/bakery/')):
   del incomplete['files'][name]
 del incomplete['databases']['data/bakery/bakery.sqlite3']
 manifest_path.write_text(json.dumps(incomplete))
 try:verify(root)
 except ValueError as error:assert 'Муки и магии' in str(error)
 else:raise AssertionError('Backup missing required bakery package accepted')
 finally:manifest_path.write_bytes(original_manifest)
 tables=result['databases']['data/crm.sqlite3']
 assert tables['accounts']==1 and tables['warehouse_accounts']==1 and tables['warehouse_items']==1 and tables['warehouse_history']==2
 assert not (root/'data/runtime-settings.json').exists()
 assert not (root/'data/session.key').exists()
 assert not (root/'.env').exists()
 setup(root,'restore.example.net',new_password)
 settings=json.loads((root/'data/runtime-settings.json').read_text());assert settings['APP_PASSWORD']==new_password
 assert (root/'.env').read_text()=='DOMAIN=restore.example.net\n'
 assert 'data/' in (root/'.dockerignore').read_text()
 assert './data:/data' in (root/'compose.restore.yaml').read_text()
 target=root/'auth_store.py';original=target.read_bytes();target.write_bytes(original+b'\n# corruption\n')
 try:verify(root)
 except ValueError:pass
 else:raise AssertionError('Corrupted backup accepted')
 target.write_bytes(original)
 code=r'''
import os,json,base64,re
from pathlib import Path
os.environ.update(json.loads((Path(os.environ['DATA_DIR'])/'runtime-settings.json').read_text()))
import server,warehouse_store,warehouse_prices
c=server.app.test_client();base='https://restored.example'
def auth(name,pw):return {'Authorization':'Basic '+base64.b64encode((name+':'+pw).encode()).decode()}
assert c.get('/healthz',base_url=base).status_code==200
admin=auth(os.environ['APP_USER'],os.environ['APP_PASSWORD'])
assert c.get('/api/me',base_url=base,headers=admin).json['role']=='admin'
catalog=c.get('/baking/api/catalog',base_url=base).json['items']
assert any(item.get('id')=='backup-recipe' and item.get('title')=='Restored recipe fixture' for item in catalog)
assert all(item.get('id')!='backup-draft' for item in catalog)
from contextlib import closing
from bakery import engine as bakery
with closing(bakery.connect()) as bakery_db:
 assert bakery_db.execute("SELECT status FROM items WHERE id='backup-draft'").fetchone()[0]=='draft'
def logged_in_client(name, password):
 client=server.app.test_client()
 login_html=client.get('/login',base_url=base).get_data(as_text=True)
 csrf=re.search('name="csrf" value="([^"]+)"',login_html)[1]
 reply=client.post('/login',base_url=base,data={'login':name,'password':password,'csrf':csrf})
 assert reply.status_code==303
 return client
owner=logged_in_client(os.environ['APP_USER'],os.environ['APP_PASSWORD'])
assert owner.get('/baking/admin/backup.sqlite3',base_url=base).status_code==200
user=auth('Тест Новый',os.environ['TEST_STAFF_PASSWORD']);warehouse=auth('Тест Склад',os.environ['TEST_WAREHOUSE_PASSWORD'])
for path in ['/','/transport/','/suppliers/','/companies/','/requests/','/warehouse/']:assert c.get(path,base_url=base,headers=user).status_code==200,path
assert c.get('/api/records',base_url=base,headers=user).json[0]['notes']=='Manager note retained'
assert c.get('/api/records',base_url=base,headers=warehouse).status_code==403
staff=logged_in_client('Тест Новый',os.environ['TEST_STAFF_PASSWORD'])
assert staff.get('/baking/admin/backup.sqlite3',base_url=base).status_code==403
snap=warehouse_store.snapshot(True);assert snap['items'][0]['status']=='sold' and snap['items'][0]['orderNumber']=='BACKUP-ORDER-42'
assert len(warehouse_store.history())==2
assert warehouse_prices.catalogue()['rows'][0]['prices']['base']=='10.00'
text=c.get('/login',base_url=base).get_data(as_text=True);token=re.search('name="csrf" value="([^"]+)"',text)[1]
response=c.post('/login',base_url=base,data={'login':'Тест Новый','password':os.environ['TEST_STAFF_PASSWORD'],'csrf':token})
assert response.status_code==303 and c.get('/api/me',base_url=base).json['role']=='manager'
assert Path(os.environ['DATA_DIR'],'modules/suppliers/fixture.json').read_text()=='{"data":"Supplier data retained"}'
print('Restored app verified')
'''
 env=dict(os.environ,DATA_DIR=str(root/'data'),TEST_STAFF_PASSWORD=staff_password,TEST_WAREHOUSE_PASSWORD=warehouse_password);check=subprocess.run([sys.executable,'-c',code],cwd=root,env=env,capture_output=True,text=True)
 assert check.returncode==0,check.stderr
 assert check.stdout.strip()=='Restored app verified'
 assert (root/'data/session.key').read_bytes()!=(data/'session.key').read_bytes()
 print('PASS site backup: consistent full DB, code/assets/module data, new admin password and session key, hashes and counts, no caches/secrets in image, admin-only and CSRF; extracted app starts on new domain with all users, notes, warehouse orders/history and prices preserved')
