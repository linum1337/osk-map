"""Owner-only portable archive; no source host keys or plaintext live credentials."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
import errno
import fcntl
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import tarfile
import tempfile

ROOT=Path(__file__).resolve().parent
FORMAT='osk-portable-v2'
APP_DIRS=('app','modules','catalogues','templates')
APP_FILES=('.dockerignore','Dockerfile','requirements.txt','compose.restore.yaml','Caddyfile',
           'README.md','competitor_sources.json','competitor_presence.json','competitor_regions.json')
GIB=1024**3
MAX_BYTES=4*GIB


class BackupBusy(Exception): pass
class BackupSpace(Exception): pass
class BackupUnavailable(Exception): pass


def validate_passphrase(value):
    if (not isinstance(value,str) or not 16<=len(value)<=128
            or any(ord(c)<32 or ord(c)==127 for c in value) or value!=value.strip()):
        raise ValueError('Пароль архива: 16–128 символов, без управляющих символов и пробелов по краям.')
    try: return value.encode('utf-8')
    except UnicodeError as error: raise ValueError('Недопустимый символ в пароле архива.') from error


def snapshot(source,target):
    if source.is_symlink() or not source.is_file():
        raise BackupUnavailable('Не найдено хранилище базы портала.')
    with closing(sqlite3.connect(source.absolute().as_uri()+'?mode=ro',uri=True,timeout=10)) as live:
        with closing(sqlite3.connect(target)) as copy:
            live.backup(copy,pages=512,sleep=.02)
            copy.execute('PRAGMA journal_mode=DELETE')
            _integrity(copy)
            return _table_counts(copy)


def _integrity(db):
    result=db.execute('PRAGMA integrity_check').fetchall()
    if result!=[('ok',)]: raise BackupUnavailable('Проверка целостности базы не прошла.')


def _table_counts(db):
    names=db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
    return {name:db.execute('SELECT COUNT(*) FROM "'+name.replace('"','""')+'"').fetchone()[0] for name, in names}


@contextmanager
def _with_lock(path):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as e: raise BackupBusy from e
        yield


def _walk(root):
    if root.is_symlink() or not root.is_dir():
        raise BackupUnavailable('Не найден ожидаемый каталог портала.')
    for directory,subfolders,files in os.walk(root,followlinks=False):
        folder=Path(directory)
        subfolders.sort()
        for name in tuple(subfolders):
            if (folder/name).is_symlink(): raise BackupUnavailable('В каталоге портала обнаружена ссылка.')
            if name.startswith('.') or name=='__pycache__': subfolders.remove(name)
        for name in sorted(files):
            if not name.startswith('.') and not name.endswith(('.tmp','.lock','.pyc')):
                yield folder/name


class _HashReader:
    def __init__(self,source):
        self.source=source
        self.sha=hashlib.sha256()
    def read(self,size=-1):
        content=self.source.read(size)
        self.sha.update(content)
        return content


class _Tar:
    def __init__(self,archive):
        self.archive=archive
        self.entries={}
        self.total=0

    def bytes(self,name,raw,record=True):
        if name in self.entries: raise BackupUnavailable('Повторяющийся файл в архиве.')
        entry=tarfile.TarInfo('osk-portal/'+name)
        entry.mode=0o600
        entry.size=len(raw)
        self.archive.addfile(entry,io.BytesIO(raw))
        if record:self.entries[name]={'size':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}

    def file(self,name,path,expected_size=None):
        if name in self.entries: raise BackupUnavailable('Повторяющийся файл в архиве.')
        try:
            fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        except OSError as e:
            if e.errno in (errno.ENOENT,errno.ELOOP):raise BackupUnavailable('Файл изменился или недоступен. Повторите создание дампа.') from e
            raise
        with os.fdopen(fd,'rb') as raw:
            before=os.fstat(raw.fileno())
            if not stat.S_ISREG(before.st_mode): raise BackupUnavailable('Обнаружен не обычный файл.')
            if expected_size is not None and before.st_size!=expected_size: raise BackupUnavailable('Размер вложения не совпадает с базой.')
            self.total+=before.st_size
            if self.total>MAX_BYTES: raise BackupSpace('Размер переносимого дампа превышает лимит 4 ГиБ.')
            if shutil.disk_usage(tempfile.gettempdir()).free<2*before.st_size+128*1024**2:
                raise BackupSpace('Недостаточно свободного места для дампа.')
            entry=tarfile.TarInfo('osk-portal/'+name)
            entry.mode=0o600
            entry.size=before.st_size
            body=_HashReader(raw)
            self.archive.addfile(entry,body)
            after=os.fstat(raw.fileno())
            if (before.st_mtime_ns,before.st_size)!=(after.st_mtime_ns,after.st_size):
                raise BackupUnavailable('Файл изменился во время копирования. Повторите создание дампа.')
            self.entries[name]={'size':before.st_size,'sha256':body.sha.hexdigest()}


INSTRUCTIONS='''ПОРТАЛ ОСК: ПЕРЕНОС НА НОВЫЙ СЕРВЕР

Понадобятся GnuPG, Python 3.11+, Docker Engine и Docker Compose v2.
Архив содержит рабочие данные. Не раскладывайте его в общедоступном каталоге.

1. В отдельном пустом каталоге: umask 077
   gpg --output osk-transfer.tar.gz --decrypt osk-portal-<дата>.tar.gz.gpg
   Укажите введённый в админке пароль архива. Проверьте успешный код выхода GPG.
   Только после этого: tar -xzf osk-transfer.tar.gz && cd osk-portal
2. python3 portable_restore.py verify
3. Направьте DNS нового домена на новый сервер. В этом каталоге выполните:
   python3 portable_restore.py setup
   Укажите новый домен и задайте НОВЫЙ пароль владельца (не пароль архива).
   Пароли других учётных записей сохраняются в виде хешей, сессии создаются заново.
4. docker compose -f compose.restore.yaml up -d --build
   docker compose -f compose.restore.yaml ps
   Откройте https://<новый-домен>/login. Проверьте компании, склад, новости,
   кабинет, карты, вложения и настройки доступа до переключения пользователей.
   Не накладывайте каталог data на уже работающий портал.

Архив содержит код, локальные ресурсы, базы, права и файлы модулей, а также
медиа ленты. Он не включает кэши, старые резервные копии, ключи SSH/TLS,
действующий пароль владельца, ключ сессии или секреты интеграций.
Новые TLS-сертификаты оформляет Caddy. Интеграции и CI/CD подключаются отдельно.
Автообновления прайсов на новом экземпляре по умолчанию выключены.
До завершения проверки не выключайте исходный портал. Храните зашифрованный
архив и его пароль раздельно; разархивированные рабочие данные не отправляйте в чаты.
'''


def _write_bundle(target,tmp,root,db,admin):
    dbs={}
    snapshot_path=tmp/'crm.sqlite3'
    dbs['data/crm.sqlite3']=snapshot(db,snapshot_path)
    stores=[('data/crm.sqlite3',snapshot_path)]
    humor=db.parent/'private-industry-humor'
    media=[]
    if humor.exists():
        if humor.is_symlink():raise BackupUnavailable('Недопустимый каталог ленты.')
        source=humor/'feed.sqlite3'
        if source.exists() or (humor/'uploads').exists():
            path=tmp/'feed.sqlite3'
            dbs['data/private-industry-humor/feed.sqlite3']=snapshot(source,path)
            stores.append(('data/private-industry-humor/feed.sqlite3',path))
            with closing(sqlite3.connect(path)) as copy:
                for name,size in copy.execute('SELECT media,bytes FROM industry_humor WHERE media IS NOT NULL'):
                    if (not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9._-]{1,128}',name)
                            or '..' in name or not isinstance(size,int) or size<1):
                        raise BackupUnavailable('Некорректная запись о вложении ленты.')
                    folder=humor/'uploads'
                    if folder.is_symlink():raise BackupUnavailable('Недопустимый каталог вложений.')
                    media.append((f'data/private-industry-humor/uploads/{name}',folder/name,size))
    with tarfile.open(target,'w:gz',compresslevel=3,format=tarfile.PAX_FORMAT) as tar:
        pack=_Tar(tar)
        for path in sorted(root.glob('*.py')):pack.file(path.name,path)
        for name in APP_FILES:pack.file(name,root/name)
        for folder in APP_DIRS:
            for path in _walk(root/folder):pack.file(path.relative_to(root).as_posix(),path)
        # Production persists module files in the volume. Defer to shipped defaults only for missing files.
        module_paths={}
        for base in (root/'module-data',db.parent/'modules'):
            if not base.exists():continue
            for path in _walk(base):
                name=path.relative_to(base).as_posix()
                module_paths[name]=path
        for name,path in sorted(module_paths.items()):pack.file('data/modules/'+name,path)
        for name,path in stores:pack.file(name,path)
        for name,path,size in media:pack.file(name,path,size)
        pack.bytes('ВОССТАНОВЛЕНИЕ.txt',INSTRUCTIONS.encode())
        manifest={'format':FORMAT,'createdAt':datetime.now(timezone.utc).isoformat(),
                  'adminLogin':admin,'files':pack.entries,'databases':dbs,'mediaCount':len(media)}
        pack.bytes('BACKUP-MANIFEST.json',json.dumps(manifest,ensure_ascii=False,indent=2).encode(),record=False)


def build(db,admin,passphrase,root=ROOT):
    secret=validate_passphrase(passphrase)
    db=Path(db).absolute()
    root=Path(root).absolute()
    if not isinstance(admin,str) or not admin:raise BackupUnavailable('Не определена учётная запись владельца.')
    if shutil.disk_usage(tempfile.gettempdir()).free<256*1024**2:
        raise BackupSpace('Недостаточно свободного места для дампа.')
    if not shutil.which('gpg'):raise BackupUnavailable('Шифрование архива недоступно на сервере.')
    output=tempfile.TemporaryFile(mode='w+b')
    try:
        with _with_lock(db.parent/'.portable-backup.lock'),tempfile.TemporaryDirectory(prefix='osk-portable-') as name:
            tmp=Path(name)
            home=tmp/'gpg';home.mkdir(mode=0o700)
            source=tmp/'bundle.tar.gz'
            _write_bundle(source,tmp,root,db,admin)
            if shutil.disk_usage(tmp).free<source.stat().st_size+64*1024**2:
                raise BackupSpace('Недостаточно места для шифрования дампа.')
            cmd=['gpg','--homedir',str(home),'--no-options','--batch','--no-tty','--pinentry-mode','loopback',
                 '--no-symkey-cache','--passphrase-fd','0','--symmetric','--cipher-algo','AES256',
                 '--s2k-mode','3','--s2k-digest-algo','SHA512','--s2k-count','65011712',
                 '--compress-algo','none','--output','-',str(source)]
            try:r=subprocess.run(cmd,input=secret+b'\n',stdout=output,stderr=subprocess.DEVNULL,timeout=300)
            except (subprocess.SubprocessError,OSError) as exc:raise BackupUnavailable('Не удалось зашифровать дамп.') from exc
            if r.returncode or output.tell()==0:raise BackupUnavailable('Не удалось зашифровать дамп.')
        output.seek(0)
        return output
    except BaseException:
        output.close()
        raise
