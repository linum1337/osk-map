"""Consistent SQL export of the complete SQLite database; no persistent dumps."""
import gzip
import os
import sqlite3
import tempfile
from pathlib import Path


class BackupSpaceError(OSError):
    pass


def build_dump(database):
    database = Path(database).resolve()
    fs = os.statvfs(tempfile.gettempdir())
    if fs.f_bavail * fs.f_frsize < database.stat().st_size * 2 + 64 * 1024**2:
        raise BackupSpaceError('Insufficient temporary storage for a consistent dump')
    output = tempfile.SpooledTemporaryFile(max_size=8 * 1024**2, mode='w+b')
    try:
        with tempfile.TemporaryDirectory(prefix='osk-database-dump-') as folder:
            os.chmod(folder, 0o700)
            snapshot = Path(folder) / 'snapshot.sqlite3'
            with sqlite3.connect(database.as_uri() + '?mode=ro', uri=True, timeout=30) as source, sqlite3.connect(snapshot) as target:
                source.backup(target, pages=256, sleep=.01)
                target.execute('PRAGMA journal_mode=DELETE')
                if target.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise ValueError('Database integrity check failed')
                with gzip.GzipFile(fileobj=output, mode='wb', compresslevel=6, mtime=0) as compressed:
                    for line in target.iterdump():
                        compressed.write((line + '\n').encode('utf-8'))
        output.seek(0)
        return output
    except BaseException:
        output.close()
        raise
