"""Verify verified manufacturer entries, exact kits, and no expanded public access."""
import base64
import json
import os
from pathlib import Path
import sys
import tempfile
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from closure_catalogue import load

catalogue = ROOT / 'app/references/closures'
verified = json.loads((catalogue / 'verified-catalogue.json').read_text(encoding='utf-8'))
entries = verified['entries']
all_entries = load()['entries']
assert entries and len({entry['id'] for entry in all_entries}) == len(all_entries)
assert len({entry['url'].rstrip('/') for entry in entries}) == len(entries)

for entry in entries:
    assert entry['evidence']['source'] == entry['url']
    assert urlsplit(entry['url']).scheme == 'https' and entry['technicalDescription']
    if entry['equipment']:
        assert entry['equipmentEvidence']['confirmedForExactModification']
    for photo in [entry['image'], *entry.get('gallery', [])]:
        assert photo['reviewed'] and photo['label']
        assert urlsplit(photo['source']).scheme == 'https'
        local = ROOT / 'app' / photo['src'].lstrip('/')
        raw = local.read_text(encoding='utf-8')
        assert '<svg' in raw and 'data:image/webp;base64,' in raw and '<script' not in raw
    assert not {'stock', 'price'} & set(entry)

mog = next(e for e in entries if e.get('article') == '130101-00088')
assert mog['fields']['cassetteCapacity'] == '48'
assert mog['fields']['cassettesIncluded'] == '1'
assert mog['fields']['cassettesMax'] == '2'
assert mog['fields']['capacity'] == '96'
assert 'ВКМ' in mog['fields']['portSeal']
assert next(e for e in all_entries if e['id'] == '57b74b7afd71db34')['article'] == '130101-00077'
assert any(e.get('article') == '10787' for e in entries)
assert any(e['url'].endswith('/00644.snr-fosc-l') for e in entries)
with tempfile.TemporaryDirectory() as tmp:
    os.environ.update(DATA_DIR=tmp, APP_USER='admin', APP_PASSWORD='closure-fixture-password')
    import server
    client = server.app.test_client()

    def headers(login):
        token = base64.b64encode((login + ':closure-fixture-password').encode()).decode()
        return {'Authorization': 'Basic ' + token, 'X-Requested-With': 'OSK-Map'}

    assert client.post('/api/admin/accounts', headers=headers('admin'), json={
        'login': 'Closure manager', 'role': 'manager', 'password': 'closure-fixture-password',
    }).status_code == 201
    for path in ['/references/closures/verified-catalogue.json', mog['image']['src']]:
        assert client.get(path).status_code == 401
        r = client.get(path, headers=headers('admin'))
        assert r.status_code == 200 and 'no-store' in r.headers['Cache-Control']
        assert client.get(path, headers=headers('Closure manager')).status_code == 403
        assert client.get('/companies' + path, headers=headers('Closure manager')).status_code == 403
print(f'PASS {len(entries)} manufacturer records: direct sources, reviewed local photos, exact kits, admin-only access')
