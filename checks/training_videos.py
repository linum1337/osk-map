"""Course video cards follow existing course grants, including static aliases."""
import base64
import os
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

with tempfile.TemporaryDirectory() as tmp:
    os.environ.update(DATA_DIR=tmp, APP_USER='video-owner', APP_PASSWORD='training-video-test-password')
    import server
    from section_access import defaults

    client = server.app.test_client()
    def auth(login):
        header = base64.b64encode(f"{login}:{os.environ['APP_PASSWORD']}".encode()).decode()
        return {'Authorization': 'Basic ' + header, 'X-Requested-With': 'OSK-Map'}

    owner, staff = auth('video-owner'), auth('Course Viewer')
    assert client.post('/api/admin/accounts', headers=owner, json={
        'login': 'Course Viewer', 'password': os.environ['APP_PASSWORD'], 'role': 'manager',
    }).status_code == 201
    accounts = client.get('/api/admin/accounts', headers=owner).json
    current = next(user for user in accounts if user['login'] == 'Course Viewer')
    grants = defaults('manager')
    grants['training:optical-closures'] = True
    assert client.post('/api/admin/accounts/change', headers=owner, json={
        'login': 'Course Viewer', 'version': current['version'], 'action': 'permissions',
        'permissions': grants,
    }).status_code == 200
    sizes = {'optical-cable': 3, 'optical-closures': 5, 'optical-crosses': 1, 'twisted-pair': 1}
    for slug, count in sizes.items():
        url = f'/training/{slug}/'
        admin_view = client.get(url, headers=owner)
        assert admin_view.status_code == 200 and '<summary>Видео к курсу' in admin_view.text
        assert admin_view.text.count('target="_blank" rel="noopener noreferrer"') == count
        staff_view = client.get(url, headers=staff)
        assert staff_view.status_code == (200 if slug == 'optical-closures' else 403), url
        assert ('Видео к курсу' in staff_view.text) == (slug == 'optical-closures'), url
        assert client.get(url, headers={'Accept': 'text/html'}).status_code == 302
        if slug != 'optical-closures':
            assert client.get('/companies'+url+'index.html', headers=staff).status_code == 403
    assert client.get('/references/video/', headers=staff).status_code == 403
print('PASS: ten source links across four courses; granted and denied accounts, private reference unchanged')
