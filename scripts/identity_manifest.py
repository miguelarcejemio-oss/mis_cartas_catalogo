"""Inventario de identidades PUBLICADAS y comprobación de no regresión (solo lectura).

El manifiesto lista, por colección, todos los identificadores que alguna vez pudo guardar un usuario como
marca: cartas (`cards`), registros pendientes (`pendingCards`) y variantes (`parallels`), tanto del último
catalogo.json publicado como de los fragmentos de checklist que las APK instaladas ya tienen. Las marcas
se guardan por «coleccion_carta» y «coleccion_carta_p_<i>», así que perder un id equivale a perder una marca.

`check(manifest, catalog)` devuelve los problemas de un catálogo candidato frente al manifiesto:
colecciones retiradas, ids perdidos y variantes perdidas. Un id solo cuenta como conservado si sigue en
`cards` o `pendingCards` de su colección: los `cardAliases` NO bastan (la app no los consulta al admitir
una lista, ver catalog_stability.admission_problems).

Uso:
  python scripts/identity_manifest.py build   --catalog catalogo.json --shards checklists --out reference/identity-manifest.json.gz
  python scripts/identity_manifest.py check   --manifest reference/identity-manifest.json.gz --catalog catalogo.json
Sale con 1 si el candidato pierde algo y con 2 si no se pudo comparar.
"""
import argparse
import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = 1


def variant_key(variant):
    return variant.get('id') or f"{variant.get('name')}|{variant.get('type') or ''}"


def _rows(collection):
    for field in ('cards', 'pendingCards'):
        for row in collection.get(field) or []:
            if isinstance(row, dict) and row.get('id'):
                yield row


def inventory(collection):
    ids, variants = set(), {}
    for row in _rows(collection):
        ids.add(row['id'])
        keys = sorted(variant_key(v) for v in row.get('parallels') or [] if isinstance(v, dict))
        if keys:
            variants.setdefault(row['id'], set()).update(keys)
    return ids, variants


def build(catalog, shards):
    """catalog: dict de catalogo.json; shards: iterable de fragmentos ya cargados."""
    merged = {}
    for source, collections in (('catalog', catalog.get('collections', [])), ('shards', shards)):
        for collection in collections:
            ids, variants = inventory(collection)
            entry = merged.setdefault(collection['id'], {'ids': set(), 'variants': {}, 'sources': set()})
            entry['ids'] |= ids
            for cid, keys in variants.items():
                entry['variants'].setdefault(cid, set()).update(keys)
            entry['sources'].add(source)
    return {
        'schema': SCHEMA,
        'collections': {
            cid: {'ids': sorted(e['ids']),
                  'variants': {k: sorted(v) for k, v in sorted(e['variants'].items())},
                  'sources': sorted(e['sources'])}
            for cid, e in sorted(merged.items())},
    }


def extend(old, new):
    """Unión de dos manifiestos: solo crece (un id publicado no se olvida nunca)."""
    out = {'schema': SCHEMA, 'collections': {}}
    for cid in sorted(set(old['collections']) | set(new['collections'])):
        a = old['collections'].get(cid, {'ids': [], 'variants': {}, 'sources': []})
        b = new['collections'].get(cid, {'ids': [], 'variants': {}, 'sources': []})
        variants = {}
        for src in (a['variants'], b['variants']):
            for card_id, keys in src.items():
                variants.setdefault(card_id, set()).update(keys)
        out['collections'][cid] = {'ids': sorted(set(a['ids']) | set(b['ids'])),
                                   'variants': {k: sorted(v) for k, v in sorted(variants.items())},
                                   'sources': sorted(set(a['sources']) | set(b['sources']))}
    return out


def check(manifest, catalog):
    """Problemas del candidato frente al manifiesto: {'removed_collections','lost_ids','lost_variants'}."""
    if manifest.get('schema') != SCHEMA:
        raise ValueError('manifiesto_con_esquema_desconocido')
    by_id = {c['id']: c for c in catalog.get('collections', []) if c.get('id')}
    problems = {'removed_collections': [], 'lost_ids': {}, 'lost_variants': {}}
    for cid, expected in manifest['collections'].items():
        collection = by_id.get(cid)
        if collection is None:
            problems['removed_collections'].append(cid)
            continue
        ids, variants = inventory(collection)
        lost = sorted(set(expected['ids']) - ids)
        if lost:
            problems['lost_ids'][cid] = lost
        lost_v = {}
        for card_id, keys in expected['variants'].items():
            missing = sorted(set(keys) - variants.get(card_id, set()))
            if missing and card_id in ids:
                lost_v[card_id] = missing
        if lost_v:
            problems['lost_variants'][cid] = lost_v
    return {k: v for k, v in problems.items() if v}


def load_manifest(path):
    path = Path(path)
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'rt', encoding='utf-8') as handle:
        return json.load(handle)


def save_manifest(manifest, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(manifest, ensure_ascii=False, separators=(',', ':'), sort_keys=True)
    with gzip.GzipFile(filename='', mode='wb', fileobj=open(path, 'wb'), mtime=0) as handle:
        handle.write(text.encode('utf-8'))


def load_shards(directory):
    return [json.loads(p.read_text(encoding='utf-8')) for p in sorted(Path(directory).glob('*.json'))]


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=('build', 'check'))
    parser.add_argument('--catalog', type=Path, default=ROOT / 'catalogo.json')
    parser.add_argument('--shards', type=Path, default=ROOT / 'checklists')
    parser.add_argument('--out', type=Path)
    parser.add_argument('--extend', action='store_true', help='con build: unir con el manifiesto existente en --out (solo crece)')
    parser.add_argument('--manifest', type=Path, default=ROOT / 'reference' / 'identity-manifest.json.gz')
    args = parser.parse_args(argv)
    try:
        catalog = json.loads(args.catalog.read_text(encoding='utf-8'))
        if args.command == 'build':
            manifest = build(catalog, load_shards(args.shards))
            if args.extend and args.out.exists():
                manifest = extend(load_manifest(args.out), manifest)
            save_manifest(manifest, args.out)
            print('manifiesto:', len(manifest['collections']), 'colecciones,',
                  sum(len(c['ids']) for c in manifest['collections'].values()), 'identificadores')
            return 0
        problems = check(load_manifest(args.manifest), catalog)
    except (OSError, ValueError, KeyError) as exc:
        print('NO SE PUDO COMPARAR:', exc)
        return 2
    for key, value in problems.items():
        print('REGRESION', key, len(value), list(value)[:5] if isinstance(value, dict) else value[:5])
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
