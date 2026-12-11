"""Staff-readable humor feed with owner-only publishing and drafts."""
import os
import re
import shutil
import sqlite3
import tempfile
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from flask import Blueprint, abort, g, jsonify, redirect, render_template_string, request, send_file, send_from_directory
from werkzeug.exceptions import RequestEntityTooLarge

import crm_store

FEED = '/humor/'
LEGACY_FEED = '/admin/humor/'
STAFF_API = '/api/humor'
ASSET_ROOT = Path(__file__).resolve().parent / 'app/admin/humor'
EDITOR = '/admin/humor/manage/'
API = '/api/admin/humor'
PAGE_SIZE = 8
MAX_MEDIA = 64 * 1024**2
MAX_TOTAL = 512 * 1024**2
REQUEST_LIMIT = MAX_MEDIA + 256 * 1024
MIMES = {'mp4': 'video/mp4', 'webm': 'video/webm', 'jpg': 'image/jpeg',
         'png': 'image/png', 'webp': 'image/webp'}
MEDIA_NAME = re.compile(r'[a-f0-9]{32}\.(mp4|webm|jpg|png|webp)\Z')

PAGE = """<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{ title }} · ОСК</title>
<link rel="stylesheet" href="/portal-nav.css"><link rel="stylesheet" href="/portal-sections.css">
<link rel="stylesheet" href="/humor/humor.css">
<script src="/portal-nav.js" defer></script><script src="/humor/humor.js" defer></script>
</head><body class="osk-section osk-humor" data-manage="{{ 'true' if manage else 'false' }}" data-api="{{ api }}">
<main class="humor-shell">
<header class="osk-hero"><div><p class="eyebrow">ОСК · ЛЕНТА</p><h1>{{ title }}</h1>
<p>{{ 'Создавай текстовые посты и загружай короткие ролики или картинки.' if manage else 'Мемы, истории и ролики про связь.' }}</p></div>
{% if manage or owner %}<a class="humor-link" href="{{ feed if manage else editor }}">{{ 'Открыть ленту' if manage else 'Управлять публикациями' }}</a>{% endif %}
</header>
{% if manage %}
<section class="humor-editor" aria-labelledby="create-title">
<h2 id="create-title">Новая публикация</h2>
<form id="humor-form" enctype="multipart/form-data">
<label>Заголовок <input name="title" maxlength="120" placeholder="Например: Пятница на ВОЛС"></label>
<label>Текст <textarea name="body" maxlength="5000" rows="5" placeholder="История, шутка или подпись к ролику"></textarea></label>
<label>Ролик или изображение <input type="file" name="media" accept="video/mp4,video/webm,image/jpeg,image/png,image/webp" aria-describedby="media-help"></label>
<p id="media-help" class="humor-note">Один файл: MP4, WebM, JPG, PNG или WebP, до 64 МБ. Опубликованные посты видят все вошедшие в портал. Черновики видишь только ты.</p>
<div class="humor-actions"><button type="submit" class="primary" data-publish="true">Опубликовать</button>
<button type="submit" data-publish="false">Сохранить черновик</button></div>
<p id="humor-form-status" role="status" aria-live="polite"></p>
</form>
</section>
{% endif %}
<section aria-label="{{ 'Публикации и черновики' if manage else 'Лента публикаций' }}">
<div id="humor-items"></div>
<p id="humor-load-status" role="status" aria-live="polite"></p>
<button type="button" id="humor-more" hidden>Показать ещё</button>
</section>
</main></body></html>"""

ADMIN_LINK = '<a class="button" href="/admin/humor/manage/">Отраслевой юмор</a>'


def is_owner(user, username):
    return bool(user and user.get('role') == 'admin' and user.get('login') == username)


def private_dir():
    # The general administrator export includes only the CRM DB and public module data.
    # This separate directory remains on the persistent volume without leaking into it.
    path = crm_store.DB.parent / 'private-industry-humor'
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def connect():
    db = sqlite3.connect(private_dir() / 'feed.sqlite3', timeout=15)
    db.execute('PRAGMA journal_mode=WAL')
    return db


def media_dir():
    return private_dir() / 'uploads'


def init():
    with closing(connect()) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS industry_humor (
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, body TEXT NOT NULL,
            media TEXT UNIQUE, bytes INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL, published_at TEXT
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS industry_humor_feed ON industry_humor(published_at DESC,id DESC)")


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec='microseconds')


def kind_of(header):
    if (len(header) >= 16 and header[4:8] == b'ftyp' and
            16 <= int.from_bytes(header[:4], 'big') <= 4096):
        return 'mp4'
    if header.startswith(b'\x1a\x45\xdf\xa3') and b'webm' in header[:512]:
        return 'webm'
    if header.startswith(b'\xff\xd8\xff'):
        return 'jpg'
    if header.startswith(b'\x89PNG\r\n\x1a\n') and header[12:16] == b'IHDR':
        return 'png'
    if header[:4] == b'RIFF' and header[8:12] == b'WEBP':
        return 'webp'
    return None


def describe(row, endpoint):
    post_id, title, body, media, _, created, published = row
    ext = MEDIA_NAME.fullmatch(media)[1] if media and MEDIA_NAME.fullmatch(media) else None
    return dict(id=post_id, title=title, body=body, created=created, published=published,
                media=dict(url=f'{endpoint}/{post_id}/media', mime=MIMES[ext]) if ext else None)


def cursor(raw, manage):
    if request.args.get('before') is None:
        return None
    before = request.args.get('before', '')
    if not re.fullmatch(r'[1-9][0-9]{0,17}', before):
        raise ValueError('Некорректная страница ленты.')
    if manage:
        return (int(before),)
    try:
        date = datetime.fromisoformat(raw)
    except ValueError:
        raise ValueError('Некорректная дата страницы ленты.') from None
    if len(raw) != 32 or date.tzinfo != timezone.utc:
        raise ValueError('Некорректная дата страницы ленты.')
    return (raw, raw, int(before))


def register(app, username):
    init()
    bp = Blueprint('industry_humor', __name__)

    @bp.before_request
    def authorize():
        user = getattr(g, 'user', None)
        staff_routes = {'feed_page', 'staff_posts', 'staff_media', 'asset'}
        endpoint = (request.endpoint or '').split('.')[-1]
        if endpoint in staff_routes and request.method in {'GET', 'HEAD'} and user:
            return None
        if not is_owner(user, username):
            abort(403)

    @bp.after_request
    def private(response):
        response.headers['Cache-Control'] = 'private, no-store'
        response.headers['X-Robots-Tag'] = 'noindex, nofollow, noarchive'
        response.vary.add('Cookie')
        response.vary.add('Authorization')
        if response.mimetype == 'text/html':
            response.headers['Content-Security-Policy'] = (
                "default-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; "
                "frame-ancestors 'none'; style-src 'self' 'unsafe-inline'; img-src 'self'; media-src 'self'"
            )
        return response

    @bp.after_app_request
    def editor_link(response):
        if (request.method == 'GET' and request.path == '/admin/' and response.status_code == 200
                and response.mimetype == 'text/html' and is_owner(getattr(g, 'user', None), username)):
            response.direct_passthrough = False
            response.set_data(response.get_data(as_text=True).replace('<!-- OWNER_HUMOR_ADMIN -->', ADMIN_LINK, 1))
        return response

    @bp.get(FEED)
    def feed_page():
        return render_template_string(PAGE, title='Отраслевой юмор', manage=False,
                                      owner=is_owner(g.user, username), feed=FEED, editor=EDITOR, api=STAFF_API)

    @bp.get(LEGACY_FEED)
    def legacy_feed():
        return redirect(FEED)

    @bp.get('/humor/<any(humor.css,humor.js):name>')
    def asset(name):
        return send_from_directory(ASSET_ROOT, name)

    @bp.get(EDITOR)
    def manage_page():
        return render_template_string(PAGE, title='Отраслевой юмор · Управление', manage=True,
                                      owner=True, feed=FEED, editor=EDITOR, api=API)

    @bp.get(STAFF_API)
    def staff_posts():
        # Reader access never accepts manage=1, even if appended by hand.
        return list_posts(manage=False, endpoint=STAFF_API)

    @bp.get(API)
    def posts():
        return list_posts(manage=request.args.get('manage') == '1', endpoint=API)

    def list_posts(manage, endpoint):
        try:
            point = cursor(request.args.get('at', ''), manage)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        if manage:
            clause = 'WHERE id < ?' if point else ''
            order = 'id DESC'
        else:
            clause = 'WHERE published_at IS NOT NULL'
            if point:
                clause += ' AND (published_at < ? OR (published_at = ? AND id < ?))'
            order = 'published_at DESC, id DESC'
        with closing(connect()) as db:
            rows = db.execute(f'SELECT * FROM industry_humor {clause} ORDER BY {order} LIMIT ?',
                              (*(point or ()), PAGE_SIZE + 1)).fetchall()
        more = dict(before=rows[PAGE_SIZE-1][0], at=rows[PAGE_SIZE-1][6]) if len(rows) > PAGE_SIZE else None
        return jsonify(posts=[describe(row, endpoint) for row in rows[:PAGE_SIZE]], next=more)

    @bp.errorhandler(RequestEntityTooLarge)
    def too_large(_):
        return jsonify(error='Файл больше 64 МБ.'), 413

    @bp.post(API)
    def create():
        request.max_content_length = REQUEST_LIMIT
        request.max_form_parts = 8
        title = request.form.get('title', '').strip()
        body = request.form.get('body', '').strip()
        media = request.files.get('media')
        publish = request.form.get('publish')
        if publish not in {'true', 'false'} or len(title) > 120 or len(body) > 5000 or '\0' in title + body:
            return jsonify(error='Проверьте текст и статус публикации.'), 400
        mime = None
        filename = None
        size = 0
        target = None
        pending = None
        completed = False
        try:
            if media and media.filename:
                start = media.stream.read(512)
                suffix = kind_of(start)
                if suffix is None:
                    return jsonify(error='Нужен файл MP4, WebM, JPG, PNG или WebP.'), 400
                mime = MIMES[suffix]
                path = media_dir()
                path.mkdir(mode=0o700, parents=True, exist_ok=True)
                name = uuid.uuid4().hex
                filename = f'{name}.{suffix}'
                target = path / filename
                # Stage outside the backed-up media folder. Keep the final move on the same volume.
                with tempfile.NamedTemporaryFile(dir=crm_store.DB.parent, prefix='.humor-', delete=False) as out:
                    pending = out.name
                    out.write(start)
                    size = len(start)
                    for chunk in iter(lambda: media.stream.read(1024 * 1024), b''):
                        size += len(chunk)
                        if size > MAX_MEDIA:
                            raise RequestEntityTooLarge()
                        out.write(chunk)
            if not (title or body or filename):
                return jsonify(error='Добавьте текст, заголовок или файл.'), 400
            now = stamp()
            with closing(connect()) as db, db:
                db.execute('BEGIN IMMEDIATE')
                used = db.execute('SELECT COALESCE(SUM(bytes),0) FROM industry_humor').fetchone()[0]
                if used + size > MAX_TOTAL:
                    return jsonify(error='Хранилище ленты заполнено (512 МБ).'), 409
                if pending:
                    if shutil.disk_usage(media_dir()).free < max(size, 512 * 1024**2):
                        return jsonify(error='Недостаточно места для загрузки файла.'), 507
                    os.replace(pending, target)
                    pending = None
                post_id = db.execute(
                    'INSERT INTO industry_humor(title,body,media,bytes,created_at,published_at) VALUES (?,?,?,?,?,?)',
                    (title, body, filename, size, now, now if publish == 'true' else None),
                ).lastrowid
            completed = True
            return jsonify(id=post_id, published=publish == 'true', mime=mime), 201
        except OSError:
            return jsonify(error='Не удалось сохранить файл. Проверьте свободное место.'), 507
        finally:
            if pending:
                os.unlink(pending)
            if not completed and target is not None and target.exists():
                target.unlink()

    @bp.post(API + '/<int:post_id>/visibility')
    def visibility(post_id):
        request.max_content_length = 2048
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or type(payload.get('published')) is not bool:
            return jsonify(error='Укажите статус публикации.'), 400
        with closing(connect()) as db, db:
            updated = db.execute('UPDATE industry_humor SET published_at = '
                                 'CASE WHEN ? THEN COALESCE(published_at, ?) ELSE NULL END WHERE id=?',
                                 (payload['published'], stamp(), post_id))
            if not updated.rowcount:
                abort(404)
        return jsonify(published=payload['published'])

    @bp.get(STAFF_API + '/<int:post_id>/media')
    def staff_media(post_id):
        return send_media(post_id, published_only=True)

    @bp.get(API + '/<int:post_id>/media')
    def media(post_id):
        return send_media(post_id, published_only=False)

    def send_media(post_id, published_only):
        sql = 'SELECT media FROM industry_humor WHERE id=?'
        if published_only:
            sql += ' AND published_at IS NOT NULL'
        with closing(connect()) as db:
            row = db.execute(sql, (post_id,)).fetchone()
        match = MEDIA_NAME.fullmatch(row[0]) if row and row[0] else None
        if not match:
            abort(404)
        file = media_dir() / row[0]
        if not file.is_file() or file.is_symlink():
            abort(404)
        return send_file(file, mimetype=MIMES[match[1]], conditional=True,
                         etag=False, max_age=0, download_name=f'osk-humor-{post_id}.{match[1]}')

    app.register_blueprint(bp)
