import copy
import json
import tempfile
import unittest
from pathlib import Path
from scripts.build_app_index import app_index, build_app_index, WORLD_CUP


class AppIndexTests(unittest.TestCase):
    def setUp(self):
        self.seed = {'collections': [
            {'id': WORLD_CUP, 'cards': [], 'card_count': 1,
             'public_checklist_file': 'checklists/old.json', 'bundled_checklist': True},
            {'id': 'other', 'cards': [], 'card_count': 20,
             'public_checklist_file': 'checklists/other.json'}]}
        self.catalog = {'collections': [{'id': WORLD_CUP,
            'cards': [{'id': 'stable-1', 'n': 1, 'player': 'Messi'},
                      {'id': 'stable-U01', 'n': 'U01', 'player': 'Tagliafico', 'section': 'UPGRADE'}]}]}

    def test_inline_update_preserves_other_catalogue_references(self):
        original = copy.deepcopy(self.seed)
        result = app_index(self.catalog, self.seed)
        self.assertEqual(result['collections'][1], original['collections'][1])
        fresh = result['collections'][0]
        self.assertEqual(fresh['card_count'], 2)
        self.assertEqual(fresh['cards'][0]['id'], 'stable-1')
        self.assertNotIn('public_checklist_file', fresh)
        self.assertNotIn('bundled_checklist', fresh)
        self.assertEqual(self.seed, original)
        self.assertEqual(app_index(self.catalog, result), result)

    def test_shrink_or_duplicate_ids_block_publication(self):
        self.seed['collections'][0]['card_count'] = 3
        with self.assertRaises(ValueError):
            app_index(self.catalog, self.seed)
        self.seed['collections'][0]['card_count'] = 1
        self.catalog['collections'][0]['cards'][1]['id'] = 'stable-1'
        with self.assertRaises(ValueError):
            app_index(self.catalog, self.seed)

    def test_build_emits_actual_apk_endpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'importaciones').mkdir()
            (root / 'importaciones/app_catalog_index_v125.json').write_text(json.dumps(self.seed))
            out = root / 'site'
            out.mkdir()
            build_app_index(root, out, self.catalog)
            result = json.loads((out / 'catalog-index.json').read_text())
            self.assertEqual(result['collections'][0]['cards'][1]['n'], 'U01')


class NewCollectionShardTests(unittest.TestCase):
    """Colecciones del catalogo ausentes del indice no llegaban nunca a la app."""

    def make(self, cards=None, cid='new-set'):
        cards = cards if cards is not None else [{'id': 'new-1', 'n': 1, 'player': 'A'},
                                                 {'id': 'new-2', 'n': 2, 'player': 'B'}]
        seed = {'schema_version': 1, 'collections': [{'id': 'old', 'cards': [], 'card_count': 3,
                'public_checklist_file': 'checklists/old-0123456789abcdef.json'}]}
        catalog = {'collections': [{'id': 'old', 'cards': [{'id': 'old-1', 'n': 1, 'player': 'x'}]},
                                   {'id': cid, 'name': 'Nueva', 'cards': cards}]}
        return catalog, seed

    def run_build(self, catalog, seed):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        root = Path(tmp.name); (root / 'importaciones').mkdir()
        (root / 'importaciones/app_catalog_index_v125.json').write_text(json.dumps(seed))
        out = root / 'site'; out.mkdir()
        build_app_index(root, out, catalog)
        return out, json.loads((out / 'catalog-index.json').read_text())

    def test_new_collection_is_published_with_pinned_shard(self):
        import hashlib, re
        out, index = self.run_build(*self.make())
        entry = next(c for c in index['collections'] if c['id'] == 'new-set')
        self.assertRegex(entry['public_checklist_file'], r'^checklists/[a-z0-9_-]+-[a-f0-9]{16}\.json$')
        data = (out / entry['public_checklist_file']).read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(), entry['public_checklist_sha256'])
        self.assertTrue(entry['public_checklist_file'].endswith(entry['public_checklist_sha256'][:16] + '.json'))
        full = json.loads(data)
        self.assertEqual((full['id'], len(full['cards']), entry['card_count']), ('new-set', 2, 2))

    def test_existing_seed_entries_are_untouched(self):
        catalog, seed = self.make()
        before = copy.deepcopy(seed['collections'][0])
        _, index = self.run_build(catalog, seed)
        self.assertEqual(index['collections'][0], before)

    def test_invalid_collections_are_not_published(self):
        for cards, cid in (([{'id': 'a', 'n': 1, 'player': 'x'}, {'id': 'a', 'n': 2, 'player': 'y'}], 'dup'),
                           ([{'id': 'a', 'n': 1}], 'noplayer'),
                           ([{'id': 'a', 'n': 1, 'player': 'x'}], 'Bad ID!')):
            out, index = self.run_build(*self.make(cards, cid))
            self.assertNotIn(cid, [c['id'] for c in index['collections']], cid)

    def test_build_is_deterministic(self):
        a = self.run_build(*self.make())[1]
        b = self.run_build(*self.make())[1]
        self.assertEqual(a, b)
