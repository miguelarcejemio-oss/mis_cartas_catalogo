"""Informe de integridad del catálogo (solo lectura).

Uso:  python scripts/catalog_integrity.py [catalogo.json] [--strict]

No modifica datos. Sin --strict siempre sale con 0 e informa; con --strict sale
con 1 si hay algún fallo "duro" (los que ya bloquean la publicación) o
cualquier incidencia blanda.
"""
import collections
import json
import sys
from pathlib import Path

HARD = (
    'duplicate_collection_id',
    'duplicate_card_id',
    'duplicate_global_card_id',
    'empty_card_id',
    'complete_but_empty',
)
SOFT = (
    'section_case_duplicate_number',  # mismo nº repetido en secciones que solo difieren en mayúsculas
    'card_count_mismatch',
    'card_count_not_int',
    'mixed_number_types',
    'null_number',
    'missing_season',
    'missing_category',
    'duplicate_name_season',
    'empty_collection',
)
CODES = HARD + SOFT


def _cards(collection):
    cards = collection.get('cards')
    return cards if isinstance(cards, list) else []


def analyze(catalog):
    """Devuelve {código: [identificadores]} (listas ordenadas, solo códigos con casos)."""
    issues = collections.defaultdict(list)
    cols = catalog.get('collections', [])
    ids = collections.Counter(c.get('id') for c in cols)
    issues['duplicate_collection_id'] = sorted(str(i) for i, n in ids.items() if n > 1)
    global_ids = collections.defaultdict(set)
    names = collections.defaultdict(list)
    for c in cols:
        cid = c.get('id')
        cards = _cards(c)
        if not cards:
            issues['empty_collection'].append(cid)
            if (c.get('verification') or {}).get('complete'):
                issues['complete_but_empty'].append(cid)
        local = collections.Counter()
        for card in cards:
            card_id = card.get('id')
            if card_id in (None, ''):
                issues['empty_card_id'].append(cid)
                continue
            local[card_id] += 1
            global_ids[card_id].add(cid)
        if any(n > 1 for n in local.values()):
            issues['duplicate_card_id'].append(cid)
        declared = c.get('card_count')
        if cards and declared is not None:
            if not isinstance(declared, int) or isinstance(declared, bool):
                issues['card_count_not_int'].append(cid)
            elif declared != len(cards):
                issues['card_count_mismatch'].append(cid)
        elif cards and declared is None:
            pass
        nums = [card.get('n') for card in cards]
        if any(n is None for n in nums):
            issues['null_number'].append(cid)
        kinds = {type(n).__name__ for n in nums if n is not None}
        if len(kinds) > 1:
            issues['mixed_number_types'].append(cid)
        # Mismo número en secciones que solo difieren en mayúsculas/espacios: duplicado probable
        by_num = collections.defaultdict(set)
        for card in cards:
            if card.get('n') is not None:
                by_num[str(card['n'])].add(str(card.get('section', '')))
        for sections in by_num.values():
            norm = {s.strip().casefold() for s in sections}
            if len(sections) > len(norm):
                issues['section_case_duplicate_number'].append(cid)
                break
        if not c.get('season'):
            issues['missing_season'].append(cid)
        if not c.get('category'):
            issues['missing_category'].append(cid)
        names[(str(c.get('name', '')).strip().casefold(), str(c.get('season', '')))].append(cid)
    issues['duplicate_global_card_id'] = sorted(i for i, owners in global_ids.items() if len(owners) > 1)
    issues['duplicate_name_season'] = sorted(f'{n}|{s}' for (n, s), v in names.items() if n and len(v) > 1)
    return {k: v for k, v in issues.items() if v}


def main(argv):
    strict = '--strict' in argv
    args = [a for a in argv if not a.startswith('--')]
    path = Path(args[0]) if args else Path(__file__).resolve().parents[1] / 'catalogo.json'
    issues = analyze(json.loads(path.read_text(encoding='utf-8')))
    for code in CODES:
        found = issues.get(code, [])
        tag = 'DURO' if code in HARD else 'blando'
        print(f'{code:32s} {tag:6s} {len(found):5d}  {", ".join(map(str, found[:3]))}')
    hard = any(issues.get(c) for c in HARD)
    return 1 if strict and (hard or issues) else (1 if hard else 0)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
