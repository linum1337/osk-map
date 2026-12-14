"""Training access regression test. Uses only synthetic accounts and a temporary DB."""
import base64, json, os, sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

def basic(login,password):
    encoded=base64.b64encode(f'{login}:{password}'.encode()).decode()
    return {'Authorization':'Basic '+encoded,'X-Requested-With':'OSK-Map'}

with TemporaryDirectory() as tmp:
    os.environ.update(DATA_DIR=tmp,APP_USER='admin',APP_PASSWORD='training-admin-fixture-pw')
    import server,crm_store,section_access,training_access
    c=server.app.test_client()
    admin=basic('admin',os.environ['APP_PASSWORD'])
    password='sample-manager-pass'
    def create(login):
        r=c.post('/api/admin/accounts',headers=admin,json={'login':login,'role':'manager','password':password})
        assert r.status_code==201,(r.status_code,r.json)
        return basic(login,password)
    def profile(login):
        return next(x for x in c.get('/api/admin/accounts',headers=admin).json if x['login']==login)
    def save(login,**changes):
        p=profile(login)
        r=c.post('/api/admin/accounts/change',headers=admin,json=dict(login=login,action='permissions',
            version=p['version'],permissions={**p['permissions'],**changes}))
        assert r.status_code==200,(r.status_code,r.json)
    first,second,legacy='Test One','Test Two','Test Legacy'
    a,b,l=create(first),create(second),create(legacy)
    sections={x['id'] for x in c.get('/api/admin/sections',headers=admin).json}
    assert set(training_access.MATERIALS)<=sections
    assert c.get('/api/admin/accounts',headers=a).status_code==403
    assert c.get('/training/',headers=a).status_code==403
    assert c.get('/training/',headers=admin).status_code==200
    assert c.get('/training/network-builder.html',headers=admin).status_code==200
    closure='/training/optical-closures/'
    optical='/training/optical-cable/'
    closure_key='training:optical-closures'
    optical_key='training:optical-cable'
    save(first,**{closure_key:True})
    save(second,**{optical_key:True})
    for path in (closure,closure+'course.json','/companies'+closure+'course.json'):
        assert c.get(path,headers=a).status_code==200,path
        assert c.get(path,headers=b).status_code==403,path
        assert c.head(path,headers=b).status_code==403,path
    assert c.get(optical,headers=a).status_code==403
    assert c.get(optical+'course.json',headers=b).status_code==200
    assert c.get('/training/courses.json',headers=a).json[0]['slug']=='optical-closures'
    assert len(c.get('/companies/training/courses.json',headers=a).json)==1
    assert list(c.get('/training/beginner.json',headers=a).json)==['optical-closures']
    assert list(c.get('/companies/training/beginner.json',headers=b).json)==['optical-cable']
    home=c.get('/training/',headers=a)
    assert 'Оптические муфты' in home.text and 'Оптический кабель' not in home.text and 'net-data' not in home.text
    for private in ('/training/index.html','/companies/training/index.html','/training/network-builder.html'):
        assert c.get(private,headers=a).status_code==403,private
    assert c.get(closure+'course.json',headers=a).headers['Cache-Control']=='private, no-store'
    for key,identity in ((closure_key,a),(optical_key,b)):
        paths=[url for url,owners in training_access.asset_owners().items() if key in owners]
        assert paths
        for url in paths:
            assert c.get(url,headers=identity).status_code==200,url
    only_closure=next(url for url,owners in training_access.asset_owners().items() if closure_key in owners and optical_key not in owners)
    assert c.get(only_closure,headers=b).status_code==403
    assert c.get('/companies'+only_closure,headers=b).status_code==403
    save(first,**{closure_key:False,training_access.SIMULATOR:True})
    assert c.get(closure,headers=a).status_code==403
    assert c.get('/training/network-builder.html',headers=a).status_code==200
    assert c.get('/training/network-builder.html',headers=b).status_code==403
    save(first,training=True)
    assert c.get('/training/index.html',headers=a).status_code==200
    assert c.get('/training/beginner.json',headers=a).status_code==200
    assert c.get(closure,headers=a).status_code==403
    with crm_store.connect() as conn:
        conn.execute('INSERT INTO user_section_access VALUES (?,?)',('test legacy',json.dumps({'training':True})))
    assert c.get(closure,headers=l).status_code==200
    assert c.get('/training/network-builder.html',headers=l).status_code==403
    save(legacy,**{closure_key:False})
    assert c.get(closure,headers=l).status_code==403
    assert c.get(optical,headers=l).status_code==200
print('PASS: independent training grants, filtered catalog, course assets and aliases, intro, simulator, revocation and legacy grants')
