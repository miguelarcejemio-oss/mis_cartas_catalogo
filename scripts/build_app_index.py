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


def apply_overrides(entries, overrides):
    """Correcciones aprobadas sobre entradas del índice semilla (nuevo fragmento y versión; nada más)."""
    by_id = {c['id']: c for c in entries}
    for cid, item in (overrides or {}).get('overrides', {}).items():
        entry = by_id.get(cid)
        if entry is None:
            raise ValueError('override_de_coleccion_inexistente:' + cid)
        if entry.get('public_checklist_file') != item['supersedes']:
            if entry.get('public_checklist_file') == item['public_checklist_file']:
                continue  # ya aplicado
            raise ValueError('override_no_parte_del_fragmento_esperado:' + cid)
        entry['public_checklist_file'] = item['public_checklist_file']
        entry['public_checklist_sha256'] = item['public_checklist_sha256']
        entry['checklistVersion'] = item['checklistVersion']


def app_index(catalog, seed, overrides=None):
    result = copy.deepcopy(seed)
    entries = result['collections']
    apply_overrides(entries, overrides)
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


def shard_problem(collection):
    """Motivo por el que la app rechazaria la coleccion (o su shard), o None si es valida.

    Replica validCatalogCollections() de app.js y las comprobaciones de
    PublicCatalog.load() de public-catalog.js (APK 1.25, solo codigo extraido):
    id y name texto no vacios, cards/pendingCards listas, id de carta texto no
    vacio y unico entre cards+pendingCards, n definido, player texto.
    """
    cid = collection.get('id')
    if not isinstance(cid, str) or not cid:
        return 'id_invalido'
    if not SHARD_ID.match(cid):
        return 'id_con_caracteres_no_permitidos'
    if not isinstance(collection.get('name'), str) or not collection['name'].strip():
        return 'sin_name'
    cards = collection.get('cards')
    if not isinstance(cards, list) or not cards:
        return 'sin_cartas'
    pending = collection.get('pendingCards', [])
    if not isinstance(pending, list):
        return 'pendingCards_no_es_lista'
    seen = set()
    for label, rows in (('cards', cards), ('pendingCards', pending)):
        for row in rows:
            if not isinstance(row, dict):
                return label + '_fila_no_objeto'
            rid = row.get('id')
            if not isinstance(rid, str) or not rid:
                return 'id_de_carta_no_texto_en_' + label
            if rid in seen:
                return 'id_de_carta_duplicado_en_' + label
            seen.add(rid)
            if 'n' not in row:
                return 'carta_sin_n_en_' + label
            if not isinstance(row.get('player'), str):
                return 'player_no_texto_en_' + label
    return None


def shard_for(collection):
    """Checklist con direccion por contenido para una coleccion nueva.

    Devuelve (nombre_relativo, texto, entrada_de_indice) o None si
    shard_problem() informa de un motivo de rechazo.
    """
    if shard_problem(collection):
        return None
    cid, cards = collection['id'], collection['cards']
    full = {k: v for k, v in collection.items() if k not in ('public_checklist_file', 'public_checklist_sha256')}
    full['card_count'] = len(cards)
    text = json.dumps(full, ensure_ascii=False, separators=(',', ':'), sort_keys=True)
    digest = hashlib.sha256(text.encode('utf-8')).hexdigest()
    name = f'checklists/{cid}-{digest[:16]}.json'
    entry = {k: collection[k] for k in ENTRY_KEYS if k in collection}
    entry.update(card_count=len(cards), pending_count=len(collection.get('pendingCards') or []),
                 public_checklist_file=name, public_checklist_sha256=digest)
    return name, text, entry


def new_collection_shards(catalog, seed):
    """Colecciones del catalogo ausentes del indice semilla (las existentes no se tocan).

    Devuelve (shards, omitidas) con omitidas = [(id, motivo)].
    """
    known = {c['id'] for c in seed['collections']}
    out, skipped = [], []
    for c in catalog.get('collections', []):
        if c.get('id') in known or not c.get('cards'):
            continue
        reason = shard_problem(c)
        if reason:
            skipped.append((c.get('id'), reason))
        else:
            out.append(shard_for(c))
    return out, skipped


def build_app_index(root, destination, catalog):
    path = root / 'importaciones/app_catalog_index_v125.json'
    if not path.exists():
        return  # Small build/test fixtures may not include the APK snapshot.
    seed = json.loads(path.read_text(encoding='utf-8'))
    overrides_path = root / 'importaciones/checklist_overrides.json'
    overrides = json.loads(overrides_path.read_text(encoding='utf-8')) if overrides_path.exists() else None
    result = app_index(catalog, seed, overrides)
    shards, skipped = new_collection_shards(catalog, seed)
    for cid, reason in skipped:
        print(f'checklist_omitido {cid}: {reason}')
    if shards:
        (destination / 'checklists').mkdir(exist_ok=True)
    for name, text, entry in shards:
        (destination / name).write_text(text, encoding='utf-8')
        result['collections'].append(entry)
    (destination / 'catalog-index.json').write_text(
        json.dumps(result, ensure_ascii=False, separators=(',', ':')) + '\n',
        encoding='utf-8')
