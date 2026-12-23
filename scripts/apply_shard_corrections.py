"""Aplica correcciones de texto aprobadas a fragmentos publicados SIN cambiar ningún identificador.

Cada corrección crea un fragmento nuevo con dirección por contenido (`<id>-<sha256[:16]>.json`), sube su
`checklistVersion`, mueve el anterior a `checklists/superseded/` (reversión y archivo; no se publica) y registra el
cambio en `importaciones/checklist_overrides.json`, que `build_app_index` aplica sobre el índice semilla.
La app sustituye la lista guardada solo si los ids y variantes se conservan (ChecklistPolicy.compatible) y la versión no baja.

Uso: python scripts/apply_shard_corrections.py          # aplica lo pendiente (idempotente)
     python scripts/apply_shard_corrections.py --check  # 1 si queda algo por aplicar
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def serialize(shard):
    return json.dumps(shard, ensure_ascii=False, separators=(',', ':')) + '\n'


def current_file(root, cid):
    files = sorted((root / 'checklists').glob(cid + '-*.json'))
    if len(files) != 1:
        raise ValueError(f'fragmento_no_unico:{cid}:{len(files)}')
    return files[0]


def apply(root=ROOT, check=False):
    spec = json.loads((root / 'importaciones' / 'correcciones_texto.json').read_text(encoding='utf-8'))
    overrides_path = root / 'importaciones' / 'checklist_overrides.json'
    overrides = json.loads(overrides_path.read_text(encoding='utf-8')) if overrides_path.exists() else {'schema': 1, 'overrides': {}}
    by_collection = {}
    for item in spec['correcciones']:
        by_collection.setdefault(item['coleccion'], []).append(item)
    pending = []
    for cid, items in by_collection.items():
        path = current_file(root, cid)
        shard = json.loads(path.read_text(encoding='utf-8'))
        rows = {r['id']: r for field in ('cards', 'pendingCards') for r in shard.get(field) or []}
        todo = []
        for item in items:
            row = rows.get(item['carta'])
            if row is None:
                raise ValueError(f"carta_inexistente:{item['carta']}")
            if row.get(item['campo']) == item['a']:
                continue
            if row.get(item['campo']) != item['de']:
                raise ValueError(f"valor_inesperado:{item['carta']}:{row.get(item['campo'])!r}")
            todo.append((row, item))
        if not todo:
            continue
        pending.append(cid)
        if check:
            continue
        before_ids = sorted(rows)
        old_version = shard.get('checklistVersion')
        for row, item in todo:
            row[item['campo']] = item['a']
        shard['checklistVersion'] = old_version + 1 if isinstance(old_version, int) else old_version
        assert sorted(r['id'] for field in ('cards', 'pendingCards') for r in shard.get(field) or []) == before_ids
        text = serialize(shard)
        digest = hashlib.sha256(text.encode('utf-8')).hexdigest()
        name = f'{cid}-{digest[:16]}.json'
        (root / 'checklists' / 'superseded').mkdir(exist_ok=True)
        path.rename(root / 'checklists' / 'superseded' / path.name)
        (root / 'checklists' / name).write_text(text, encoding='utf-8')
        overrides['overrides'][cid] = {
            'public_checklist_file': 'checklists/' + name, 'public_checklist_sha256': digest,
            'checklistVersion': shard['checklistVersion'], 'supersedes': 'checklists/' + path.name,
            'corrections': [i['carta'] + ':' + i['campo'] for _, i in todo]}
    if pending and not check:
        overrides_path.write_text(json.dumps(overrides, ensure_ascii=False, indent=1, sort_keys=True) + '\n', encoding='utf-8')
        sums = [f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}' for p in sorted((root / 'checklists').glob('*.json'), key=lambda f: f.name)]
        (root / 'checklists' / 'SHA256SUMS').write_text('\n'.join(sums) + '\n', encoding='utf-8')
    return pending


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true')
    args = ap.parse_args()
    done = apply(check=args.check)
    print(('PENDIENTE: ' if args.check else 'aplicado: ') + ', '.join(done) if done else 'sin cambios')
    sys.exit(1 if (args.check and done) else 0)
