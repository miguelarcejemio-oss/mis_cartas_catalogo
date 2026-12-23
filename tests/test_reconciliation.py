"""Reconciliación de catalogo.json con los fragmentos del APK 1.27 (20 colecciones + 92 sets Pokémon).

Cubre: conservación de identificadores (cartas, pendientes, variantes), campos de identidad intactos, ausencia de
duplicados, alias T1 NO activos, regresión frente al último catálogo publicado y el actualizador automático.
Solo lectura; no usa red ni datos personales.
"""
import copy
import csv
import gzip
import json
import re
import sys
import unicodedata
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import identity_manifest as im  # noqa: E402
from scripts.catalog_stability import admission_problems_for  # noqa: E402
from scripts.publish_gate import evaluate, EXIT_OK, EXIT_BLOCKED, EXIT_NOT_COMPARED  # noqa: E402
from scripts.reconcile_catalog import TWENTY, TCGDEX_PREFIX, PROTECTED, load_shards, reconcile, dump  # noqa: E402

CATALOG = json.loads((ROOT / 'catalogo.json').read_text(encoding='utf-8'))
BY_ID = {c['id']: c for c in CATALOG['collections']}
SHARDS = load_shards(ROOT)
TCGDEX = sorted(k for k in SHARDS if k.startswith(TCGDEX_PREFIX))
ALL112 = list(TWENTY) + TCGDEX
with gzip.open(ROOT / 'reference' / 'catalogo-v28-publicado.json.gz', 'rt', encoding='utf-8') as fh:
    PUBLISHED = json.load(fh)
PUBLISHED_BY_ID = {c['id']: c for c in PUBLISHED['collections']}
MANIFEST = im.load_manifest(ROOT / 'reference' / 'identity-manifest.json.gz')
PROPOSAL = json.loads((ROOT / 'docs' / 'reconciliacion' / 'aliases_megacracks_2627.json').read_text(encoding='utf-8'))


def norm(text):
    text = unicodedata.normalize('NFD', str(text or '').lower())
    return re.sub(r'\W+', '', ''.join(c for c in text if not unicodedata.combining(c)))


def write_tmp(tmp, name, data):
    path = Path(tmp) / name
    path.write_text(json.dumps(data), encoding='utf-8')
    return path


class ScopeTests(unittest.TestCase):
    def test_there_are_exactly_112_reconciled_collections(self):
        self.assertEqual(len(TWENTY), 20)
        self.assertEqual(len(set(TWENTY)), 20)
        self.assertEqual(len(TCGDEX), 92)
        self.assertEqual(len(ALL112), 112)
        self.assertEqual(len(PUBLISHED['collections']), 1119)
        self.assertEqual(len(CATALOG['collections']), 1119 + 92)

    def test_script_is_idempotent_and_catalog_is_reconciled(self):
        self.assertEqual((ROOT / 'catalogo.json').read_text(encoding='utf-8'), dump(reconcile(PUBLISHED, SHARDS)))
        self.assertEqual(dump(reconcile(CATALOG, SHARDS)), (ROOT / 'catalogo.json').read_text(encoding='utf-8'))

    def test_the_92_were_absent_before_and_the_20_existed(self):
        for cid in TCGDEX:
            self.assertNotIn(cid, PUBLISHED_BY_ID)
        for cid in TWENTY:
            self.assertIn(cid, PUBLISHED_BY_ID)

    def test_original_collection_order_is_preserved_and_new_ones_come_last(self):
        before = [c['id'] for c in PUBLISHED['collections']]
        after = [c['id'] for c in CATALOG['collections']]
        self.assertEqual(after[:len(before)], before)
        self.assertEqual(after[len(before):], TCGDEX)


class PerCollectionTests(unittest.TestCase):
    """Una comprobación por cada una de las 112 colecciones reconciliadas."""

    def test_cards_pending_and_variants_equal_the_apk_shard(self):
        for cid in ALL112:
            with self.subTest(collection=cid):
                shard, entry = SHARDS[cid], BY_ID[cid]
                self.assertEqual(entry['cards'], shard['cards'])
                self.assertEqual(entry.get('pendingCards', []), shard.get('pendingCards', []))
                self.assertEqual(entry['card_count'], len(entry['cards']))

    def test_every_published_identity_is_still_present(self):
        for cid in ALL112:
            with self.subTest(collection=cid):
                ids, variants = im.inventory(BY_ID[cid])
                expected = MANIFEST['collections'][cid]
                self.assertFalse(set(expected['ids']) - ids)
                for card_id, keys in expected['variants'].items():
                    self.assertFalse(set(keys) - variants.get(card_id, set()), card_id)

    def test_no_card_is_duplicated_between_cards_and_pending(self):
        for cid in ALL112:
            with self.subTest(collection=cid):
                entry = BY_ID[cid]
                card_ids = [c['id'] for c in entry['cards']]
                pending_ids = [c['id'] for c in entry.get('pendingCards', [])]
                self.assertEqual(len(card_ids), len(set(card_ids)))
                self.assertEqual(len(pending_ids), len(set(pending_ids)))
                self.assertFalse(set(card_ids) & set(pending_ids))

    def test_old_records_that_look_like_real_cards_are_flagged_as_legacy(self):
        """Un pendiente con la misma identidad (n, jugador) que una carta real solo puede ser un registro antiguo
        marcado como tal: la app no lo cuenta (ChecklistPolicy.legacyRecord) y la lista no se infla."""
        for cid in TWENTY:
            with self.subTest(collection=cid):
                entry = BY_ID[cid]
                real = {(norm(c['n']), norm(c['player'])) for c in entry['cards']}
                for p in entry.get('pendingCards', []):
                    if (norm(p['n']), norm(p['player'])) in real:
                        self.assertTrue(p.get('legacyRecord') or p.get('reviewRetained'), p['id'])

    def test_legacy_placeholder_ids_stay_as_pending_not_as_real_cards(self):
        for cid in TWENTY[:7]:
            with self.subTest(collection=cid):
                entry, published = BY_ID[cid], PUBLISHED_BY_ID[cid]
                pending = {p['id'] for p in entry.get('pendingCards', [])}
                for card in published['cards']:
                    if re.match(r'^Carta\s*\d+$', str(card['player'])) and card['id'] in pending:
                        self.assertNotIn(card['id'], {c['id'] for c in entry['cards']})

    def test_app_would_not_reject_the_update_from_the_apk_shard(self):
        for cid in ALL112:
            with self.subTest(collection=cid):
                self.assertEqual(admission_problems_for(SHARDS[cid], BY_ID[cid]), [])

    def test_collections_have_names_and_unique_card_ids_globally(self):
        seen = {}
        for cid in ALL112:
            self.assertTrue(BY_ID[cid]['name'].strip(), cid)
            for card in BY_ID[cid]['cards']:
                self.assertNotIn(card['id'], seen, (cid, seen.get(card['id'])))
                seen[card['id']] = cid


class IdentityFieldTests(unittest.TestCase):
    def test_protected_fields_of_all_1119_original_collections_are_unchanged(self):
        for cid, old in PUBLISHED_BY_ID.items():
            for key in PROTECTED:
                if key in old:
                    self.assertEqual(BY_ID[cid].get(key), old[key], (cid, key))

    def test_protected_fields_reference_file_matches_the_published_catalog(self):
        ref = json.loads((ROOT / 'reference' / 'protected-fields-v28.json').read_text(encoding='utf-8'))
        for cid, fields in ref.items():
            for key, value in fields.items():
                self.assertEqual(BY_ID[cid].get(key), value, (cid, key))

    def test_the_other_1099_original_collections_are_byte_identical(self):
        for cid, old in PUBLISHED_BY_ID.items():
            if cid not in TWENTY:
                self.assertEqual(BY_ID[cid], old, cid)

    def test_new_pokemon_sets_keep_name_season_category_and_cover_of_the_shard(self):
        for cid in TCGDEX:
            shard, entry = SHARDS[cid], BY_ID[cid]
            for key in ('name', 'season', 'brand', 'category', 'country', 'set_code', 'cover_url', 'released_at'):
                self.assertEqual(entry.get(key), shard.get(key), (cid, key))
            for key in ('public_checklist_file', 'public_checklist_sha256', 'bundled_checklist'):
                self.assertNotIn(key, entry)

    def test_inventory_csv_lists_the_92_sets_with_their_counts(self):
        with open(ROOT / 'docs' / 'reconciliacion' / 'inventario_92_pokemon_tcgdex.csv', encoding='utf-8') as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual([r['id'] for r in rows], TCGDEX)
        self.assertEqual(sum(int(r['cartas']) for r in rows), 11973)
        for r in rows:
            self.assertEqual(int(r['cartas']), len(BY_ID[r['id']]['cards']))

    def test_before_after_counts_csv_matches_the_catalog(self):
        with open(ROOT / 'docs' / 'reconciliacion' / 'recuentos_antes_despues.csv', encoding='utf-8') as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(len(rows), 112)
        self.assertEqual(sum(int(r['total_antes']) for r in rows), 4545)
        self.assertEqual(sum(int(r['total_despues']) for r in rows), 20453)
        for r in rows:
            entry = BY_ID[r['id']]
            self.assertEqual(int(r['cartas_despues']), len(entry['cards']))
            self.assertEqual(int(r['pendientes_despues']), len(entry.get('pendingCards', [])))
            self.assertGreaterEqual(int(r['total_despues']), int(r['total_antes']))


class MegacracksBisTests(unittest.TestCase):
    """92 fichas BIS del APK = 86 del PDF oficial (3.ª ed.) + 6 de la sección «Last Moment» sin respaldo oficial."""

    def test_92_bis_split_into_86_official_and_6_unverified(self):
        cards = BY_ID['panini-megacracks-2526']['cards']
        bis = [c for c in cards if 'BIS' in str(c['n'])]
        self.assertEqual(len(bis), 92)
        self.assertEqual(len([c for c in bis if c['section'] == 'Base']), 86)
        self.assertEqual(sorted(c['n'] for c in bis if c['section'] == 'Last Moment'),
                         sorted(['24 BIS', '85 BIS', '97 BIS', '203 BIS', '277 BIS', '363 BIS']))
        with open(ROOT / 'docs' / 'reconciliacion' / 'megacracks_2526_bis_92_vs_86.csv', encoding='utf-8') as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(len(rows), 92)
        by_id = {c['id']: c for c in cards}
        for row in rows:
            self.assertIn(row['id_fragmento'], by_id)
        self.assertEqual(sum(1 for r in rows if r['coincide'] == 'sí'), 85)
        self.assertEqual([r['jugador_fragmento'] for r in rows if r['coincide'].startswith('NO')], ['Ahien Muñoz'])
        self.assertEqual(sum(1 for r in rows if r['coincide'] == 'sin verificar'), 6)


class AliasProposalTests(unittest.TestCase):
    """Los 121 alias T1 son una PROPUESTA: no están activos; T2 (15) y T3 (286) no se aplican."""

    def test_no_alias_is_active_in_any_reconciled_collection(self):
        for cid in ALL112:
            self.assertFalse(BY_ID[cid].get('cardAliases'), cid)
        for cid in PUBLISHED_BY_ID:
            self.assertEqual(BY_ID[cid].get('cardAliases') or {}, PUBLISHED_BY_ID[cid].get('cardAliases') or {}, cid)

    def test_proposal_is_declared_inactive_and_has_the_expected_tiers(self):
        self.assertEqual(PROPOSAL['status'], 'PROPUESTA NO ACTIVA')
        self.assertEqual(len(PROPOSAL['aliases']), 121)
        self.assertEqual(PROPOSAL['counts'], {'T1': 121, 'T2_revision_manual': 15, 'T3_sin_evidencia': 286})
        self.assertEqual(set(PROPOSAL['aliases']), set(PROPOSAL['evidence']))

    def test_proposal_ids_exist_and_are_injective(self):
        entry = BY_ID['panini-megacracks-2627']
        pending = {p['id'] for p in entry['pendingCards']}
        cards = {c['id'] for c in entry['cards']}
        aliases = PROPOSAL['aliases']
        self.assertTrue(set(aliases) <= pending)
        self.assertTrue(set(aliases.values()) <= cards)
        self.assertEqual(len(set(aliases.values())), len(aliases))
        self.assertFalse(set(aliases) & cards)

    def test_proposal_evidence_matches_number_player_and_section(self):
        entry = BY_ID['panini-megacracks-2627']
        pend = {p['id']: p for p in entry['pendingCards']}
        cards = {c['id']: c for c in entry['cards']}
        for old, new in PROPOSAL['aliases'].items():
            self.assertEqual(norm(pend[old]['n']), norm(cards[new]['n']), old)
            self.assertEqual(norm(pend[old]['player']), norm(cards[new]['player']), old)

    def test_t2_and_t3_ids_are_not_in_the_proposal(self):
        with open(ROOT / 'docs' / 'reconciliacion' / 'alias_T2_para_revision_manual.csv', encoding='utf-8') as fh:
            t2 = [r['id_antiguo'] for r in csv.DictReader(fh)]
        self.assertEqual(len(t2), 15)
        self.assertFalse(set(t2) & set(PROPOSAL['aliases']))
        pending = BY_ID['panini-megacracks-2627']['pendingCards']
        t3 = [p['id'] for p in pending if re.match(r'^Carta\s*\d+$', str(p['player'])) and p['id'] not in PROPOSAL['aliases']]
        self.assertEqual(len(t3), 286)
        self.assertFalse(set(t3) & set(PROPOSAL['aliases']))
        self.assertEqual(len(pending), 121 + 15 + 286)

    def test_activating_the_proposal_would_still_conserve_every_id(self):
        """Simulación en memoria: con los alias activados los ids antiguos siguen en pendingCards."""
        candidate = copy.deepcopy(CATALOG)
        entry = next(c for c in candidate['collections'] if c['id'] == 'panini-megacracks-2627')
        entry['cardAliases'] = dict(PROPOSAL['aliases'])
        self.assertEqual(im.check(MANIFEST, candidate), {})


class RegressionAgainstPublishedTests(unittest.TestCase):
    """Compara cada actualización con el último catálogo publicado (v28) y con los fragmentos de las APK."""

    def gate(self, previous, candidate, tmp, manifest=True):
        prev = write_tmp(tmp, 'prev.json', previous)
        cand = write_tmp(tmp, 'cand.json', candidate)
        return evaluate(prev, cand, site=None, root=tmp, allow_missing_index=True,
                        identity_manifest=ROOT / 'reference' / 'identity-manifest.json.gz' if manifest else None)

    def test_reconciled_catalog_passes_against_the_published_one(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            report = self.gate(PUBLISHED, CATALOG, tmp)
        self.assertEqual(report.blocking, [], report.text())
        self.assertEqual(report.exit_code, EXIT_OK)

    def test_regenerating_the_old_incomplete_lists_is_blocked_even_if_published_is_old(self):
        """Caso del actualizador: lo «publicado» es el v28 incompleto y el candidato vuelve a ser ese v28.
        `compare` no ve pérdidas; el manifiesto (fragmentos de las APK) sí."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            without = self.gate(PUBLISHED, PUBLISHED, tmp, manifest=False)
            with_manifest = self.gate(PUBLISHED, PUBLISHED, tmp, manifest=True)
        self.assertEqual(without.blocking, [])
        codes = [b['code'] for b in with_manifest.blocking]
        self.assertIn('identidades_publicadas_perdidas_removed_collections', codes)
        self.assertIn('identidades_publicadas_perdidas_lost_ids', codes)
        self.assertEqual(with_manifest.exit_code, EXIT_BLOCKED)

    def test_replacing_a_complete_list_by_the_old_one_is_blocked(self):
        import tempfile
        for cid in TWENTY[:8]:
            candidate = copy.deepcopy(CATALOG)
            idx = next(i for i, c in enumerate(candidate['collections']) if c['id'] == cid)
            candidate['collections'][idx] = copy.deepcopy(PUBLISHED_BY_ID[cid])
            with tempfile.TemporaryDirectory() as tmp:
                report = self.gate(CATALOG, candidate, tmp)
            self.assertEqual(report.exit_code, EXIT_BLOCKED, cid)
            self.assertIn('dropped_cards', [b['code'] for b in report.blocking], cid)

    def test_dropping_any_single_published_id_is_detected(self):
        for cid in ('panini-megacracks-2627', 'pokemon-sv-151-2023', 'pokemon-tcgdex-2022swsh', 'panini-adrenalyn-laliga-2021'):
            for field in ('cards', 'pendingCards'):
                if not BY_ID[cid].get(field):
                    continue
                candidate = copy.deepcopy(CATALOG)
                entry = next(c for c in candidate['collections'] if c['id'] == cid)
                lost = entry[field].pop(len(entry[field]) // 2)['id']
                self.assertEqual(im.check(MANIFEST, candidate), {'lost_ids': {cid: [lost]}}, (cid, field))

    def test_dropping_a_variant_is_detected(self):
        cid, card_id = next((cid, k) for cid, v in MANIFEST['collections'].items() for k in v['variants'])
        candidate = copy.deepcopy(CATALOG)
        entry = next(c for c in candidate['collections'] if c['id'] == cid)
        for field in ('cards', 'pendingCards'):
            for card in entry.get(field, []):
                if card['id'] == card_id:
                    card['parallels'] = card['parallels'][:-1]
        problems = im.check(MANIFEST, candidate)
        self.assertIn('lost_variants', problems)
        self.assertIn(card_id, problems['lost_variants'][cid])

    def test_an_alias_does_not_replace_the_old_id(self):
        candidate = copy.deepcopy(CATALOG)
        entry = next(c for c in candidate['collections'] if c['id'] == 'panini-megacracks-2627')
        old, new = next(iter(PROPOSAL['aliases'].items()))
        entry['pendingCards'] = [p for p in entry['pendingCards'] if p['id'] != old]
        entry['cardAliases'] = {old: new}
        self.assertEqual(im.check(MANIFEST, candidate), {'lost_ids': {'panini-megacracks-2627': [old]}})

    def test_removing_a_collection_is_detected(self):
        candidate = copy.deepcopy(CATALOG)
        candidate['collections'] = [c for c in candidate['collections'] if c['id'] != 'pokemon-tcgdex-30th']
        self.assertEqual(im.check(MANIFEST, candidate), {'removed_collections': ['pokemon-tcgdex-30th']})

    def test_unreadable_manifest_is_not_assumed_to_pass(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            prev = write_tmp(tmp, 'prev.json', CATALOG)
            cand = write_tmp(tmp, 'cand.json', CATALOG)
            report = evaluate(prev, cand, site=None, root=tmp, allow_missing_index=True,
                              identity_manifest=Path(tmp) / 'no-existe.json.gz')
        self.assertEqual(report.exit_code, EXIT_NOT_COMPARED)

    def test_manifest_contains_both_catalog_and_shard_identities_and_only_grows(self):
        rebuilt = im.build(PUBLISHED, list(SHARDS.values()))
        self.assertEqual(rebuilt, MANIFEST)
        grown = im.extend(MANIFEST, im.build(CATALOG, list(SHARDS.values())))
        for cid, entry in MANIFEST['collections'].items():
            self.assertTrue(set(entry['ids']) <= set(grown['collections'][cid]['ids']))

    def test_reconcile_script_refuses_to_lose_an_id(self):
        from scripts.reconcile_catalog import reconcile_entry
        entry = copy.deepcopy(PUBLISHED_BY_ID['panini-megacracks-2223'])
        shard = copy.deepcopy(SHARDS['panini-megacracks-2223'])
        shard['pendingCards'] = shard['pendingCards'][1:]
        shard['cards'] = [c for c in shard['cards'] if c['id'] not in {x['id'] for x in entry['cards'][:3]}]
        with self.assertRaises(ValueError):
            reconcile_entry(entry, shard)


class AutomaticUpdaterTests(unittest.TestCase):
    """El actualizador (deploy.yml: enrich_collections, existing_collections, tcg_catalogs) no debe degradar listas."""

    @staticmethod
    def record_from(entry, drop=0):
        from scripts.official_checklists import identifier  # noqa: F401
        cards = [dict(n=c['n'], player=c['player'], team=c.get('team', ''), section=c.get('section', '')) for c in entry['cards']]
        if drop:
            cards = cards[:-drop]
        return {'verification': {'complete': True}, 'cards': cards, 'checklist_url': 'https://example.test/c',
                'source_url': 'https://example.test/s'}

    def test_merge_verified_never_drops_pending_records_or_review_flags(self):
        from scripts.existing_collections import merge_verified
        accepted, rejected = [], []
        for cid in TWENTY[:8]:
            entry = copy.deepcopy(BY_ID[cid])
            try:
                updated = merge_verified(entry, self.record_from(entry))
            except ValueError as exc:  # identificadores ambiguos: la actualización se rechaza, no degrada
                self.assertIn('ambiguous_existing_identifiers', str(exc), cid)
                rejected.append(cid)
                continue
            accepted.append(cid)
            self.assertEqual(updated.get('pendingCards'), entry.get('pendingCards'), cid)
            self.assertEqual(updated.get('reviewRetainedIds'), entry.get('reviewRetainedIds'), cid)
            self.assertEqual(updated.get('cardAliases'), entry.get('cardAliases'), cid)
            self.assertFalse({c['id'] for c in entry['cards']} - {c['id'] for c in updated['cards']}, cid)
        self.assertEqual(len(accepted) + len(rejected), 8)  # cada colección se acepta íntegra o se rechaza
        print('merge_verified aceptadas=%d rechazadas=%d' % (len(accepted), len(rejected)), file=sys.stderr)

    def test_merge_verified_rejects_a_shorter_source(self):
        from scripts.existing_collections import merge_verified
        for cid in TWENTY[:8]:
            entry = copy.deepcopy(BY_ID[cid])
            with self.assertRaises(ValueError, msg=cid):
                merge_verified(entry, self.record_from(entry, drop=3))

    def test_tcg_publish_rejects_a_source_that_removes_cards_and_keeps_pending(self):
        from scripts import tcg_catalogs
        for cid in ('pokemon-sv-151-2023', 'pokemon-tcgdex-30th'):
            catalog = {'collections': [copy.deepcopy(BY_ID[cid])]}
            short = copy.deepcopy(BY_ID[cid])
            short['cards'] = short['cards'][:-2]
            short['source_url'] = 'https://example.test'
            with self.assertRaises(ValueError):
                tcg_catalogs.publish(catalog, short, '2026-12-23')
            self.assertEqual(catalog['collections'][0]['cards'], BY_ID[cid]['cards'])

    def test_deploy_workflow_runs_the_identity_guard_before_commit_and_deploy(self):
        text = (ROOT / '.github' / 'workflows' / 'deploy.yml').read_text(encoding='utf-8')
        self.assertIn('--identity-manifest reference/identity-manifest.json.gz', text)
        guard = text.index('Publication guards')
        self.assertLess(guard, text.index('Commit detected updates'))
        self.assertLess(text.index('Detect catalog updates'), guard)
        self.assertNotIn('continue-on-error: true\n        id: gate', text)

    def test_reconcile_check_is_part_of_the_default_suite(self):
        import subprocess
        result = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'reconcile_catalog.py'), '--check'],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class SimulatedAppUpdateTests(unittest.TestCase):
    def test_every_installed_shard_is_accepted_by_the_modelled_policy(self):
        from scripts.simulate_update import classify
        result = classify(ROOT)
        self.assertEqual(result['rejected'], [])
        self.assertEqual(result['accepted_changed'], [])
        self.assertEqual(len(result['same_identities']), 1141)


if __name__ == '__main__':
    unittest.main()
