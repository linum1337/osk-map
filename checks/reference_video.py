"""Owner-only reference videos: authorization, links, and login destination."""
import base64
import os
from pathlib import Path
import re
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

with tempfile.TemporaryDirectory() as tmp:
    os.environ.update(DATA_DIR=tmp, APP_USER='video-owner', APP_PASSWORD='reference-video-test-password')
    import server
    from section_access import REFERENCE_VIDEO, allowed_path, defaults

    app = server.app
    app.config['SESSION_COOKIE_SECURE'] = False
    client = app.test_client()
    def auth(login):
        raw = f"{login}:{os.environ['APP_PASSWORD']}".encode()
        return {'Authorization': 'Basic ' + base64.b64encode(raw).decode(), 'X-Requested-With': 'OSK-Map'}

    owner = auth('video-owner')
    staff = auth('Video Manager')
    assert client.post('/api/admin/accounts', headers=owner, json={
        'login': 'Video Manager', 'password': os.environ['APP_PASSWORD'], 'role': 'manager',
    }).status_code == 201
    assert f'href="{REFERENCE_VIDEO}"' in client.get('/references/', headers=owner).text
    staff_reference = client.get('/references/', headers=staff)
    assert staff_reference.status_code == 200 and REFERENCE_VIDEO not in staff_reference.text

    for url in (REFERENCE_VIDEO, REFERENCE_VIDEO.rstrip('/'), '/companies' + REFERENCE_VIDEO,
                '/references/video/index.html'):
        for method in ('GET', 'HEAD'):
            response = client.open(url, method=method, headers=staff)
            assert response.status_code == 403 and 'МТОК-К6' not in response.text, (url, method)
    other_admin = {'role': 'admin', 'login': 'not-the-owner', 'permissions': defaults('admin')}
    assert not allowed_path(other_admin, REFERENCE_VIDEO)
    assert client.get('/templates/reference-video.html', headers=staff).status_code == 404

    view = client.get(REFERENCE_VIDEO, headers=owner)
    assert view.status_code == 200 and view.headers['Cache-Control'] == 'private, no-store'
    assert view.headers['X-Robots-Tag'] == 'noindex, nofollow, noarchive'
    assert all(x in view.text for x in ('02:47', 'МТОК-К6', 'ШКОС-М', 'href="/references/"'))
    assert view.text.count('target="_blank" rel="noopener noreferrer"') == 3

    guest = app.test_client()
    blocked = guest.get(REFERENCE_VIDEO)
    assert blocked.status_code == 302 and 'МТОК-К6' not in blocked.text
    login = guest.get(blocked.location)
    token = re.search(r'name="csrf" value="([^"]+)"', login.text)[1]
    result = guest.post(blocked.location, data={
        'login': 'video-owner', 'password': os.environ['APP_PASSWORD'], 'csrf': token,
    })
    assert result.status_code == 303 and result.location == REFERENCE_VIDEO
    assert guest.get(REFERENCE_VIDEO).status_code == 200

print('PASS: owner-only menu and page, aliases, guest login, private cache, and verified source links')
