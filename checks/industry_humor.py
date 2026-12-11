"""Owner-only portal feed, safe media, drafts, pagination and range playback."""
import base64
import io
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as tmp:
    os.environ.update(DATA_DIR=tmp, APP_USER='owner', APP_PASSWORD='test-humor-owner-123')
    import server
    import industry_humor as humor

    client = server.app.test_client()

    def auth(name, password='test-humor-owner-123'):
        return {'Authorization': 'Basic ' + base64.b64encode(f'{name}:{password}'.encode()).decode(),
                'X-Requested-With': 'OSK-Map'}

    owner = auth('owner')
    for login, role in [('Test Manager', 'manager'), ('Other Admin', 'manager')]:
        user = client.post('/api/admin/accounts', headers=owner,
                           json={'login': login, 'password': 'test-humor-owner-123', 'role': role})
        assert user.status_code == 201, user.get_data(as_text=True)
    manager, other = auth('Test Manager'), auth('Other Admin')
    import json
    import crm_store
    import section_access
    import auth_store
    access = section_access.defaults('manager')
    access['administration'] = True
    with crm_store.connect() as db:
        db.execute('INSERT INTO user_section_access(login,permissions) VALUES (?,?)',
                   (auth_store.normalize('Other Admin'), json.dumps(access)))
    assert client.get('/admin/', headers=other).status_code == 200
    assert not humor.is_owner({'role':'admin','login':'Another Admin'}, 'owner')
    assert client.get(humor.FEED).status_code in {302,401}
    for headers in [manager, other]:
        assert b'/admin/humor/' not in client.get('/', headers=headers).data
        assert b'/admin/humor/manage/' not in client.get('/admin/', headers=headers).data
        assert b'OSK_OWNER_HUMOR' not in client.get('/access.js', headers=headers).data
        for path in [humor.FEED, humor.EDITOR, humor.API, humor.API+'/1/media']:
            for method in [client.get, client.head]:
                assert method(path, headers=headers).status_code == 403, (path, method, headers)
        assert client.post(humor.API, headers=headers, data={}).status_code == 403
        assert client.post(humor.API+'/1/visibility', headers=headers, json={'published': True}).status_code == 403

    assert b'/admin/humor/' in client.get('/', headers=owner).data
    assert b'/admin/humor/manage/' in client.get('/admin/', headers=owner).data
    assert b'OSK_OWNER_HUMOR=true' in client.get('/access.js', headers=owner).data
    assert client.get(humor.EDITOR, headers=owner).status_code == 200
    assert client.get(humor.FEED, headers=owner).headers['X-Robots-Tag'].startswith('noindex')
    assert client.get(humor.API, headers=owner).json == {'posts': [], 'next': None}

    def add(**kw):
        return client.post(humor.API, headers=owner, data=kw)

    assert add(publish='true').status_code == 400
    assert add(title='x'*121, publish='true').status_code == 400
    assert add(publish='true', media=(io.BytesIO(b'<script>'), 'fake.mp4')).status_code == 400
    assert client.post(humor.API, headers={**owner, 'Origin':'https://external.test'},
                       data={'title':'unsafe','publish':'true'}).status_code == 403
    draft = add(title='<script>draft</script>', body='First line\nSecond line', publish='false')
    assert draft.status_code == 201
    draft_id = draft.json['id']
    assert client.get(humor.API, headers=owner).json['posts'] == []
    listing = client.get(humor.API+'?manage=1', headers=owner).json['posts']
    assert listing[0]['title'] == '<script>draft</script>' and listing[0]['published'] is None
    content = b'\x00\x00\x00\x18ftypisom\x00\x00\x00\x01isommp42' + b'test' * 40
    clip = add(publish='true', media=(io.BytesIO(content), '../../source.mp4'))
    assert clip.status_code == 201, clip.get_data(as_text=True)
    clip_id = clip.json['id']
    media_url = f'{humor.API}/{clip_id}/media'
    assert client.get(media_url, headers=other).status_code == 403
    response = client.get(media_url, headers={**owner, 'Range': 'bytes=0-7'})
    assert response.status_code == 206 and response.data == content[:8]
    assert response.headers['Content-Type'] == 'video/mp4'
    assert response.headers['Cache-Control'] == 'private, no-store'
    assert response.headers['X-Content-Type-Options'] == 'nosniff'
    assert Path(humor.media_dir()).parent == Path(tmp) / 'private-industry-humor'
    assert not (Path(tmp) / 'modules' / 'industry-humor').exists()
    assert client.get('/admin/humor/../private-industry-humor/feed.sqlite3', headers=other).status_code in {403, 404}

    assert client.post(f'{humor.API}/{draft_id}/visibility', headers=owner, json={'published': True}).status_code == 200
    assert [row['id'] for row in client.get(humor.API, headers=owner).json['posts']] == [draft_id, clip_id]
    assert client.post(f'{humor.API}/{draft_id}/visibility', headers=owner, json={'published': False}).status_code == 200
    assert [row['id'] for row in client.get(humor.API, headers=owner).json['posts']] == [clip_id]
    with humor.connect() as db:
        assert db.execute('SELECT COUNT(*) FROM industry_humor').fetchone()[0] == 2

    for idx in range(10):
        assert add(title='Test ' + str(idx), publish='true').status_code == 201
    p1 = client.get(humor.API, headers=owner).json
    p2 = client.get(humor.API, headers=owner, query_string=p1['next']).json
    ids = [row['id'] for row in p1['posts'] + p2['posts']]
    assert len(set(ids)) == 11 and ids == sorted(ids, reverse=True) and p2['next'] is None
    assert client.get(humor.API+'?before=1&at=invalid',headers=owner).status_code == 400
    humor.MAX_TOTAL = len(content)
    limit = add(publish='false', media=(io.BytesIO(content), 'clip.mp4'))
    assert limit.status_code == 409 and len(list(humor.media_dir().glob('*'))) == 1
    assert not list(Path(tmp).glob('.humor-*'))
    print('PASS: owner-only pages/API/bytes, other admin denied, visibility, MIME/ranges, isolated data, cursor pagination, cleanup')
