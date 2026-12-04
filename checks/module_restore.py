"""Private map recovery must not replace persisted catalogues or expose file writes."""
import base64,json,os,sys,tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root))
with tempfile.TemporaryDirectory() as tmp:
 os.environ.update(DATA_DIR=tmp,APP_USER='admin',APP_PASSWORD='module-restore-fixture-password')
 import server,module_restore
 c=server.app.test_client();auth=lambda login:{'Authorization':'Basic '+base64.b64encode((login+':module-restore-fixture-password').encode()).decode(),'X-Requested-With':'OSK-Map'}
 endpoint='/api/admin/modules/restore';payload={'modules':{'transport':{'terminals-data.json':[{'carrier':'fixture','city':'Город','address':'Адрес','lat':55,'lon':37}]},'suppliers':{'suppliers.json':[{'address':'Адрес','company_key':'fixture'}],'networks.json':{'fixture':{'name':'Fixture'}}}}}
 assert c.post(endpoint,json=payload).status_code==401
 assert c.post('/api/admin/accounts',headers=auth('admin'),json={'login':'Fixture Manager','role':'manager','password':'module-restore-fixture-password'}).status_code==201
 assert c.post(endpoint,headers=auth('Fixture Manager'),json=payload).status_code==403
 no_csrf={'Authorization':auth('admin')['Authorization']};assert c.post(endpoint,headers=no_csrf,json=payload).status_code==403
 result=c.post(endpoint,headers=auth('admin'),json=payload);assert result.status_code==200,result.data;assert len(result.json['imported'])==3
 target=Path(tmp)/'modules/transport/terminals-data.json';original=target.read_bytes()
 changed=json.loads(json.dumps(payload));changed['modules']['transport']['terminals-data.json'][0]['address']='Не заменять'
 result=c.post(endpoint,headers=auth('admin'),json=changed);assert result.status_code==200 and len(result.json['skipped'])==3;assert target.read_bytes()==original
 for invalid in [None,{'modules':{'../outside':{'terminals-data.json':[]}}},{'modules':{'transport':{'../../session.key':[]}}},{'modules':{'transport':{'terminals-data.json':[]}}},{'modules':{'transport':{'gazetteer-data.json':[['Город',55,37]],'offline-map.json':{'type':'bad','features':[]}}}}]:
  assert c.post(endpoint,headers=auth('admin'),json=invalid).status_code==400
 assert not (Path(tmp)/'modules/transport/gazetteer-data.json').exists(),'invalid batch must not partially restore files'
 link=Path(tmp)/'modules/transport/offline-towns.json';link.symlink_to(target)
 assert c.post(endpoint,headers=auth('admin'),json={'modules':{'transport':{'offline-towns.json':[['Город',55,37]]}}}).status_code==400
 with tempfile.TemporaryDirectory() as other:
  folder=Path(other)/'modules/suppliers';folder.mkdir(parents=True);(folder/'data.js').write_text('const SUPPLIERS=[];')
  result=module_restore.restore(other,{'modules':{'suppliers':payload['modules']['suppliers']}});assert 'suppliers/suppliers.json' in result['skipped'];assert not (folder/'suppliers.json').exists()
 print('PASS map restoration: owner-only, CSRF, whitelisted JSON, no replacement of persisted snapshots/JS fallback, idempotence, prevalidation and symlink protection')
