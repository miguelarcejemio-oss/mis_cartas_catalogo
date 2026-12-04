"""Guarda de conservación de marcas a nivel de catálogo (solo lectura).

Las marcas "La tengo"/"Falta" del usuario se guardan por `coleccion_carta`. Una
actualización del catálogo que quite una colección o un ID de carta deja marcas
huérfanas. `compare(anterior, nuevo)` lista esas pérdidas; un ID retirado solo es
aceptable si la colección declara `cardAliases: {id_antiguo: id_nuevo}` y el
destino existe.

Uso:  python scripts/catalog_stability.py anterior.json nuevo.json
Sale con 1 si hay pérdidas.
"""
import json
import sys
from pathlib import Path


def _index(catalog):
    return {c.get('id'): c for c in catalog.get('collections', [])}


def compare(old, new):
    """Devuelve {'removed_collections': [...], 'dropped_cards': {col: [ids]}, 'bad_aliases': {col: [ids]}}."""
    problems = {'removed_collections': [], 'dropped_cards': {}, 'bad_aliases': {}}
    new_idx = _index(new)
    for cid, oc in _index(old).items():
        nc = new_idx.get(cid)
        if nc is None:
            problems['removed_collections'].append(cid)
            continue
        old_ids = {c.get('id') for c in oc.get('cards', []) if isinstance(oc.get('cards'), list)}
        new_ids = {c.get('id') for c in nc.get('cards', []) if isinstance(nc.get('cards'), list)}
        aliases = nc.get('cardAliases') or {}
        bad = sorted(k for k, v in aliases.items() if v not in new_ids)
        if bad:
            problems['bad_aliases'][cid] = bad
        dropped = sorted(i for i in old_ids - new_ids if aliases.get(i) not in new_ids)
        # Una colección que pasa a vacía por un fallo de fuente tampoco puede borrar cartas.
        if dropped:
            problems['dropped_cards'][cid] = dropped
    return {k: v for k, v in problems.items() if v}


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    old, new = (json.loads(Path(p).read_text(encoding='utf-8')) for p in argv)
    problems = compare(old, new)
    for key, value in problems.items():
        print(key, len(value), list(value)[:5] if isinstance(value, dict) else value[:5])
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
