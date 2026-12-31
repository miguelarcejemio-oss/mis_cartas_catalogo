import copy
import json
import unittest
from pathlib import Path

from scripts.catalog_stability import compare

ROOT = Path(__file__).resolve().parents[1]


def cat(*cols):
    return {'collections': [{'id': i, 'cards': [{'id': c} for c in cards], **extra} for i, cards, extra in cols]}


class StabilityTests(unittest.TestCase):
    def test_identical_catalogs_ok(self):
        c = cat(('a', ['a-1', 'a-2'], {}))
        self.assertEqual(compare(c, copy.deepcopy(c)), {})

    def test_added_cards_and_collections_ok(self):
        old = cat(('a', ['a-1'], {}))
        new = cat(('a', ['a-1', 'a-2'], {}), ('b', ['b-1'], {}))
        self.assertEqual(compare(old, new), {})

    def test_removed_collection_detected(self):
        old = cat(('a', ['a-1'], {}), ('b', ['b-1'], {}))
        self.assertEqual(compare(old, cat(('a', ['a-1'], {})))['removed_collections'], ['b'])

    def test_renamed_card_id_without_alias_loses_marks(self):
        old = cat(('a', ['a-91'], {}))
        new = cat(('a', ['a-base-91'], {}))
        self.assertEqual(compare(old, new)['dropped_cards'], {'a': ['a-91']})

    def test_renamed_card_id_with_valid_alias_ok(self):
        old = cat(('a', ['a-91'], {}))
        new = cat(('a', ['a-base-91'], {'cardAliases': {'a-91': 'a-base-91'}}))
        self.assertEqual(compare(old, new), {})

    def test_alias_to_missing_target_rejected(self):
        old = cat(('a', ['a-91'], {}))
        new = cat(('a', ['a-92'], {'cardAliases': {'a-91': 'a-base-91'}}))
        r = compare(old, new)
        self.assertEqual(r['bad_aliases'], {'a': ['a-91']})
        self.assertIn('a', r['dropped_cards'])

    def test_collection_emptied_by_failed_source_detected(self):
        old = cat(('a', ['a-1', 'a-2'], {}))
        self.assertEqual(compare(old, cat(('a', [], {})))['dropped_cards'], {'a': ['a-1', 'a-2']})

    def test_current_catalog_against_itself(self):
        c = json.loads((ROOT / 'catalogo.json').read_text(encoding='utf-8'))
        self.assertEqual(compare(c, c), {})


if __name__ == '__main__':
    unittest.main()
