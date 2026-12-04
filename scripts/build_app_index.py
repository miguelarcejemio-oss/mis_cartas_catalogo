"""Publish the small-index endpoint used by installed Mis Cartas 1.25 APKs.

Keep their bundled catalogue references intact. Updated editions are included
inline, so an older APK never needs a new local shard or an application upgrade.
"""
import copy
import hashlib
import json
import re

WORLD_CUP = 'panini-fifa-wc-2026-adrenalyn'
DAIMA = 'panini-dragon-ball-daima-tcg'


def app_index(catalog, seed):
    result = copy.deepcopy(seed)
    entries = result['collections']
    if len({c['id'] for c in entries}) != len(entries):
        raise ValueError('duplicate_app_index_entry')
    for edition in (WORLD_CUP, DAIMA):
        fresh = next((c for c in catalog['collections'] if c['id'] == edition), None)
        position = next((i for i, c in enumerate(entries) if c['id'] == edition), None)
        if fresh is not None:
            fresh = copy.deepcopy(fresh)
            old = entries[position] if position is not None else None
            if len(fresh.get('cards', [])) < int((old or {}).get('card_count') or 0):
                raise ValueError('app_index_would_shrink:'+edition)
            ids = [c['id'] for c in fresh['cards']]
            if not ids or len(set(ids)) != len(ids):
                raise ValueError('invalid_app_index_ids:'+edition)
            # Inline data must not advertise the obsolete bundled shard.
            for key in ('public_checklist_file', 'public_checklist_sha256',
                        'bundled_checklist', '_checklistStored'):
                fresh.pop(key, None)
            fresh['card_count'] = len(ids)
            if position is None:
                entries.append(fresh)
            else:
                entries[position] = fresh
    result['updated'] = catalog.get('updated', result.get('updated'))
    result['schema_version'] = seed.get('schema_version', 1)
    return result


SHARD_ID = re.compile(r'^[a-z0-9_-]+$')
ENTRY_KEYS = ('id', 'name', 'season', 'brand', 'country', 'category', 'cover',
              'expected_note', 'status')


def shard_for(collection):
    """Checklist con direccion por contenido para una coleccion nueva.

    Devuelve (nombre_relativo, texto, entrada_de_indice) o None si no cumple el
    contrato que valida la app (id seguro, cartas con id unico, player texto, n definido).
    """
    cid = collection.get('id')
    cards = collection.get('cards')
    if not isinstance(cid, str) or not SHARD_ID.match(cid) or not isinstance(cards, list) or not cards:
        return None
    ids = [c.get('id') for c in cards]
    if any(not i for i in ids) or len(set(ids)) != len(ids):
        return None
    if any(not isinstance(c.get('player'), str) or 'n' not in c for c in cards):
        return None
    full = {k: v for k, v in collection.items() if k not in ('public_checklist_file', 'public_checklist_sha256')}
    full['card_count'] = len(cards)
    text = json.dumps(full, ensure_ascii=False, separators=(',', ':'), sort_keys=True)
    digest = hashlib.sha256(text.encode('utf-8')).hexdigest()
    name = f'checklists/{cid}-{digest[:16]}.json'
    entry = {k: collection[k] for k in ENTRY_KEYS if k in collection}
    entry.update(card_count=len(cards), pending_count=0,
                 public_checklist_file=name, public_checklist_sha256=digest)
    return name, text, entry


def new_collection_shards(catalog, seed):
    """Colecciones del catalogo ausentes del indice semilla (las existentes no se tocan)."""
    known = {c['id'] for c in seed['collections']}
    out, skipped = [], []
    for c in catalog.get('collections', []):
        if c.get('id') in known or not c.get('cards'):
            continue
        shard = shard_for(c)
        (out if shard else skipped).append(shard or c.get('id'))
    return out, skipped


def build_app_index(root, destination, catalog):
    path = root / 'importaciones/app_catalog_index_v125.json'
    if not path.exists():
        return  # Small build/test fixtures may not include the APK snapshot.
    seed = json.loads(path.read_text(encoding='utf-8'))
    result = app_index(catalog, seed)
    shards, _skipped = new_collection_shards(catalog, seed)
    if shards:
        (destination / 'checklists').mkdir(exist_ok=True)
    for name, text, entry in shards:
        (destination / name).write_text(text, encoding='utf-8')
        result['collections'].append(entry)
    (destination / 'catalog-index.json').write_text(
        json.dumps(result, ensure_ascii=False, separators=(',', ':')) + '\n',
        encoding='utf-8')
