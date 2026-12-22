import json
import unittest
from pathlib import Path

from scripts.build_site import build
from scripts.catalog_integrity import HARD, analyze, identity_losses

ROOT = Path(__file__).resolve().parents[1]


def col(cid, cards, **extra):
    base = {'id': cid, 'name': cid, 'season': '2026', 'category': 'x', 'cards': cards, 'card_count': len(cards)}
    base.update(extra)
    return base


def card(cid, n=1, section='Base'):
    return {'id': cid, 'n': n, 'section': section, 'player': 'p'}


class SyntheticDefectTests(unittest.TestCase):
    """Cada defecto auditado se reproduce con un catálogo mínimo."""

    def test_clean_catalog_has_no_issues(self):
        self.assertEqual(analyze({'collections': [col('a', [card('a-1', 1), card('a-2', 2)])]}), {})

    def test_duplicate_collection_id(self):
        r = analyze({'collections': [col('a', [card('a-1')]), col('a', [card('b-1')])]})
        self.assertEqual(r['duplicate_collection_id'], ['a'])

    def test_duplicate_card_id_in_collection(self):
        r = analyze({'collections': [col('a', [card('x', 1), card('x', 2)])]})
        self.assertEqual(r['duplicate_card_id'], ['a'])

    def test_duplicate_card_id_across_collections(self):
        r = analyze({'collections': [col('a', [card('x')]), col('b', [card('x')])]})
        self.assertEqual(r['duplicate_global_card_id'], ['x'])

    def test_empty_card_id(self):
        r = analyze({'collections': [col('a', [card('', 1)])]})
        self.assertEqual(r['empty_card_id'], ['a'])

    def test_section_case_duplicates_like_flagship(self):
        cards = [card('f-91', 91, 'BASE'), card('f-base-91', 91, 'Base')]
        r = analyze({'collections': [col('f', cards)]})
        self.assertEqual(r['section_case_duplicate_number'], ['f'])

    def test_same_number_in_different_sections_is_not_flagged(self):
        cards = [card('f-1', 1, 'Base'), card('f-i-1', 1, 'Insert')]
        self.assertNotIn('section_case_duplicate_number', analyze({'collections': [col('f', cards)]}))

    def test_card_count_problems(self):
        c1 = col('a', [card('a-1')], card_count=5)
        c2 = col('b', [card('b-1')], card_count='1')
        r = analyze({'collections': [c1, c2]})
        self.assertEqual(r['card_count_mismatch'], ['a'])
        self.assertEqual(r['card_count_not_int'], ['b'])

    def test_mixed_and_null_numbers(self):
        r = analyze({'collections': [col('a', [card('a-1', 1), card('a-2', '2')]), col('b', [card('b-1', None)])]})
        self.assertEqual(r['mixed_number_types'], ['a'])
        self.assertEqual(r['null_number'], ['b'])

    def test_empty_and_complete_but_empty(self):
        r = analyze({'collections': [col('a', [], verification={'complete': True})]})
        self.assertEqual(r['empty_collection'], ['a'])
        self.assertEqual(r['complete_but_empty'], ['a'])

    def test_duplicate_name_and_season(self):
        c1 = col('a', [card('a-1')], name='Mismo Nombre')
        c2 = col('b', [card('b-1')], name='mismo nombre')
        self.assertEqual(analyze({'collections': [c1, c2]})['duplicate_name_season'], ['mismo nombre|2026'])

    def test_build_rejects_hard_failures(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'catalogo.json').write_text(json.dumps({'collections': [col('a', [card('x')]), col('b', [card('x')])]}))
            for name in ('index.html', 'servidor.config.json', 'manifest.json'):
                (root / name).write_text('{}')
            (root / 'portadas').mkdir()
            with self.assertRaisesRegex(ValueError, 'duplicate'):
                build(root)


class CurrentCatalogTests(unittest.TestCase):
    """Sobre el catálogo real: fallos duros prohibidos y defectos conocidos que no pueden empeorar.

    Los defectos blandos conocidos (ver informe de auditoría) NO se corrigen aquí porque
    cambiar IDs de cartas exige una migración comprobada; esto solo impide que se extiendan.
    """

    @classmethod
    def setUpClass(cls):
        cls.catalog = json.loads((ROOT / 'catalogo.json').read_text(encoding='utf-8'))
        cls.issues = analyze(cls.catalog)

    def test_no_hard_failures(self):
        for code in HARD:
            self.assertEqual(self.issues.get(code, []), [], code)

    def test_case_duplicate_numbers_confined_to_known_collections(self):
        known = {'topps-flagship-pl-2627'}
        unexpected = set(self.issues.get('section_case_duplicate_number', [])) - known
        self.assertEqual(unexpected, set(), 'nueva colección con secciones duplicadas por mayúsculas')

    def test_flagship_known_duplicates_do_not_grow(self):
        c = next((x for x in self.catalog['collections'] if x['id'] == 'topps-flagship-pl-2627'), None)
        if c is None:
            self.skipTest('colección ausente')
        by = {}
        for x in c['cards']:
            by.setdefault(str(x['n']), set()).add(x['section'])
        dup = sum(1 for s in by.values() if len(s) > len({v.casefold() for v in s}))
        self.assertLessEqual(dup, 209)

    def test_flagship_identities_and_variants_are_conserved(self):
        """Sustituye al antiguo 'al menos 962 cartas'.

        Cada identidad (y sus variantes) de Flagship en v28 debe seguir existiendo o
        resolverse por `cardAliases` a una carta existente. Permite una futura
        deduplicación con migración; detecta pérdidas. No valida la migración de marcas
        ni la admisión por la app (ver PR de estabilidad).
        """
        baseline = json.loads((ROOT / 'tests/fixtures/flagship_identities.json').read_text(encoding='utf-8'))
        c = next((x for x in self.catalog['collections'] if x['id'] == baseline['collection']), None)
        self.assertIsNotNone(c, 'colección Flagship retirada')
        self.assertEqual(identity_losses(baseline['cards'], c), {})


class IdentityLossTests(unittest.TestCase):
    BASE = {'a-1': ['gold'], 'a-2': []}

    def coll(self, cards, **extra):
        return {'id': 'a', 'cards': [dict(c) for c in cards], **extra}

    def test_unchanged_and_additions_pass(self):
        cards = [{'id': 'a-1', 'parallels': [{'id': 'gold'}]}, {'id': 'a-2'}, {'id': 'a-3'}]
        self.assertEqual(identity_losses(self.BASE, self.coll(cards)), {})

    def test_removed_card_is_detected(self):
        r = identity_losses(self.BASE, self.coll([{'id': 'a-1', 'parallels': [{'id': 'gold'}]}]))
        self.assertEqual(r, {'lost': ['a-2']})

    def test_dedup_with_valid_alias_is_allowed(self):
        cards = [{'id': 'a-1', 'parallels': [{'id': 'gold'}]}, {'id': 'a-base-2'}]
        self.assertEqual(identity_losses(self.BASE, self.coll(cards, cardAliases={'a-2': 'a-base-2'})), {})

    def test_alias_to_missing_or_chained_target_is_reported(self):
        cards = [{'id': 'a-1', 'parallels': [{'id': 'gold'}]}]
        r = identity_losses(self.BASE, self.coll(cards, cardAliases={'a-2': 'nope'}))
        self.assertEqual(r, {'lost': ['a-2'], 'bad_aliases': ['a-2']})
        r = identity_losses({'x': []}, self.coll([{'id': 'z'}], cardAliases={'x': 'y', 'y': 'z'}))
        self.assertIn('bad_aliases', r)

    def test_lost_variant_is_detected_by_id_or_name_type(self):
        cards = [{'id': 'a-1', 'parallels': []}, {'id': 'a-2'}]
        self.assertEqual(identity_losses(self.BASE, self.coll(cards)), {'lost_variants': {'a-1': ['gold']}})
        base = {'a-1': ['Gold|color']}
        ok = [{'id': 'a-1', 'parallels': [{'name': 'Gold', 'type': 'color'}]}]
        self.assertEqual(identity_losses(base, self.coll(ok)), {})


if __name__ == '__main__':
    unittest.main()
