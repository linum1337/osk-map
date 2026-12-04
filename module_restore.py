"""Restore missing map snapshots from a private archive without replacing data."""
import fcntl
import json
import math
import os
import tempfile
from pathlib import Path

FILES = {
    'transport': {'terminals-data.json', 'offline-map.json', 'offline-towns.json', 'gazetteer-data.json'},
    'suppliers': {'suppliers.json', 'networks.json'},
}


def validate(module, name, value):
    if name == 'offline-map.json':
        valid = isinstance(value, dict) and value.get('type') == 'FeatureCollection' and isinstance(value.get('features'), list) and bool(value['features'])
    elif name == 'networks.json':
        valid = isinstance(value, dict) and bool(value) and all(isinstance(k, str) and isinstance(v, dict) for k, v in value.items())
    elif name in ('offline-towns.json', 'gazetteer-data.json'):
        valid = isinstance(value, list) and bool(value) and all(isinstance(r, list) and len(r) >= 3 and isinstance(r[0], str) for r in value)
    else:
        valid = isinstance(value, list) and bool(value) and all(isinstance(r, dict) for r in value)
        if valid:
            for row in value:
                if module == 'transport' and not all(isinstance(row.get(k), str) and row[k] for k in ('address', 'carrier', 'city')):
                    valid = False
                    break
                for field, bound in (('lat', 90), ('lon', 180)):
                    v = row.get(field)
                    if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or abs(v) > bound):
                        valid = False
    if not valid:
        raise ValueError('Некорректный файл каталога: ' + name)
    return json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8')


def restore(data_dir, payload):
    if not isinstance(payload, dict) or set(payload) != {'modules'} or not isinstance(payload['modules'], dict) or not payload['modules'] or set(payload['modules']) - FILES.keys():
        raise ValueError('Выберите данные карт ТК или поставщиков')
    prepared = []
    for module, files in payload['modules'].items():
        if not isinstance(files, dict) or not files or set(files) - FILES[module]:
            raise ValueError('Недопустимый файл каталога')
        for name, value in files.items():
            prepared.append((module, name, validate(module, name, value)))
    if sum(len(raw) for _, _, raw in prepared) > 10_000_000:
        raise ValueError('Слишком большой каталог')
    root = Path(data_dir) / 'modules'
    if root.is_symlink():
        raise ValueError('Недопустимый каталог данных')
    root.mkdir(parents=True, exist_ok=True)
    imported, skipped, staged, linked = [], [], [], []
    with (root / '.restore.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            for module, name, raw in prepared:
                folder = root / module
                if folder.is_symlink():
                    raise ValueError('Недопустимый каталог данных')
                folder.mkdir(exist_ok=True)
                target = folder / name
                if target.is_symlink():
                    raise ValueError('Недопустимый файл каталога')
                # Preserve even independently changed or empty files. Restore only absence.
                if target.exists() or module == 'suppliers' and (folder / ('data.js' if name == 'suppliers.json' else 'networks.js')).exists():
                    skipped.append(module + '/' + name)
                    continue
                with tempfile.NamedTemporaryFile(dir=folder, delete=False) as stream:
                    temp = Path(stream.name)
                    staged.append((temp, target, module + '/' + name))
                    stream.write(raw)
                    stream.flush()
                    os.fsync(stream.fileno())
            for temp, target, label in staged:
                try:
                    os.link(temp, target)  # Atomic, and never overwrites a concurrent writer.
                except FileExistsError:
                    skipped.append(label)
                else:
                    linked.append((temp, target))
                    imported.append(label)
        except BaseException:
            for temp, target in linked:
                if target.exists() and target.stat().st_ino == temp.stat().st_ino:
                    target.unlink()
            raise
        finally:
            for temp, _, _ in staged:
                temp.unlink(missing_ok=True)
    return {'imported': imported, 'skipped': skipped}
