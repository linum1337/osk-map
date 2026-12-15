"""Training is owner-only, including raw assets and company aliases."""
import os,sys,tempfile,base64,json,re
from urllib.parse import urlsplit
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as tmp:
 os.environ.update(DATA_DIR=tmp,APP_USER='admin',APP_PASSWORD='training-fixture-password')
 import server,admin_store
 client=server.app.test_client();server.app.config['SESSION_COOKIE_SECURE']=False
 def basic(name,password):return {'Authorization':'Basic '+base64.b64encode((name+':'+password).encode()).decode(),'X-Requested-With':'OSK-Map'}
 admin=basic('admin',os.environ['APP_PASSWORD'])
 for role in ('manager','warehouse'):
  response=client.post('/api/admin/accounts',headers=admin,json={'login':'Training '+role,'password':'training-fixture-pw','role':role});assert response.status_code==201,response.json
 paths=['/training/courses.json','/training/assets/signal-path.svg','/training/assets/cable-and-fibres.svg','/companies/training/assets/signal-path.svg','/training','/training/','/training/index.html','/training/optical-cable/','/training/optical-cable/index.html','/training/optical-cable/course.json','/training/training.js','/training/training.css','/companies/training/index.html','/companies/training/optical-cable/course.json','/companies/training/training.js','/companies/training/training.css']
 for path in paths:
  assert client.get(path).status_code==(302 if path in server.PORTAL_PAGES else 401),path
  for role in ('manager','warehouse'):
   auth=basic('Training '+role,'training-fixture-pw')
   for method in ('get','head'):
    assert getattr(client,method)(path,headers=auth).status_code==403,(role,path,method)
  response=client.get(path,headers=admin);assert response.status_code==(302 if path=='/training' else 200),(path,response.status_code)
  assert 'no-store' in response.headers['Cache-Control'],path
 assert client.get('/training/',headers={'Accept':'text/html'}).status_code==302
 data=client.get('/training/optical-cable/course.json',headers=admin).json
 assert len(data['lessons'])==18 and len(data['quiz'])==24
 assert [stage['id'] for stage in data['learningPath']]==['overview','application','selling']
 order=[id for stage in data['learningPath'] for id in stage['items']]
 assert len(order)==len(set(order))
 assert set(order)=={lesson['id'] for lesson in data['lessons']}|{'cable-types','sales-example','cases','quiz'}
 assert order[:4]==['basics','fiber','construction','cable-types']
 assert order.index('cable-types') < order.index('sales-example') < order.index('pricing') < order.index('quiz')
 assert len({x['id'] for x in data['lessons']})==18
 assert data['audience']=='Продажи в России'
 allowed_sources={'ocs01.ru','incab.ru','incab-holding.ru','mk-f.ru','spkb.ru','vols.expert','www.expert-labs.ru','cdn.nag.ru'}
 assert all(urlsplit(source[1]).hostname in allowed_sources for source in data['sources'].values())
 # The new introductory case may cite a source in addition to the lesson references.
 lesson_sources={ref for lesson in data['lessons'] for ref in lesson['sources']}
 assert set(data['sources'])==lesson_sources|{ref for ref in data['sources'] if re.fullmatch(r'handbook[1-9][0-9]*',ref)}
 for question in data['quiz']:
  assert 0<=question['answer']<len(question['options']) and question['explanation']
  assert any(l['id']==question['lesson'] for l in data['lessons'])
 assert len(data['cases'])==4 and data['memos']
 for case in data['cases']:
  assert case['task'] and case['answer'] and case['criteria']
  assert all(any(l['id']==id for l in data['lessons']) for id in case['lessons'])
 for lesson in data['lessons']:
  assert lesson['blocks'] and lesson['goal'] and lesson['module']
  assert lesson['practice']['task'] and lesson['practice']['answer'] and lesson['practice']['criteria']
  for ref in lesson['sources']:assert ref in data['sources']
 # Every listed product course must work independently and retain owner-only access.
 catalog=client.get('/training/courses.json',headers=admin).json
 assert {c['slug'] for c in catalog}==set(server.TRAINING_COURSES)
 assert len(catalog)==5
 for item in catalog:
  slug=item['slug'];base='/training/'+slug+'/'
  assert base in server.PORTAL_PAGES and base.rstrip('/') in server.PORTAL_PAGES
  page=client.get(base,headers=admin)
  assert page.status_code==200 and ('data-course="'+base+'course.json"') in page.get_data(as_text=True)
  assert client.get(base.rstrip('/'),headers=admin).status_code==308
  course=client.get(base+'course.json',headers=admin).json
  assert course['title']==item['title'] or (slug=='optical-cable' and course['title']=='Продажи оптического кабеля')
  assert len(course['lessons'])==item['lessons'] and len(course['quiz'])==item['questions'] and len(course['cases'])==item['cases']
  ids={l['id'] for l in course['lessons']}
  assert len(ids)==len(course['lessons'])
  handbook_sources={ref for ref in course['sources'] if re.fullmatch(r'handbook[1-9][0-9]*',ref)}
  assert handbook_sources and set(course['sources'])=={ref for l in course['lessons'] for ref in l['sources']}|handbook_sources
  course_sources=allowed_sources | ({'ssd.ru','lanmaster.ru','install-ltd.ru','www.install-ltd.ru','shop.nag.ru','b2b.nag.ru','volsip.ru'})
  if slug=='optical-closures':
   course_sources=course_sources|{'www.fusionsplicer.fujikura.com'}
   splice_lesson=next(lesson for lesson in course['lessons'] if lesson['id']=='capacity')
   assert {'kdzs45','kdzs60','kdzsRibbon'}<=set(splice_lesson['sources'])
   assert any(block['title']=='Какие бывают КДЗС' for block in splice_lesson['blocks'])
  assert all(urlsplit(v[1]).scheme=='https' and urlsplit(v[1]).hostname in course_sources for v in course['sources'].values())
  handbook=course['handbook']
  assert handbook['visualLesson'] in ids and handbook['worked']['answer'] and handbook['terms']
  picture=handbook['image']['src']
  assert handbook['image']['alt']
  if slug=='optical-cable':
   assert picture=='/training/assets/material-courses/incab-dpt-p-spec-cutaway.png' and handbook['image']['specification']
   database=client.get('/references/cables.json',headers=admin).json
   pictures={im['src']:im for im in database['images'].values()}
   groups={group['id'] for group in database['groups']}
   types=course['cableTypes']
   assert len(types['items'])==7 and len(types['cutaway'])==8 and len(types['exercise'])==3
   assert len({t['id'] for t in types['items']})==7
   for cable in types['items']:
    assert cable['group'] in groups and cable['where'] and cable['look'] and cable['ask'] and cable['trap']
    assert urlsplit(cable['sourceUrl']).hostname=='incab.ru'
    image=cable['image']
    src=image['src']
    assert src.startswith('/training/assets/material-courses/incab-') and src.endswith('-spec-cutaway.png')
    assert image['originalUrl']==src and urlsplit(image['specification']).hostname=='incab.ru'
    assert image['specification'].endswith('#page=1') and 'стр. 1' in image['credit']
    assert client.get(src,headers=admin).mimetype=='image/png'
    assert client.get(src).status_code==401
    assert client.get(src,headers=basic('Training manager','training-fixture-pw')).status_code==403
    if cable['id']!='tube':
     prior=image['preceding']
     reference=pictures[prior['src']]
     assert prior['sourceUrl']==reference['sourcePage'] and prior['originalUrl']==reference['original']
    else:
     assert 'preceding' not in image
  elif slug=='optical-closures':
   image=handbook['image']
   for photo in (image['preceding'],image):
    src=photo['src']
    assert src.startswith('/training/assets/material-courses/') and src.endswith('.jpg')
    assert photo['author'] and photo['sourceUrl'].startswith('https://commons.wikimedia.org/') and photo['licenseUrl']
    assert len(photo['markers'])==3 and all(0<=m['x']<=100 and 0<=m['y']<=100 and m['label'] for m in photo['markers'])
    assert client.get(src,headers=admin).mimetype=='image/jpeg'
    assert client.get(src).status_code==401
    assert client.get('/companies'+src,headers=basic('Training manager','training-fixture-pw')).status_code==403
  else:
   assert picture.startswith('/training/assets/material-courses/') and picture.endswith('.svg')
   assert client.get(picture,headers=admin).mimetype=='image/svg+xml'
   assert client.get(picture).status_code==401
   assert client.get('/companies'+picture,headers=basic('Training manager','training-fixture-pw')).status_code==403
  assert course['memos'] and course['glossary'] and course['audience']=='Продажи в России'
  for l in course['lessons']:
   assert l['blocks'] and l['goal'] and l['module']
   if slug!='optical-cable':assert len(l['blocks'])>=3 and l['sources']
   assert l['practice']['task'] and l['practice']['answer'] and l['practice']['criteria']
  for q in course['quiz']:
   assert q['lesson'] in ids and q['explanation'] and 0<=q['answer']<len(q['options'])
  for c in course['cases']:
   assert c['task'] and c['answer'] and c['criteria'] and set(c['lessons'])<=ids
  for path in [base,base+'index.html',base+'course.json','/companies'+base+'course.json']:
   assert client.get(path).status_code==(302 if path==base else 401),path
   for role in ('manager','warehouse'):
    for method in ('get','head'):
     assert getattr(client,method)(path,headers=basic('Training '+role,'training-fixture-pw')).status_code==403,(path,role)
   assert 'no-store' in client.get(path,headers=admin).headers['Cache-Control']
 # The overview and work prompts cover all five courses without changing their order or progress IDs.
 path='/training/beginner.json'
 assert client.get(path).status_code==401
 assert client.get(path,headers=basic('Training manager','training-fixture-pw')).status_code==403
 starter=client.get(path,headers=admin)
 assert starter.status_code==200 and 'no-store' in starter.headers['Cache-Control']
 kits=starter.json
 assert set(kits)==set(server.TRAINING_COURSES)
 for slug, kit in kits.items():
  ids={lesson['id'] for lesson in client.get('/training/'+slug+'/course.json',headers=admin).json['lessons']}
  assert set(kit['lessons'])==ids and all(kit['lessons'].values())
  assert len(kit['questions'])>=3 and kit['purpose'] and kit['stop']
  assert {x[0] for x in kit['priority']}<=ids and all(kit['example'].values())
 home=client.get('/training/',headers=admin).get_data(as_text=True)
 assert home.count('class="training-day"')==5 and 'id="sales-cheatsheet"' in home
 for slug,key in re.findall(r'href="/training/([^/]+)/#([^"]+)"',home):
  assert key in set(kits[slug]['lessons'])|{'memos','cases','start','quiz'}
 # New course deep links must survive session login, including the selected lesson.
 for slug in server.TRAINING_COURSES:
  login_client=server.app.test_client();target='/training/'+slug+'/#'+('purpose' if slug!='optical-cable' else 'basics')
  text=login_client.get('/login',query_string={'next':target}).get_data(as_text=True)
  csrf=re.search('name="csrf" value="([^"]+)"',text)[1]
  response=login_client.post('/login',data={'next':target,'login':'admin','password':os.environ['APP_PASSWORD'],'csrf':csrf})
  assert response.status_code==303 and response.location==target,(slug,response.location)
 assert client.get('/training/not-a-course/',headers=admin).status_code==404
 # Session login can return to the actual course, and existing areas remain accessible.
 text=client.get('/login?next=/training/optical-cable/').get_data(as_text=True)
 csrf=re.search('name="csrf" value="([^"]+)"',text)[1]
 response=client.post('/login?next=/training/optical-cable/',data={'login':'admin','password':os.environ['APP_PASSWORD'],'csrf':csrf})
 assert response.status_code==303 and response.location=='/training/optical-cable/'
 assert client.get('/training/optical-cable/').status_code==200
 for path in ['/','/companies/','/warehouse/','/admin/']:assert client.get(path).status_code==200,path
print('PASS: owner-only training documents/assets/aliases GET+HEAD; anonymous login; no-store; five independent courses; complete content; deep-link login; existing sections')
