"""One real Flask test client through the production routing (use a disposable DATA_DIR)."""
import os
from pathlib import Path
import re
import sqlite3

from server import app

base = 'https://osk.example.test'
headers = {'Origin': base}
client = app.test_client()
get = lambda path: client.get(path, base_url=base)
post = lambda path, data: client.post(path, data=data, base_url=base, headers=headers)
assert get('/healthz').status_code == 200
assert get('/baking/').headers['Location'] == '/baking/login'
assert get('/baking/setup/').headers['Location'] == '/login?next=/baking/setup/'
login = get('/login?next=/baking/setup/').get_data(as_text=True)
csrf = re.search(r'name="csrf" value="([^"]+)', login).group(1)
r = post('/login', dict(csrf=csrf, login=os.environ['APP_USER'], password=os.environ['APP_PASSWORD'], next='/baking/setup/'))
assert (r.status_code, r.headers.get('Location')) == (303, '/baking/setup/')
assert get('/baking/setup/').status_code == 200
assert b'/baking/' in get('/').data
assert get('/baking/api/admin/items').status_code == 401
fake = 'test-family-password-24'
assert post('/baking/setup/', dict(password=fake, confirm=fake)).status_code == 303
assert b'/baking/admin/' in get('/baking/').data
assert len(get('/baking/api/catalog').json['items']) == 15
outsider = app.test_client()
assert outsider.get('/baking/api/catalog', base_url=base).status_code == 401
assert outsider.get('/baking/admin/backup.sqlite3', base_url=base).status_code == 401
assert outsider.post('/baking/login',base_url=base,data=dict(password=fake),headers=headers).status_code == 303
assert outsider.get('/baking/admin/', base_url=base).status_code == 200
assert outsider.get('/api/me', base_url=base).status_code == 401
copy = get('/baking/admin/backup.sqlite3')
assert copy.status_code == 200 and copy.headers['Content-Disposition'].endswith('bakery.sqlite3"')
with sqlite3.connect(':memory:') as db:
    db.deserialize(copy.data)
    assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    assert db.execute('SELECT count(*) FROM items').fetchone()[0] == 15
data = Path(os.environ['DATA_DIR'])
assert (data/'bakery'/'bakery.sqlite3').exists() and (data/'crm.sqlite3').exists()
print('Shared-host test passed: owner setup, separate login and DB, catalog backup, CRM stays private.')
