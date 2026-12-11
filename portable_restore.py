"""Verify and prepare a decrypted OSK archive before launching on a new server."""
from contextlib import closing
from getpass import getpass
from pathlib import Path, PurePosixPath
import hashlib
import json
import os
import re
import sqlite3
import sys

FORMAT='osk-portable-v2'


def member(root,name):
    if not isinstance(name,str):
        raise ValueError('Некорректное имя файла.')
    key=PurePosixPath(name)
    if (key.is_absolute() or '..' in key.parts or len(key.parts)==0
            or key.as_posix()!=name or '\\' in name):
        raise ValueError('Небезопасный путь в архиве.')
    path=root
    for part in key.parts:
        path=path/part
        if path.is_symlink():raise ValueError('Символьная ссылка в архиве: '+name)
    if not path.is_file():raise ValueError('Отсутствует файл: '+name)
    return path


def verify(root):
    """Проверяет распакованную копию без записи в базу и без запуска сайта."""
    root=Path(root).resolve()
    manifest=json.loads(member(root,'BACKUP-MANIFEST.json').read_text(encoding='utf-8'))
    if manifest.get('format')!=FORMAT:raise ValueError('Неизвестный формат дампа.')
    files=manifest['files']
    dbs=manifest['databases']
    require={'Dockerfile','compose.restore.yaml','Caddyfile','data/crm.sqlite3','requirements.txt','server.py','portable_restore.py'}
    if not require.issubset(files) or 'data/crm.sqlite3' not in dbs:raise ValueError('Не хватает файлов для восстановления.')
    # Сначала проверяем каждый файл по описи, затем открываем снимки SQLite.
    for name,expected in files.items():
        path=member(root,name)
        with path.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
        if path.stat().st_size!=expected['size'] or digest!=expected['sha256']:
            raise ValueError('Контрольная сумма не совпала: '+name)
    if not set(dbs).issubset(files):raise ValueError('Некорректный список баз.')
    for name,expected in dbs.items():
        path=member(root,name)
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
            if db.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:
                raise ValueError('Нарушена целостность базы: '+name)
            tables=db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
            counts={t:db.execute('SELECT COUNT(*) FROM "'+t.replace('"','""')+'"').fetchone()[0] for t, in tables}
            if counts!=expected:raise ValueError('Число записей не совпало: '+name)
            if name=='data/private-industry-humor/feed.sqlite3':
                for media,n in db.execute('SELECT media,bytes FROM industry_humor WHERE media IS NOT NULL'):
                    key='data/private-industry-humor/uploads/'+media
                    if key not in files or files[key]['size']!=n:raise ValueError('Отсутствует вложение ленты.')
    if not isinstance(manifest.get('adminLogin'),str) or not manifest['adminLogin']:
        raise ValueError('Не указан владелец портала.')
    return manifest


def setup(root,domain,password):
    """Записывает новые настройки только после проверки чистой копии."""
    root=Path(root).resolve()
    manifest=verify(root)
    if not isinstance(domain,str) or len(domain)>253 or not re.fullmatch(r'(?:(?!-)[a-zA-Z0-9-]{1,63}(?<!-)\.)+(?!-)[a-zA-Z0-9-]{1,63}(?<!-)',domain):
        raise ValueError('Укажите домен без https://, порта, пути или пробелов.')
    if not isinstance(password,str) or not 16<=len(password)<=128 or any(ord(c)<32 or ord(c)==127 for c in password):
        raise ValueError('Новый пароль владельца должен содержать 16–128 символов.')
    paths={root/'.env':f'DOMAIN={domain}\n',root/'data/runtime-settings.json':json.dumps(
        {'APP_USER':manifest['adminLogin'],'APP_PASSWORD':password},ensure_ascii=False)+'\n'}
    # Повторный запуск не должен заменить рабочий пароль или домен.
    if any(p.exists() or p.is_symlink() for p in paths):
        raise ValueError('Настройки уже существуют. Используйте отдельный чистый каталог восстановления.')
    created=[]
    try:
        for path,body in paths.items():
            fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            created.append(path)
            with os.fdopen(fd,'w',encoding='utf-8') as stream:stream.write(body)
    except BaseException:
        for path in created:path.unlink(missing_ok=True)
        raise


def cli():
    root=Path(__file__).resolve().parent
    if len(sys.argv)!=2 or sys.argv[1] not in ('verify','setup'):
        raise SystemExit('Использование: python3 portable_restore.py verify | setup')
    try:
        if sys.argv[1]=='verify':
            m=verify(root)
            print('Дамп проверен:',len(m['files']),'файлов,',len(m['databases']),'баз.')
            return
        domain=input('Домен нового сервера: ').strip()
        password=getpass('Новый пароль владельца: ')
        if password!=getpass('Повторите пароль владельца: '):raise ValueError('Пароли не совпадают.')
        setup(root,domain,password)
        print('Настройки созданы. Запустите: docker compose -f compose.restore.yaml up -d --build')
    except (ValueError,OSError,KeyError,sqlite3.Error) as e:
        raise SystemExit('Восстановление остановлено: '+str(e)) from None


if __name__=='__main__':cli()
