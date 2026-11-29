"""Complete result sets, page size boundaries, broad-word search and maker aliases."""
import os,sys,tempfile,base64
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as tmp:
 os.environ.update(DATA_DIR=tmp,APP_USER='admin',APP_PASSWORD='pagination-fixture')
 import server,competitor_catalog as c
 client=server.app.test_client();headers={'Authorization':'Basic '+base64.b64encode(b'admin:pagination-fixture').decode()}
 records=[]
 for i in range(235):
  src=c.BY_SOURCE['nk' if i%2 else 'component'];p=c.make(src,src['url']+'pagination-'+str(i),'PageFixture Муфта МВОТ-3520-41-84-1К12/3Т '+str(i).zfill(3));records.append(p)
 c.save_many(records)
 def get(**args):
  response=client.get('/competitors/api/products',query_string=args,headers=headers);assert response.status_code==200,response.data;return response.json
 expected={p['id'] for p in records}
 for size in [20,50,100,200]:
  seen=[];page=1
  while True:
   data=get(q='PageFixture',perPage=size,page=page);seen.extend(p['id'] for p in data['products'])
   assert data['perPage']==size and data['total']==235 and data['supplierCount']==2
   assert len(data['products'])<=size
   if not data['hasNext']:break
   page+=1
  assert len(seen)==235 and set(seen)==expected,(size,len(seen))
 assert get(q='PageFixture',perPage=200,page=999)['page']==2
 assert get(q='PageFixture',provider='nk',perPage=200)['total']==117
 assert not get(q='PageFixture отсутствующее')['products']
 assert get(q='PageFixture отсутствующее',match='any')['total']==235
 assert get(q='Волсип PageFixture',perPage=200)['total']==235
 assert get(q='Volsip PageFixture',perPage=200)['total']==235
 empty=get(q='НетТакогоАртикула',page=999);assert empty['total']==0 and empty['page']==1 and not empty['hasNext']
 for arg in [{'perPage':0},{'perPage':201},{'perPage':'bad'},{'match':'invalid'}]:assert client.get('/competitors/api/products',query_string=arg,headers=headers).status_code==400
 print('PASS complete pagination at 20/50/100/200, no duplicate/lost results, counts, supplier scope, broad any-word mode, manufacturer aliases, empty/clamped pages and bounded inputs')
