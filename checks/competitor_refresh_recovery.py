"""Competitors: killed worker, old active run, and two authenticated starts."""
import base64
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

with tempfile.TemporaryDirectory() as data:
    os.environ.update(DATA_DIR=data,APP_USER='admin',
                      APP_PASSWORD='job-fixture-password',CLOSURE_PRICES_AUTOMATIC='0')
    import server
    import competitor_catalog as catalog

    headers={'Authorization':'Basic '+base64.b64encode(b'admin:job-fixture-password').decode(),
             'X-Requested-With':'OSK-Map'}
    client=server.app.test_client()
    listed=lambda:client.get('/competitors/api/products',headers=headers).get_json()
    def trigger():
        return client.post('/competitors/api/refresh',headers=headers,json={'sources':['install']})

    source=catalog.BY_SOURCE['install']
    row=catalog.make(source,source['url']+'catalog/recovery-fixture','Муфта тестовая')
    row.update(checkedAt='2026-12-13T04:30:00+00:00',
               detailCheckedAt='2026-12-13T04:30:00+00:00',
               prices=[catalog.price('Розница','450',currency='RUB')])
    catalog.save(row)
    product=lambda:client.get('/competitors/api/product/'+row['id'],headers=headers).get_json()
    old_product=product()
    process=subprocess.Popen([sys.executable,'-c',"""
import time
import competitor_catalog as c
with c._job_lock(), c.crm_store.connect() as db:
    db.execute('INSERT INTO competitor_jobs VALUES(?,?,?,?,?,?,?)',
               ('worker-will-die','running',time.time()-30*3600,None,'admin','details','install'))
    db.commit()
    print('locked',flush=True)
    time.sleep(120)
"""],cwd=Path(__file__).resolve().parents[1],stdout=subprocess.PIPE,text=True)
    try:
        assert process.stdout.readline().strip()=='locked'
        assert listed()['job']['state']=='running'
        assert not catalog.schedule_due(),'an old but live worker must not be duplicated'
        assert trigger().get_json()['jobId']=='worker-will-die'
    finally:
        process.kill()
        process.wait(timeout=10)
        process.stdout.close()

    assert listed()['job']['state']=='interrupted'
    assert listed()['job']['finished']
    assert product()==old_product,'recovery must preserve prices, dates and history'
    assert catalog.schedule_due()
    entered=threading.Event()
    release=threading.Event()
    calls=[]
    def mock_source(source,full,progress):
        calls.append(source['id'])
        progress('details',source['id'])
        entered.set()
        if not release.wait(10):
            raise TimeoutError('fixture worker not released')
    catalog.scrape_source=mock_source
    first=trigger()
    assert first.status_code==202
    job_id=first.get_json()['jobId']
    try:
        assert entered.wait(10)
        assert job_id!='worker-will-die'
        assert listed()['job']['state']=='running'
        second=trigger()
        assert second.status_code==202 and second.get_json()['jobId']==job_id
        assert calls==['install']
    finally:
        release.set()
    deadline=time.monotonic()+10
    while listed()['job']['state']=='running' and time.monotonic()<deadline:
        time.sleep(0.02)
    assert listed()['job']['state']=='completed'
    assert product()==old_product
    assert not catalog.schedule_due()

print('Competitor restart recovery and price preservation: OK')
