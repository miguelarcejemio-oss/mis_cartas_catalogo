"""Conservación de identidades y publicación completa del sitio construido (sin red, sin datos personales).

1. Los 1.205 identificadores del índice semilla (APK 1.25/1.27) siguen en catalog-index.json y los nuevos se añaden.
2. Cada fragmento publicado tiene ruta, nombre con hash, tamaño y estructura válidos, sin duplicados.
3. Simulación de actualización: ninguna colección aceptada pierde claves de marcas (cartas ni variantes);
   las que perderían alguna son rechazadas por la política de la app (se conserva la lista guardada).
"""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scripts.build_site import build
from scripts.simulate_update import classify, mark_keys

ROOT = Path(__file__).resolve().parents[1]
SEED = json.loads((ROOT / 'importaciones/app_catalog_index_v125.json').read_text(encoding='utf-8'))


class BuiltSiteConservationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.site = build(ROOT, Path(cls.tmp.name) / 'site')
        cls.index = json.loads((cls.site / 'catalog-index.json').read_text(encoding='utf-8'))
        cls.catalog = json.loads((ROOT / 'catalogo.json').read_text(encoding='utf-8'))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_all_seed_identifiers_are_preserved_and_new_ones_added(self):
        built = [c['id'] for c in self.index['collections']]
        self.assertEqual(len(built), len(set(built)))
        seed = [c['id'] for c in SEED['collections']]
        self.assertEqual(len(seed), 1205)
        self.assertEqual([i for i in seed if i not in set(built)], [])
        # el orden relativo de lo ya conocido no cambia (la app no depende de él, pero así se audita)
        self.assertEqual([i for i in built if i in set(seed)], seed)

    def test_every_catalog_collection_is_in_the_index(self):
        built = {c['id'] for c in self.index['collections']}
        self.assertEqual([c['id'] for c in self.catalog['collections'] if c['id'] not in built], [])

    def test_seed_entries_keep_their_hash_except_inline_editions(self):
        built = {c['id']: c for c in self.index['collections']}
        changed = [c['id'] for c in SEED['collections']
                   if c.get('public_checklist_sha256') != built[c['id']].get('public_checklist_sha256')]
        approved = json.loads((ROOT / 'importaciones' / 'checklist_overrides.json').read_text(encoding='utf-8'))['overrides']
        # Solo cambian las ediciones en línea y las correcciones de texto aprobadas (nuevo hash, mismos ids).
        self.assertEqual(sorted(changed), sorted(['panini-dragon-ball-daima-tcg', 'panini-fifa-wc-2026-adrenalyn', *approved]))
        self.assertEqual(sorted(approved), ['panini-megacracks-2021', 'panini-megacracks-2526'])

    def test_each_fragment_has_valid_structure_size_and_no_duplicates(self):
        names, problems = [], []
        for c in self.index['collections']:
            rel = c.get('public_checklist_file')
            if not rel:
                continue
            path = self.site / rel
            data = path.read_bytes()
            names.append(path.name)
            full = json.loads(data.decode('utf-8'))
            cards = full.get('cards')
            pending = full.get('pendingCards') or []
            # Hay colecciones publicadas solo con pendingCards (la app las admite: cards o pendingCards no vacíos).
            ok = (0 < len(data) < 5_000_000 and isinstance(cards, list) and isinstance(pending, list) and (cards or pending)
                  and isinstance(full.get('name'), str) and full['name'].strip()
                  and all(isinstance(x.get('id'), str) and x['id'] and 'n' in x and isinstance(x.get('player'), str)
                          for x in cards + pending))
            ids = [x['id'] for x in cards] if isinstance(cards, list) else []
            pend = [x.get('id') for x in pending]
            if not ok or len(ids + pend) != len(set(ids + pend)) or hashlib.sha256(data).hexdigest() != c['public_checklist_sha256']:
                problems.append(c['id'])
        self.assertEqual(problems, [])
        self.assertEqual(len(names), len(set(names)))
        self.assertGreaterEqual(len(names), 1147)

    def test_published_fragments_are_exactly_the_ones_in_the_repository_plus_generated_new_ones(self):
        repo = {p.name for p in (ROOT / 'checklists').glob('*.json')}
        site = {p.name for p in (self.site / 'checklists').glob('*.json')}
        self.assertTrue(repo <= site)
        for name in repo:  # copiados byte a byte
            self.assertEqual((ROOT / 'checklists' / name).read_bytes(), (self.site / 'checklists' / name).read_bytes())


class UpdateSimulationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = classify(ROOT)

    def test_no_accepted_update_loses_a_mark_key(self):
        self.assertEqual([x for x in self.result['accepted_changed'] if x[1]], [])

    def test_every_published_fragment_was_classified(self):
        total = sum(len(v) for v in self.result.values())
        self.assertEqual(total, len(list((ROOT / 'checklists').glob('*.json'))))

    def test_rejected_updates_are_exactly_those_that_would_lose_identities(self):
        # Rechazar conserva la lista guardada y las marcas; solo se pierde el aviso de actualización.
        for cid, problems, lost in self.result['rejected']:
            self.assertTrue(problems, cid)

    def test_mark_keys_cover_cards_pending_and_variants(self):
        c = {'id': 'x', 'cards': [{'id': 'a', 'parallels': [{}, {}]}], 'pendingCards': [{'id': 'p'}]}
        self.assertEqual(mark_keys(c), {'x_a', 'x_a_p_0', 'x_a_p_1', 'x_p'})


if __name__ == '__main__':
    unittest.main()
