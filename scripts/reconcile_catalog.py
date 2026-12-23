"""Reconcilia catalogo.json con los fragmentos de checklist publicados (checklists/, extraídos del APK 1.27).

Por qué existe: catalogo.json quedó por detrás de los fragmentos que ya usan las APK instaladas. En 20
colecciones tenía listas más cortas (o vacías) y 92 sets Pokémon `pokemon-tcgdex-*` no estaban. Una
actualización generada desde catalogo.json era rechazada por la app (ChecklistPolicy.compatible) para
no perder marcas. Este script SUBE catalogo.json al nivel de los fragmentos; nunca baja ni quita nada.

Reglas (todas verificadas por tests/test_reconciliation.py):
  * Ningún identificador de colección, carta, variante o registro pendiente desaparece.
  * cards y pendingCards de cada colección son los del fragmento publicado (ids, `n`, variantes).
    Los ids antiguos de catalogo.json que el fragmento conserva como pendientes siguen existiendo; no se
    duplican como cartas reales.
  * Campos de identidad visibles de las 20 colecciones existentes NO cambian: id, name, season, brand,
    category, country, cover, official_url, source. Solo se rellenan campos que faltaban y se actualizan
    los campos derivados del recuento (card_count, expected_note, status 'catalog-only' -> estado del
    fragmento, checklist_status).
  * Las 92 colecciones nuevas se añaden al final, con el contenido del fragmento, sin las claves
    `public_checklist_*` ni `bundled_checklist` (el índice semilla ya las aporta; mismo criterio que las
    1.049 colecciones que ya estaban en ambos sitios).
  * `cardAliases` no se toca: los 121 alias T1 son una propuesta (docs/reconciliacion/) y NO se activan.

Uso:  python scripts/reconcile_catalog.py            # reescribe catalogo.json (idempotente)
      python scripts/reconcile_catalog.py --check    # sale con 1 si catalogo.json no está reconciliado
"""
import argparse
import copy
import json
import sys
from pathlib import Path

try:
    from .identity_manifest import inventory
except ImportError:  # ejecución directa
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from scripts.identity_manifest import inventory

ROOT = Path(__file__).resolve().parents[1]

# Campos de identidad que nunca se sobrescriben en colecciones ya existentes.
PROTECTED = ('id', 'name', 'season', 'brand', 'category', 'country', 'cover', 'official_url', 'source')
# Campos derivados del contenido de la lista: se toman del fragmento.
DERIVED = ('cards', 'pendingCards', 'card_count', 'expected_note', 'checklist_status', 'checklistVersion')
# Claves de fragmento que no pertenecen a una entrada de catalogo.json.
NOT_IN_CATALOG = ('public_checklist_file', 'public_checklist_sha256', 'bundled_checklist', '_checklistStored')
# Colecciones cuya ficha del catálogo estaba incompleta (informe de auditoría 2026-12-23).
TWENTY = (
    'panini-adrenalyn-laliga-2021', 'panini-megacracks-2021', 'panini-megacracks-2122',
    'panini-megacracks-2223', 'panini-megacracks-2324', 'panini-megacracks-2425',
    'panini-megacracks-2526', 'panini-megacracks-2627',
    'pokemon-mega-evolution-2025', 'pokemon-mega-evolution-perfect-balance-2026',
    'pokemon-mega-evolution-pitch-black-2026', 'pokemon-sv-151-2023', 'pokemon-sv-black-bolt-2025',
    'pokemon-sv-destined-rivals-2025', 'pokemon-sv-journey-together-2025',
    'pokemon-sv-obsidian-flames-2023', 'pokemon-sv-paldean-fates-2024', 'pokemon-sv-prismatic-2025',
    'pokemon-sv-temporal-forces-2024', 'pokemon-sv-white-flare-2025',
)
TCGDEX_PREFIX = 'pokemon-tcgdex-'


def load_shards(root=ROOT):
    shards = {}
    for path in sorted((root / 'checklists').glob('*.json')):
        shard = json.loads(path.read_text(encoding='utf-8'))
        if shard['id'] in shards:
            raise ValueError('fragmento_duplicado:' + shard['id'])
        shards[shard['id']] = shard
    return shards


def reconcile_entry(entry, shard):
    """Colección existente + fragmento -> colección reconciliada (sin mutar las entradas)."""
    out = copy.deepcopy(entry)
    for key, value in shard.items():
        if key in NOT_IN_CATALOG or key in PROTECTED:
            continue
        if key in DERIVED or key not in out:
            out[key] = copy.deepcopy(value)
    # 'catalog-only' ya no es cierto cuando hay lista; cualquier otro estado se conserva.
    if entry.get('status') == 'catalog-only' and shard.get('status'):
        out['status'] = shard['status']
    out['card_count'] = len(out['cards'])
    # Invariante: reconciliar solo añade. Si el fragmento no contuviera algún id o variante del catálogo, se
    # aborta en lugar de perderlo (las marcas del usuario dependen de esos ids).
    old_ids, old_variants = inventory(entry)
    new_ids, new_variants = inventory(out)
    if old_ids - new_ids:
        raise ValueError('reconciliar_perderia_ids:%s:%s' % (entry['id'], sorted(old_ids - new_ids)[:5]))
    for card_id, keys in old_variants.items():
        if keys - new_variants.get(card_id, set()):
            raise ValueError('reconciliar_perderia_variantes:%s:%s' % (entry['id'], card_id))
    return out


def new_entry(shard):
    out = {k: copy.deepcopy(v) for k, v in shard.items() if k not in NOT_IN_CATALOG}
    out['card_count'] = len(out['cards'])
    return out


def reconcile(catalog, shards):
    result = copy.deepcopy(catalog)
    by_id = {c['id']: i for i, c in enumerate(result['collections'])}
    for cid in TWENTY:
        if cid not in by_id or cid not in shards:
            raise ValueError('falta_coleccion_o_fragmento:' + cid)
        result['collections'][by_id[cid]] = reconcile_entry(result['collections'][by_id[cid]], shards[cid])
    for cid in sorted(k for k in shards if k.startswith(TCGDEX_PREFIX)):
        if cid in by_id:
            continue  # idempotente: ya incorporada
        result['collections'].append(new_entry(shards[cid]))
    return result


def dump(catalog):
    return json.dumps(catalog, ensure_ascii=False, indent=2) + '\n'


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--root', type=Path, default=ROOT)
    args = parser.parse_args(argv)
    path = args.root / 'catalogo.json'
    catalog = json.loads(path.read_text(encoding='utf-8'))
    text = dump(reconcile(catalog, load_shards(args.root)))
    if args.check:
        if path.read_text(encoding='utf-8') != text:
            print('catalogo.json NO está reconciliado con los fragmentos publicados')
            return 1
        print('catalogo.json reconciliado')
        return 0
    path.write_text(text, encoding='utf-8')
    print('catalogo.json reconciliado:', len(json.loads(text)['collections']), 'colecciones')
    return 0


if __name__ == '__main__':
    sys.exit(main())
