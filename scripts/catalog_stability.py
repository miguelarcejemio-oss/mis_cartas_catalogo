"""Conservación de identidades, variantes y marcas entre versiones del catálogo (solo lectura).

Las marcas del usuario se guardan por `coleccion_carta` (y `coleccion_carta_p_<i>` para
variantes). Hay TRES preguntas distintas y este módulo no las mezcla:

1. Integridad del catálogo: `compare(anterior, nuevo)`. ¿Se perdió alguna colección,
   identidad de carta o variante? Un ID retirado es aceptable en el catálogo si la
   colección declara `cardAliases: {id_antiguo: id_nuevo}` y el destino existe.
2. Admisión por la app: `admission_problems(anterior, nuevo)`. Modelo en Python de
   `ChecklistPolicy.compatible()` + `canReplaceChecklist()` (app.js / checklist-policy.js,
   APK 1.25). La app NO consulta `cardAliases` al admitir: un renombrado con alias es
   válido para el catálogo pero la actualización se rechaza ("Actualización pendiente").
   Es un modelo; la lógica real solo se ejecuta en tests/test_catalog_app_logic.py si se
   dispone del código de la app (variable MISCARTAS_APP_DIR).
3. Migración efectiva de marcas: la hace `migrateChecklistState()` de la app, no este
   módulo. `renamed_with_alias()` solo lista qué renombrados la necesitan.

Uso:  python scripts/catalog_stability.py anterior.json nuevo.json [--strict-admission]
Sale con 1 si hay pérdidas de integridad (o rechazos de admisión con --strict-admission).
"""
import json
import re
import sys
from pathlib import Path

PROVISIONAL = re.compile(r'^(?:Carta\s+\d+|Pendiente de verificar)$', re.I)


def _index(catalog):
    return {c.get('id'): c for c in catalog.get('collections', [])}


def _rows(collection, key):
    rows = collection.get(key)
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def _variant_present(variant, parallels):
    """Misma regla que ChecklistPolicy.compatible(): por id si ambos lo tienen, si no nombre+tipo."""
    for p in parallels:
        if variant.get('id') and p.get('id'):
            if p['id'] == variant['id']:
                return True
        elif p.get('name') == variant.get('name') and (p.get('type') or '') == (variant.get('type') or ''):
            return True
    return False


def lost_variants(old_card, new_card):
    """Variantes (parallels) de la carta antigua que no están en la nueva (ids o 'nombre|tipo')."""
    if new_card is None:
        new_parallels = []
    else:
        new_parallels = [p for p in (new_card.get('parallels') or []) if isinstance(p, dict)]
    return [v.get('id') or f"{v.get('name')}|{v.get('type') or ''}"
            for v in (old_card.get('parallels') or []) if isinstance(v, dict) and not _variant_present(v, new_parallels)]


def compare(old, new):
    """Integridad del catálogo (aceptando `cardAliases` válidos).

    Devuelve {'removed_collections': [...], 'dropped_cards': {col: [ids]},
    'bad_aliases': {col: [ids]}, 'dropped_variants': {col: {id_carta: [variantes]}}}
    solo con las claves que tengan casos. Para una carta con alias, las variantes se
    comparan contra la carta de destino.
    """
    problems = {'removed_collections': [], 'dropped_cards': {}, 'bad_aliases': {}, 'dropped_variants': {}}
    new_idx = _index(new)
    for cid, oc in _index(old).items():
        nc = new_idx.get(cid)
        if nc is None:
            problems['removed_collections'].append(cid)
            continue
        old_cards = _rows(oc, 'cards') + _rows(oc, 'pendingCards')
        new_cards = {c.get('id'): c for c in _rows(nc, 'cards') + _rows(nc, 'pendingCards')}
        aliases = nc.get('cardAliases') or {}
        bad = sorted(k for k, v in aliases.items() if v not in new_cards)
        if bad:
            problems['bad_aliases'][cid] = bad
        dropped, variants = [], {}
        for card in old_cards:
            oid = card.get('id')
            target = new_cards.get(oid) or new_cards.get(aliases.get(oid))
            if target is None:
                dropped.append(oid)
                continue
            lost = lost_variants(card, target)
            if lost:
                variants[oid] = lost
        if dropped:
            problems['dropped_cards'][cid] = sorted(dropped)
        if variants:
            problems['dropped_variants'][cid] = variants
    return {k: v for k, v in problems.items() if v}


def renamed_with_alias(old, new):
    """{col: {id_antiguo: id_nuevo}} de IDs que solo se conservan por `cardAliases`.

    Son válidos para el catálogo pero necesitan migrateChecklistState() en la app para
    conservar las marcas (y la app rechaza la actualización, ver admission_problems).
    """
    out = {}
    new_idx = _index(new)
    for cid, oc in _index(old).items():
        nc = new_idx.get(cid)
        if nc is None:
            continue
        ids = {c.get('id') for c in _rows(nc, 'cards') + _rows(nc, 'pendingCards')}
        aliases = nc.get('cardAliases') or {}
        moved = {c.get('id'): aliases[c.get('id')] for c in _rows(oc, 'cards') + _rows(oc, 'pendingCards')
                 if c.get('id') not in ids and aliases.get(c.get('id')) in ids}
        if moved:
            out[cid] = moved
    return out


def _provisional(card):
    return card.get('verificationPending') is True or bool(PROVISIONAL.match(str(card.get('player') or '').strip()))


def _retained(new, card):
    p = next((x for x in _rows(new, 'pendingCards') if x.get('id') == card.get('id')), None)
    return (p is not None and str(p.get('n')) == str(card.get('n')) and p.get('player') == card.get('player')
            and (_provisional(card) or (card.get('id') in (new.get('reviewRetainedIds') or []) and p.get('reviewRetained') is True)))


def _version_key(v):
    return [int(t) if t.isdigit() else t for t in re.split(r'(\d+)', str(v))]


def admission_problems_for(old, new):
    """Motivos por los que la app rechazaría sustituir `old` por `new` (modelo de compatible())."""
    reasons = []
    main = {c.get('id') for c in _rows(new, 'cards')}
    allrows = {c.get('id'): c for c in _rows(new, 'pendingCards') + _rows(new, 'cards')}
    for card in _rows(old, 'cards'):
        if card.get('id') not in main and not _retained(new, card):
            reasons.append(('id_perdido', card.get('id')))
    for pending in _rows(old, 'pendingCards'):
        # compatible() exige que TODA carta antigua, también las pendientes, siga en cards o pendingCards.
        if pending.get('id') not in allrows:
            reasons.append(('pendiente_perdida', pending.get('id')))
    for card in _rows(old, 'cards') + _rows(old, 'pendingCards'):
        target = allrows.get(card.get('id'))
        if target is not None:
            for v in lost_variants(card, target):
                reasons.append(('variante_perdida', f"{card.get('id')}:{v}"))
    ov, nv = old.get('checklistVersion'), new.get('checklistVersion')
    if ov and nv and _version_key(nv) < _version_key(ov):
        reasons.append(('checklistVersion_menor', f'{ov}>{nv}'))
    return reasons


def admission_problems(old, new):
    """{col: [(motivo, detalle)]} de colecciones cuya actualización rechazaría la app (sin usar alias)."""
    new_idx = _index(new)
    out = {}
    for cid, oc in _index(old).items():
        nc = new_idx.get(cid)
        if nc is None:
            continue
        reasons = admission_problems_for(oc, nc)
        if reasons:
            out[cid] = reasons
    return out


def main(argv):
    flags = {a for a in argv if a.startswith('--')}
    paths = [a for a in argv if not a.startswith('--')]
    if len(paths) != 2:
        print(__doc__)
        return 2
    old, new = (json.loads(Path(p).read_text(encoding='utf-8')) for p in paths)
    integrity = compare(old, new)
    for key, value in integrity.items():
        print('INTEGRIDAD', key, len(value), list(value)[:5] if isinstance(value, dict) else value[:5])
    moved = renamed_with_alias(old, new)
    if moved:
        print('MIGRACION_NECESARIA renombrados con alias', sum(map(len, moved.values())), list(moved)[:5])
    admission = admission_problems(old, new)
    if admission:
        print('ADMISION rechazada por la app en', len(admission), 'colecciones', list(admission)[:5])
    return 1 if integrity or ('--strict-admission' in flags and admission) else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
