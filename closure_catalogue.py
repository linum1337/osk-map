"""Closure reference additions and sourced manufacturer identities."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parent/'app/references/closures'
def load():
 data=json.loads((ROOT/'closures.json').read_text())
 extra=json.loads((ROOT/'table-catalogue.json').read_text())
 entries=data['entries'];known={e['id'] for e in entries}
 for e in extra.get('entries',[]):
  if e['id'] in known:raise ValueError('Duplicate closure catalogue id')
  entries.append(e);known.add(e['id'])
 for e in entries:
  identity=extra.get('identities',{}).get(e['id'])
  if identity:e.update(identity)
 return data
