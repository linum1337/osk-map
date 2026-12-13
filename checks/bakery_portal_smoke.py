"""Production Flask router smoke test: use a disposable DATA_DIR."""
import os
from pathlib import Path
import re
import sqlite3

from server import app

base = 'https://osk.example.test'
headers = {'Origin': base}
owner = app.test_client()
visitor = app.test_client()
get = lambda path: owner.get(path, base_url=base)
read = lambda path: visitor.get(path, base_url=base)
assert read('/healthz').status_code == 200
assert read('/baking/').status_code == 200
assert len(read('/baking/api/catalog').json['items']) == 25
assert read('/baking/admin/').headers['Location'] == '/login?next=/baking/admin/'
assert read('/baking/admin/backup.sqlite3').status_code == 401
assert read('/baking/api/admin/items').status_code == 401
assert read('/api/me').status_code == 401
login = get('/login?next=/baking/admin/').get_data(as_text=True)
csrf = re.search(r'name="csrf" value="([^"]+)', login).group(1)
r = owner.post('/login', base_url=base, headers=headers,
               data=dict(csrf=csrf, login=os.environ['APP_USER'], password=os.environ['APP_PASSWORD'], next='/baking/admin/'))
assert (r.status_code, r.headers.get('Location')) == (303, '/baking/admin/')
assert get('/baking/admin/').status_code == 200
assert b'/baking/admin/' not in get('/').data
assert b'/baking/admin/' in get('/admin/').data
assert get('/baking/api/admin/items').status_code == 200
copy = get('/baking/admin/backup.sqlite3')
assert copy.status_code == 200 and copy.headers['Content-Disposition'].endswith('bakery.sqlite3"')
with sqlite3.connect(':memory:') as db:
    db.deserialize(copy.data)
    assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    assert db.execute('SELECT count(*) FROM items').fetchone()[0] == 25
data = Path(os.environ['DATA_DIR'])
assert (data/'bakery'/'bakery.sqlite3').exists() and (data/'crm.sqlite3').exists()
print('Public reader and separate data; owner-only editing via OSK login; no public CRM access.')
