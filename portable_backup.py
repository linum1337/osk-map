"""Переносимый дамп ОСК: снимки SQLite → архив с описью → шифрование.

Доступ владельца проверяет маршрут в admin_routes.py. Этот модуль отвечает за
содержимое и целостность архива, а не за авторизацию или выдачу HTTP-ответа.
"""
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
APP_DIRS=('app','modules','catalogues','templates','bakery/public')
BAKERY_DB = "data/bakery/bakery.sqlite3"
BAKERY_SOURCE_FILES = (
    "bakery/__init__.py",
    "bakery/engine.py",
    "bakery/gateway.py",
    "bakery/editor_auth.py",
    "bakery/starter.json",
    "bakery/starter-v2.json",
)
APP_FILES=(
    '.dockerignore','Dockerfile','requirements.txt','compose.restore.yaml','Caddyfile',
    'README.md','MAINTAINING.md','ВОССТАНОВЛЕНИЕ.txt',
    'competitor_sources.json','competitor_presence.json','competitor_regions.json',
)
GIB=1024**3
MAX_BYTES=4*GIB


class BackupBusy(Exception): pass
class BackupSpace(Exception): pass
class BackupUnavailable(Exception): pass


def validate_passphrase(value):
    if (not isinstance(value,str) or not 8<=len(value)<=128
            or any(ord(c)<32 or ord(c)==127 for c in value) or value!=value.strip()):
        raise ValueError('Пароль архива: 8–128 символов, без управляющих символов и пробелов по краям.')
    try: return value.encode('utf-8')
    except UnicodeError as error: raise ValueError('Недопустимый символ в пароле архива.') from error


def snapshot(source,target):
    """Копирует согласованное состояние SQLite, включая подтверждённые записи WAL."""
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
    """Считает SHA-256 по мере записи файла, не перечитывая его целиком."""
    def __init__(self,source):
        self.source=source
        self.sha=hashlib.sha256()
    def read(self,size=-1):
        content=self.source.read(size)
        self.sha.update(content)
        return content


class _Tar:
    """Добавляет обычные файлы в архив и собирает опись для проверки на новом сервере."""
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


def _snapshot_databases(db, workspace):
    """Сначала закрываем снимки баз, потом читаем из них список вложений."""
    archived_crm = "data/crm.sqlite3"
    crm_copy = workspace / "crm.sqlite3"
    counts = {archived_crm: snapshot(db, crm_copy)}
    copies = [(archived_crm, crm_copy)]
    attachments = []

    # The bakery initializes its own database on first use. If that has
    # already happened, copy the committed content and drafts, not the WAL.
    bakery_dir = db.parent / "bakery"
    if bakery_dir.is_symlink():
        raise BackupUnavailable("Недопустимый каталог «Муки и магии».")
    bakery_source = bakery_dir / "bakery.sqlite3"
    if bakery_source.exists() or bakery_source.is_symlink():
        bakery_copy = workspace / "bakery.sqlite3"
        counts[BAKERY_DB] = snapshot(bakery_source, bakery_copy)
        copies.append((BAKERY_DB, bakery_copy))

    feed_dir = db.parent / "private-industry-humor"
    if not feed_dir.exists():
        return counts, copies, attachments
    if feed_dir.is_symlink():
        raise BackupUnavailable("Недопустимый каталог ленты.")
    source = feed_dir / "feed.sqlite3"
    upload_dir = feed_dir / "uploads"
    if not source.exists() and not upload_dir.exists():
        return counts, copies, attachments

    archived_feed = "data/private-industry-humor/feed.sqlite3"
    feed_copy = workspace / "feed.sqlite3"
    counts[archived_feed] = snapshot(source, feed_copy)
    copies.append((archived_feed, feed_copy))
    with closing(sqlite3.connect(feed_copy)) as db_copy:
        for name, size in db_copy.execute(
            "SELECT media,bytes FROM industry_humor WHERE media IS NOT NULL"
        ):
            if (
                not isinstance(name, str)
                or not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", name)
                or ".." in name
                or not isinstance(size, int)
                or size < 1
            ):
                raise BackupUnavailable("Некорректная запись о вложении ленты.")
            if upload_dir.is_symlink():
                raise BackupUnavailable("Недопустимый каталог вложений.")
            archive_name = f"data/private-industry-humor/uploads/{name}"
            attachments.append((archive_name, upload_dir / name, size))
    return counts, copies, attachments


def _module_files(root, data_dir):
    """Рабочие файлы модулей имеют приоритет над исходными файлами."""
    selected = {}
    for folder in (root / "module-data", data_dir / "modules"):
        if folder.exists():
            for path in _walk(folder):
                selected[path.relative_to(folder).as_posix()] = path
    return sorted(selected.items())


def _write_bundle(target, workspace, root, db, admin):
    """Собирает только разрешённые файлы и добавляет опись последней."""
    database_counts, copies, attachments = _snapshot_databases(db, workspace)

    with tarfile.open(target, "w:gz", compresslevel=3, format=tarfile.PAX_FORMAT) as tar:
        pack = _Tar(tar)
        for path in sorted(root.glob("*.py")):
            pack.file(path.name, path)
        for name in (*APP_FILES, *BAKERY_SOURCE_FILES):
            pack.file(name, root / name)
        for folder in APP_DIRS:
            for path in _walk(root / folder):
                pack.file(path.relative_to(root).as_posix(), path)
        for name, path in _module_files(root, db.parent):
            pack.file("data/modules/" + name, path)
        for name, path in copies:
            pack.file(name, path)
        for name, path, size in attachments:
            pack.file(name, path, expected_size=size)

        # Опись сама себя не хеширует. Инструкции входят в опись наравне с кодом.
        manifest = {
            "format": FORMAT,
            "createdAt": datetime.now(timezone.utc).isoformat(),
            "adminLogin": admin,
            "files": pack.entries,
            "databases": database_counts,
            "mediaCount": len(attachments),
        }
        manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
        pack.bytes("BACKUP-MANIFEST.json", manifest_bytes, record=False)


def build(db,admin,passphrase,root=ROOT):
    """Возвращает только зашифрованный поток, готовый для отправки владельцу."""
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
            # Пароль передаётся по stdin: его нет в файле, описи и аргументах процесса.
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
