"""SQL backup restores all tables, sees committed WAL data, and stays admin-only."""
import os,sys,tempfile,sqlite3,gzip,base64,json
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as folder:
 os.environ.update(DATA_DIR=folder,APP_USER='admin',APP_PASSWORD='database-dump-fixture-password')
 import server,crm_store,database_dump,auth_store
 client=server.app.test_client();endpoint='/api/admin/backup/database'
 def auth(login,password):return {'Authorization':'Basic '+base64.b64encode((login+':'+password).encode()).decode(),'X-Requested-With':'OSK-Map'}
 admin=auth('admin',os.environ['APP_PASSWORD'])
 assert client.post(endpoint,json={}).status_code==401
 assert auth_store.provision({'login':'Dump Manager','password':'fixturepw01'},'admin')[0]==201
 assert client.post(endpoint,headers=auth('Dump Manager','fixturepw01'),json={}).status_code==403
 assert client.post(endpoint,headers={'Authorization':admin['Authorization']},json={}).status_code==403
 assert client.post(endpoint,headers=admin|{'Origin':'https://other.invalid'},json={}).status_code==403
 with crm_store.connect() as writer:
  writer.execute('CREATE TABLE dump_fixture(id INTEGER PRIMARY KEY, text TEXT, bytes BLOB)')
  writer.execute('INSERT INTO dump_fixture VALUES(1,?,?)',('Заметка менеджера: резерв; продажа',b'\x00\xff\x01'));writer.commit()
  tables={r[0] for r in writer.execute("SELECT name FROM sqlite_master WHERE type='table'")}
  response=client.post(endpoint,headers=admin,json={});assert response.status_code==200
  assert response.mimetype=='application/gzip' and response.headers['Cache-Control']=='private, no-store'
  assert '.sql.gz' in response.headers['Content-Disposition']
  sql=gzip.decompress(response.data).decode('utf-8');response.close()
 with sqlite3.connect(':memory:') as restored:
  restored.executescript(sql)
  assert restored.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
  assert restored.execute('SELECT text,bytes FROM dump_fixture').fetchone()==('Заметка менеджера: резерв; продажа',b'\x00\xff\x01')
  assert {r[0] for r in restored.execute("SELECT name FROM sqlite_master WHERE type='table'")}==tables
  assert restored.execute('SELECT count(*) FROM accounts').fetchone()[0]==1
 with patch.object(database_dump,'build_dump',side_effect=database_dump.BackupSpaceError('fixture')):
  r=client.post(endpoint,headers=admin,json={});assert r.status_code==507 and 'места' in r.json['error']
 with crm_store.connect() as db:assert db.execute("SELECT count(*) FROM admin_history WHERE target='База данных' AND action='backup'").fetchone()[0]==1
 assert 'backup-database' in client.get('/admin/',headers=admin).get_data(as_text=True)
 print('PASS SQL dump: committed WAL data, all tables/users, Unicode/BLOB, restore integrity, gzip download, admin and CSRF guards, low-disk refusal, audit')
