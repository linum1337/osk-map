"""A QR card grant is independent of every other section and role."""
import base64
import os
import re
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

with tempfile.TemporaryDirectory() as tmp:
    os.environ.update(DATA_DIR=tmp, APP_USER='admin', APP_PASSWORD='contact-card-fixture-password')
    import server, section_access
    server.app.config['SESSION_COOKIE_SECURE'] = False
    client = server.app.test_client()

    def headers(name='admin'):
        return {'Authorization': 'Basic ' + base64.b64encode(
            (name + ':' + os.environ['APP_PASSWORD']).encode()).decode(),
            'X-Requested-With': 'OSK-Map'}

    for name, role in [('Granted Warehouse','warehouse'), ('Other Warehouse','warehouse'), ('Existing Manager','manager')]:
        assert client.post('/api/admin/accounts', headers=headers(), json={
            'login': name, 'password': os.environ['APP_PASSWORD'], 'role': role}).status_code == 201

    def account(name):
        return next(u for u in client.get('/api/admin/accounts', headers=headers()).json if u['login'] == name)

    def update(name, permissions):
        return client.post('/api/admin/accounts/change', headers=headers(), json={
            'login': name, 'version': account(name)['version'], 'action': 'permissions', 'permissions': permissions})

    qr_paths = ['/settings/', '/settings/contact-card.js', '/settings/contact-card.css', '/vendor/qrcode-generator-2.0.4.js']
    for path in qr_paths:
        assert client.get(path, headers=headers()).status_code == 200, path
        assert client.get(path, headers=headers('Existing Manager')).status_code == 200, path
        for name in ['Granted Warehouse', 'Other Warehouse']:
            assert client.get(path, headers=headers(name)).status_code in (302, 403), path

    before = account('Granted Warehouse')
    granted = {**before['permissions'], 'contactCard': True}
    browser = server.app.test_client()
    token = re.search('name="csrf" value="([^"]+)"', browser.get('/login').text)[1]
    assert browser.post('/login', data={'login':'Granted Warehouse','password':os.environ['APP_PASSWORD'],'csrf':token}).status_code == 303
    assert browser.get('/api/me').status_code == 200

    assert update('Granted Warehouse', granted).status_code == 200
    assert browser.get('/api/me').status_code == 401
    after = account('Granted Warehouse')
    assert before['role'] == after['role'] == 'warehouse' and after['permissions'] == granted
    assert account('Other Warehouse')['permissions']['contactCard'] is False
    for path in qr_paths:
        assert client.get(path, headers=headers('Granted Warehouse')).status_code == 200, path
        assert client.get(path, headers=headers('Other Warehouse')).status_code in (302, 403), path
    for path in ['/api/admin/accounts','/api/records','/warehouse/api/prices','/api/admin/audit']:
        assert client.get(path, headers=headers('Granted Warehouse')).status_code == 403, path
    assert any(r['action']=='user_permissions' for r in client.get('/api/admin/audit', headers=headers()).json)
    assert 'Создать QR-код' in client.get('/settings/', headers=headers('Granted Warehouse')).text

    assert update('Granted Warehouse', before['permissions']).status_code == 200
    for path in qr_paths:
        assert client.get(path, headers=headers('Granted Warehouse')).status_code in (302, 403), path
    assert section_access.defaults('manager')['contactCard'] is True
    assert section_access.defaults('warehouse')['contactCard'] is False
    print('PASS: grant/revoke QR alone, existing managers, session invalidation, no additional warehouse/CRM/admin access, audit, QR form and assets')
