"""Simula la actualización de una app con las listas publicadas (checklists/) como estado ANTERIOR.

Solo lectura. Para cada colección que existe en el fragmento publicado y en catalogo.json compara
identidades de carta y variantes (las marcas del usuario se guardan por «coleccion_carta[_p_i]»):
una actualización que las conserva no puede perder marcas; la que no las conserva es rechazada por
la app (ChecklistPolicy.compatible) y esta conserva la lista guardada con «actualización pendiente».
No toca datos personales ni la nube.
"""
import json
import sys
from pathlib import Path

try:
    from scripts.catalog_stability import admission_problems_for, compare
except ImportError:  # ejecución directa
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from scripts.catalog_stability import admission_problems_for, compare

ROOT = Path(__file__).resolve().parents[1]


def mark_keys(collection):
    """Claves de marcas que un usuario podría tener (cada carta y cada variante, también pendientes)."""
    keys = set()
    for field in ('cards', 'pendingCards'):
        for c in collection.get(field) or []:
            if not isinstance(c, dict):
                continue
            keys.add(f"{collection['id']}_{c['id']}")
            for i, _ in enumerate(c.get('parallels') or []):
                keys.add(f"{collection['id']}_{c['id']}_p_{i}")
    return keys


def classify(root=ROOT):
    catalog = json.loads((root / 'catalogo.json').read_text(encoding='utf-8'))
    by_id = {c['id']: c for c in catalog['collections']}
    out = {'same_identities': [], 'accepted_changed': [], 'rejected': [], 'not_in_catalog': []}
    for path in sorted((root / 'checklists').glob('*.json')):
        old = json.loads(path.read_text(encoding='utf-8'))
        new = by_id.get(old['id'])
        if new is None:
            out['not_in_catalog'].append(old['id'])
            continue
        problems = admission_problems_for(old, new)
        if problems:
            out['rejected'].append((old['id'], problems[:3], len(mark_keys(old) - mark_keys(new))))
        elif mark_keys(old) == mark_keys(new):
            out['same_identities'].append(old['id'])
        else:
            out['accepted_changed'].append((old['id'], len(mark_keys(old) - mark_keys(new))))
    return out


if __name__ == '__main__':
    r = classify()
    print(json.dumps({k: (len(v)) for k, v in r.items()}, ensure_ascii=False))
    print('aceptadas con marcas perdidas:', [x for x in r['accepted_changed'] if x[1]])
    print('rechazadas (la app conserva su lista):', len(r['rejected']))
