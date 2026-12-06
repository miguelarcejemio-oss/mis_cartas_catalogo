import copy
import json
import tempfile
import unittest
from pathlib import Path
from scripts.build_app_index import (app_index, build_app_index, new_collection_shards,
                                     shard_problem, WORLD_CUP)

DELETE = object()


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

    def problem(self, **changes):
        catalog, seed = self.make()
        coll = catalog['collections'][1]
        for k, v in changes.items():
            if v is DELETE:
                coll.pop(k, None)
            else:
                coll[k] = v
        return shard_problem(coll)

    def test_missing_or_blank_name_is_omitted_and_reported(self):
        # La app rechaza el indice completo si una entrada no tiene name (validCatalogCollections).
        for value in (DELETE, '', '   ', None, 5):
            self.assertEqual(self.problem(name=value), 'sin_name', repr(value))
        catalog, seed = self.make()
        del catalog['collections'][1]['name']
        shards, skipped = new_collection_shards(catalog, seed)
        self.assertEqual((shards, skipped), ([], [('new-set', 'sin_name')]))
        out, index = self.run_build(catalog, seed)
        self.assertEqual([c['id'] for c in index['collections']], ['old'])
        self.assertFalse((out / 'checklists').exists())

    def test_every_published_entry_has_a_valid_name(self):
        _, index = self.run_build(*self.make())
        self.assertTrue(all(isinstance(c.get('name'), str) and c['name'] for c in index['collections'][1:]))

    def test_non_text_card_ids_are_omitted(self):
        for bad in (1, None, '', ['a'], {'a': 1}, True):
            cards = [{'id': 'ok', 'n': 1, 'player': 'x'}, {'id': bad, 'n': 2, 'player': 'y'}]
            self.assertEqual(self.problem(cards=cards), 'id_de_carta_no_texto_en_cards', repr(bad))

    def test_pending_cards_validated(self):
        ok = {'id': 'p1', 'n': 3, 'player': 'z'}
        self.assertIsNone(self.problem(pendingCards=[ok]))
        self.assertEqual(self.problem(pendingCards='x'), 'pendingCards_no_es_lista')
        self.assertEqual(self.problem(pendingCards=[5]), 'pendingCards_fila_no_objeto')
        self.assertEqual(self.problem(pendingCards=[{'id': 7, 'n': 1, 'player': 'z'}]), 'id_de_carta_no_texto_en_pendingCards')
        self.assertEqual(self.problem(pendingCards=[{'id': 'p1', 'n': 1}]), 'player_no_texto_en_pendingCards')
        self.assertEqual(self.problem(pendingCards=[{'id': 'p1', 'player': 'z'}]), 'carta_sin_n_en_pendingCards')
        # Duplicado dentro de pendingCards y contra cards (app: un unico Set sobre cards+pendingCards)
        self.assertEqual(self.problem(pendingCards=[ok, dict(ok)]), 'id_de_carta_duplicado_en_pendingCards')
        self.assertEqual(self.problem(pendingCards=[{'id': 'new-1', 'n': 9, 'player': 'z'}]), 'id_de_carta_duplicado_en_pendingCards')

    def test_pending_cards_are_kept_in_shard_and_counted(self):
        cat, seed = self.make()
        cat['collections'][1]['pendingCards'] = [{'id': 'p1', 'n': 3, 'player': 'z'}]
        out, index = self.run_build(cat, seed)
        entry = next(c for c in index['collections'] if c['id'] == 'new-set')
        full = json.loads((out / entry['public_checklist_file']).read_text())
        self.assertEqual((entry['card_count'], entry['pending_count'], len(full['pendingCards'])), (2, 1, 1))

    def test_omitted_collections_are_reported_with_reason(self):
        import io, contextlib
        cat, seed = self.make()
        cat['collections'][1]['cards'][0]['id'] = 5
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.run_build(cat, seed)
        self.assertIn('checklist_omitido new-set: id_de_carta_no_texto_en_cards', buf.getvalue())

    def test_build_is_deterministic(self):
        a = self.run_build(*self.make())[1]
        b = self.run_build(*self.make())[1]
        self.assertEqual(a, b)
