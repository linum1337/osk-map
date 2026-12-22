"""Combine the closure reference, sourced identities, and verified manufacturer SKUs."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent / 'app/references/closures'


def load():
    data = json.loads((ROOT / 'closures.json').read_text(encoding='utf-8'))
    supplement = json.loads((ROOT / 'table-catalogue.json').read_text(encoding='utf-8'))
    verified_path = ROOT / 'verified-catalogue.json'
    verified = json.loads(verified_path.read_text(encoding='utf-8')) if verified_path.is_file() else {}
    kabco = json.loads((ROOT / 'kabco-catalogue.json').read_text(encoding='utf-8'))
    entries = data['entries']
    known = {entry['id'] for entry in entries}
    for catalogue in (supplement, verified, kabco):
        for entry in catalogue.get('entries', []):
            if entry['id'] in known:
                raise ValueError(f"Duplicate closure catalogue id: {entry['id']}")
            entries.append(entry)
            known.add(entry['id'])
    for entry in entries:
        for catalogue in (supplement, verified, kabco):
            identity = catalogue.get('identities', {}).get(entry['id'])
            if identity:
                entry.update(identity)
    return data
