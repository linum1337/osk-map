"""Add public carrier terminals without replacing the persistent transport catalogue."""
import argparse
import fcntl
import json
import math
import os
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
CATALOGUE = ROOT / 'catalogues/tsap-terminals.json'


def catalogue_rows(path=CATALOGUE):
    rows = json.loads(Path(path).read_text(encoding='utf-8'))['terminals']
    seen = set()
    for row in rows:
        key = row.get('sourceId')
        url = urlsplit(row.get('source', ''))
        if (row.get('carrier') != 'tsap' or not key or key in seen
                or url.scheme != 'https' or url.hostname not in ('www.avtotransit.ru', 'ekb.avtotransit.ru')
                or not row.get('address') or not row.get('city')):
            raise ValueError('Invalid TsAP terminal identity or source')
        for field, bound in (('lat', 90), ('lon', 180)):
            value = row.get(field)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or abs(value) > bound:
                raise ValueError('Invalid terminal coordinates')
        seen.add(key)
    if not rows:
        raise ValueError('Empty TsAP catalogue')
    return rows


def merge_terminals(existing, additions):
    if not isinstance(existing, list) or not all(isinstance(row, dict) for row in existing):
        raise ValueError('Invalid existing transport catalogue')
    result = list(existing)
    ids = {row.get('sourceId') for row in existing if row.get('carrier') == 'tsap'}
    addresses = {(row.get('city'), row.get('address')) for row in existing if row.get('carrier') == 'tsap'}
    for row in additions:
        if row['sourceId'] not in ids and (row['city'], row['address']) not in addresses:
            result.append(row)
            ids.add(row['sourceId'])
            addresses.add((row['city'], row['address']))
    return result


def apply(data_dir):
    folder = Path(data_dir) / 'modules/transport'
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / 'terminals-data.json'
    # Coordinate file replacement across concurrent maintenance invocations.
    with (folder / '.catalogue.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not target.is_file():
            raise RuntimeError('Existing transport catalogue is missing; refusing to replace it with a partial catalogue')
        raw = target.read_bytes()
        original = json.loads(raw)
        merged = merge_terminals(original, catalogue_rows())
        added = len(merged) - len(original)
        if added:
            backup = folder / 'terminals-before-tsap-2026-12-03.json'
            if backup.exists() and backup.read_bytes() != raw:
                backup = folder / ('terminals-before-tsap-' + os.urandom(8).hex() + '.json')
            with backup.open('wb') as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=folder, delete=False) as stream:
                staged = Path(stream.name)
                try:
                    json.dump(merged, stream, ensure_ascii=False)
                    stream.flush()
                    os.fsync(stream.fileno())
                except BaseException:
                    staged.unlink(missing_ok=True)
                    raise
            try:
                os.replace(staged, target)
            finally:
                staged.unlink(missing_ok=True)
        actual = json.loads(target.read_text(encoding='utf-8'))
        if actual != merged:
            raise RuntimeError('Transport catalogue verification failed')
        return {'added': added, 'tsap': sum(r.get('carrier') == 'tsap' for r in actual), 'total': len(actual), 'verified': True}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply-once', action='store_true', required=True)
    parser.parse_args()
    print('Transport TsAP: ' + json.dumps(apply(os.environ.get('DATA_DIR', str(ROOT / 'data')))))
