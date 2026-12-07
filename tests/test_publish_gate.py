import contextlib
import copy
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.build_app_index import build_app_index
from scripts.publish_gate import (EXIT_BLOCKED, EXIT_NOT_COMPARED, EXIT_OK, Report, check_catalogs, evaluate, main,
                                  validate_index_and_checklists)

V = {'id': 'gold', 'name': 'Gold', 'type': 'color'}


def card(cid, n=1, parallels=None, **extra):
    c = {'id': cid, 'n': n, 'player': 'Jugador', 'section': 'Base', **extra}
    if parallels is not None:
        c['parallels'] = parallels
    return c


def col(cid, cards, **extra):
    base = {'id': cid, 'name': cid.upper(), 'season': '2026', 'category': 'x', 'cards': cards, 'card_count': len(cards)}
    base.update(extra)
    return base


def catalog(*cols):
    return {'version': 1, 'collections': list(cols)}


def previous():
    return catalog(col('a', [card('a-1', 1, [V]), card('a-2', 2)], pendingCards=[card('a-p', 9)]),
                   col('b', [card('b-1')]), col('vacia-conocida', []))


def check(prev, cand, **kw):
    r = Report()
    check_catalogs(prev, cand, r, **kw)
    return r


def codes(r):
    return sorted(x['code'] for x in r.blocking)


class ValidUpdateTests(unittest.TestCase):
    def test_identical_catalog_passes(self):
        r = check(previous(), previous())
        self.assertEqual((codes(r), r.exit_code), ([], EXIT_OK))

    def test_valid_update_adds_cards_collections_variants(self):
        cand = previous()
        cand['collections'][0]['cards'].append(card('a-3', 3))
        cand['collections'][0]['card_count'] = 3
        cand['collections'][0]['cards'][0]['parallels'].append({'id': 'red', 'name': 'Red', 'type': 'color'})
        cand['collections'].append(col('nueva', [card('n-1')]))
        r = check(previous(), cand)
        self.assertEqual((codes(r), r.exit_code), ([], EXIT_OK))

    def test_known_empty_collections_never_block(self):
        r = check(previous(), previous())
        self.assertEqual(r.existing['empty_collection'], 1)
        self.assertEqual(codes(r), [])

    def test_new_empty_collection_warns_but_does_not_block(self):
        cand = previous()
        cand['collections'].append(col('otra-vacia', []))
        r = check(previous(), cand)
        self.assertEqual(codes(r), [])
        self.assertIn('empty_collection_nuevo', [w['code'] for w in r.warnings])

    def test_existing_soft_defects_are_counted_not_blocked(self):
        prev = previous()
        prev['collections'][1]['card_count'] = 5  # defecto preexistente
        r = check(prev, copy.deepcopy(prev))
        self.assertEqual(codes(r), [])
        self.assertEqual(r.existing['card_count_mismatch'], 1)


class BlockedRegressionTests(unittest.TestCase):
    def blocked(self, mutate, expected, **kw):
        cand = previous()
        mutate(cand)
        r = check(previous(), cand, **kw)
        self.assertIn(expected, codes(r))
        self.assertEqual(r.exit_code, EXIT_BLOCKED)
        return r

    def test_lost_collection(self):
        self.blocked(lambda c: c['collections'].pop(1), 'removed_collections')

    def test_lost_card(self):
        def m(c):
            c['collections'][0]['cards'].pop(1); c['collections'][0]['card_count'] = 1
        self.blocked(m, 'dropped_cards')

    def test_collection_emptied_by_failed_source(self):
        def m(c):
            c['collections'][1]['cards'] = []; c['collections'][1]['card_count'] = 0
        self.blocked(m, 'dropped_cards')

    def test_lost_pending_card(self):
        self.blocked(lambda c: c['collections'][0].update(pendingCards=[]), 'dropped_cards')

    def test_lost_variant(self):
        self.blocked(lambda c: c['collections'][0]['cards'][0].update(parallels=[]), 'dropped_variants')

    def test_renamed_card_without_alias(self):
        def m(c):
            c['collections'][1]['cards'][0]['id'] = 'b-renombrada'
        self.blocked(m, 'dropped_cards')

    def test_broken_alias(self):
        def m(c):
            c['collections'][0]['cardAliases'] = {'a-2': 'no-existe'}
            c['collections'][0]['cards'].pop(1); c['collections'][0]['card_count'] = 1
        r = self.blocked(m, 'bad_aliases')
        self.assertIn('dropped_cards', codes(r))

    def test_hard_integrity_failure_duplicate_card_id(self):
        def m(c):
            c['collections'][0]['cards'].append(card('a-1', 5)); c['collections'][0]['card_count'] = 3
        self.blocked(m, 'duplicate_card_id')

    def test_new_card_count_mismatch_in_new_collection(self):
        def m(c):
            c['collections'].append(col('nueva', [card('n-1')], card_count=7))
        self.blocked(m, 'card_count_mismatch_nuevo')


class IdentityVersusAdmissionTests(unittest.TestCase):
    def rename_with_alias(self, cand):
        a = cand['collections'][0]
        a['cards'][1]['id'] = 'a-2-nuevo'
        a['cardAliases'] = {'a-2': 'a-2-nuevo'}

    def test_alias_rename_keeps_identity_but_app_would_reject(self):
        cand = previous()
        self.rename_with_alias(cand)
        r = check(previous(), cand)
        self.assertEqual(codes(r), [])  # conservación de identidades: correcta
        warn = [w['code'] for w in r.warnings]
        self.assertIn('la_app_rechazaria_la_actualizacion', warn)  # admisión: la app la rechaza
        self.assertIn('renombrados_con_alias_requieren_migracion_de_marcas', warn)  # migración: pendiente
        self.assertEqual(r.exit_code, EXIT_OK)

    def test_admission_can_be_made_blocking(self):
        cand = previous()
        self.rename_with_alias(cand)
        r = check(previous(), cand, block_on_admission=True)
        self.assertEqual(codes(r), ['la_app_rechazaria_la_actualizacion'])


class MissingPreviousTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / 'cand.json').write_text(json.dumps(previous()))

    def test_missing_previous_is_blocked_not_assumed_passed(self):
        r = evaluate(self.root / 'no-existe.json', self.root / 'cand.json', root=self.root)
        self.assertEqual(r.exit_code, EXIT_NOT_COMPARED)
        self.assertIn('No se asume', r.not_compared[0])

    def test_invalid_previous_is_blocked(self):
        for text in ('', '{', '{"collections": []}', '[]'):
            (self.root / 'prev.json').write_text(text)
            self.assertEqual(evaluate(self.root / 'prev.json', self.root / 'cand.json', root=self.root).exit_code, EXIT_NOT_COMPARED, text)

    def test_cli_exit_codes_and_report(self):
        (self.root / 'prev.json').write_text(json.dumps(previous()))
        rep = self.root / 'rep.json'
        base = ['--candidate', str(self.root / 'cand.json'), '--exceptions', str(self.root / 'x.json'), '--report', str(rep),
                '--allow-missing-index']  # entorno mínimo de prueba: sin sitio ni índice
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(['--previous', str(self.root / 'prev.json')] + base), EXIT_OK)
            self.assertEqual(json.loads(rep.read_text())['exit_code'], 0)
            self.assertEqual(main(['--previous', str(self.root / 'falta.json')] + base), EXIT_NOT_COMPARED)
            bad = previous(); bad['collections'].pop(1)
            (self.root / 'cand.json').write_text(json.dumps(bad))
            self.assertEqual(main(['--previous', str(self.root / 'prev.json')] + base), EXIT_BLOCKED)
        self.assertIn('removed_collections', [b['code'] for b in json.loads(rep.read_text())['blocking']])


class ExceptionsTests(unittest.TestCase):
    def test_reviewed_exception_authorizes_only_that_loss(self):
        cand = previous()
        cand['collections'][0]['cards'].pop(1); cand['collections'][0]['card_count'] = 1
        cand['collections'].pop(1)
        r = Report()
        check_catalogs(previous(), cand, r, {'dropped_cards': {'a': ['a-2']}})
        self.assertEqual(codes(r), ['removed_collections'])  # la colección 'b' sigue bloqueando
        self.assertEqual([a['code'] for a in r.authorized], ['dropped_cards'])
        r = Report()
        check_catalogs(previous(), cand, r, {'dropped_cards': {'a': ['a-2']}, 'removed_collections': ['b']})
        self.assertEqual((codes(r), r.exit_code), ([], EXIT_OK))

    def test_alias_errors_cannot_be_excepted(self):
        cand = previous()
        cand['collections'][0]['cardAliases'] = {'a-2': 'nada'}
        r = Report()
        check_catalogs(previous(), cand, r, {'bad_aliases': {'a': ['a-2']}})
        self.assertIn('bad_aliases', codes(r))

    def test_variant_exception_is_exact(self):
        cand = previous()
        cand['collections'][0]['cards'][0]['parallels'] = []
        r = Report()
        check_catalogs(previous(), cand, r, {'dropped_variants': {'a': {'a-1': ['gold']}}})
        self.assertEqual(codes(r), [])


class IndexValidationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / 'importaciones').mkdir()
        self.seed = {'schema_version': 1, 'collections': [
            {'id': 'old', 'name': 'Old', 'cards': [], 'card_count': 3,
             'public_checklist_file': 'checklists/old-0123456789abcdef.json', 'public_checklist_sha256': '0123456789abcdef' * 4}]}
        (self.root / 'importaciones/app_catalog_index_v125.json').write_text(json.dumps(self.seed))
        self.cat = catalog(col('old', [card('o-1')]), col('new-set', [card('n-1'), card('n-2', 2)]))
        self.site = self.root / 'site'; self.site.mkdir()
        build_app_index(self.root, self.site, self.cat)

    def validate(self):
        r = Report()
        validate_index_and_checklists(self.site, r, self.root / 'importaciones/app_catalog_index_v125.json')
        return r

    def index(self):
        return json.loads((self.site / 'catalog-index.json').read_text())

    def write_index(self, data):
        (self.site / 'catalog-index.json').write_text(json.dumps(data))

    def test_valid_index_passes_and_seed_unpublished_is_existing_defect(self):
        r = self.validate()
        self.assertEqual((codes(r), r.exit_code), ([], EXIT_OK))
        self.assertEqual(r.existing['checklists_de_semilla_no_publicados'], 1)

    def test_entry_without_name_blocks(self):
        data = self.index(); del data['collections'][-1]['name']; self.write_index(data)
        self.assertEqual(codes(self.validate()), ['indice_o_checklists_invalidos'])

    def test_tampered_checklist_blocks(self):
        entry = self.index()['collections'][-1]
        path = self.site / entry['public_checklist_file']
        path.write_text(path.read_text().replace('n-1', 'x-1'))
        r = self.validate()
        self.assertIn('hash_no_coincide', json.dumps(r.blocking))

    def test_missing_checklist_of_new_collection_blocks(self):
        entry = self.index()['collections'][-1]
        (self.site / entry['public_checklist_file']).unlink()
        self.assertIn('checklist_no_publicado', json.dumps(self.validate().blocking))

    def test_invalid_reference_blocks(self):
        data = self.index(); data['collections'][-1]['public_checklist_file'] = '../evil.json'; self.write_index(data)
        self.assertIn('referencia_de_checklist_invalida', json.dumps(self.validate().blocking))

    def test_card_count_mismatch_blocks(self):
        data = self.index(); data['collections'][-1]['card_count'] = 99; self.write_index(data)
        self.assertIn('card_count_no_coincide', json.dumps(self.validate().blocking))

    def test_duplicate_or_non_text_ids_block(self):
        data = self.index(); data['collections'].append(copy.deepcopy(data['collections'][0])); self.write_index(data)
        self.assertEqual(codes(self.validate()), ['indice_o_checklists_invalidos'])
        data = self.index(); data['collections'][0]['id'] = 5; self.write_index(data)
        self.assertEqual(codes(self.validate()), ['indice_o_checklists_invalidos'])

    def test_index_losing_seed_entries_blocks(self):
        data = self.index(); data['collections'] = data['collections'][1:]; self.write_index(data)
        self.assertIn('indice_pierde_entradas_de_la_semilla', codes(self.validate()))

    def test_missing_index_blocks_in_production(self):
        (self.site / 'catalog-index.json').unlink()
        r = self.validate()
        self.assertEqual((codes(r), r.exit_code), (['indice_ausente'], EXIT_BLOCKED))

    def test_missing_index_blocks_even_without_seed(self):
        # Antes: sin semilla solo se anotaba «entorno mínimo» y se publicaba sin índice.
        (self.site / 'catalog-index.json').unlink()
        (self.root / 'importaciones/app_catalog_index_v125.json').unlink()
        r = self.validate()
        self.assertEqual((codes(r), r.exit_code), (['indice_ausente'], EXIT_BLOCKED))
        self.assertIn('tampoco hay semilla', r.blocking[0]['detail'])
        r = Report(); validate_index_and_checklists(self.site, r, None)
        self.assertEqual(codes(r), ['indice_ausente'])

    def test_missing_index_only_tolerated_with_explicit_minimal_flag(self):
        (self.site / 'catalog-index.json').unlink()
        r = Report(); validate_index_and_checklists(self.site, r, None, require_index=False)
        self.assertEqual((codes(r), r.exit_code), ([], EXIT_OK))

    def test_validate_site_cli_blocks_when_index_absent_without_seed(self):
        (self.site / 'catalog-index.json').unlink()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(['--validate-site', str(self.site)]), EXIT_BLOCKED)

    def test_index_entry_with_null_cards_or_pendingcards_blocks(self):
        for key in ('cards', 'pendingCards'):
            data = self.index(); data['collections'][-1][key] = None; self.write_index(data)
            r = self.validate()
            self.assertEqual(codes(r), ['indice_o_checklists_invalidos'], key)
            self.assertIn(key + '_null', json.dumps(r.blocking))
            data = self.index(); data['collections'][-1].pop(key, None); self.write_index(data)
        data = self.index(); data['collections'][-1]['cards'] = 'no-lista'; self.write_index(data)
        self.assertIn('cards_no_es_lista', json.dumps(self.validate().blocking))
        data = self.index(); data['collections'][-1].pop('cards', None); data['collections'][-1].pop('pendingCards', None)
        self.write_index(data)  # ausentes (no null) siguen siendo válidos para la app
        self.assertEqual(codes(self.validate()), [])

    def test_empty_or_unreadable_index_blocks(self):
        self.write_index({'collections': []})
        self.assertEqual(codes(self.validate()), ['indice_vacio'])
        (self.site / 'catalog-index.json').write_text('{')
        self.assertEqual(codes(self.validate()), ['indice_ilegible'])


class AppContractTests(unittest.TestCase):
    """cards:null y pendingCards:null en el propio catálogo: la app los rechaza (null != ausente)."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / 'prev.json').write_text(json.dumps(previous()))

    def evaluate(self, cand):
        (self.root / 'cand.json').write_text(json.dumps(cand))
        return evaluate(self.root / 'prev.json', self.root / 'cand.json', root=self.root, allow_missing_index=True)

    def test_cards_null_blocks(self):
        cand = previous(); cand['collections'][1]['cards'] = None
        r = self.evaluate(cand)
        self.assertEqual(r.exit_code, EXIT_BLOCKED)
        self.assertIn('cards_null', codes(r))

    def test_pending_cards_null_blocks(self):
        cand = previous(); cand['collections'][0]['pendingCards'] = None
        r = self.evaluate(cand)
        self.assertEqual(r.exit_code, EXIT_BLOCKED)
        self.assertIn('pendingCards_null', codes(r))

    def test_non_list_blocks_and_absent_is_valid(self):
        cand = previous(); cand['collections'][1]['cards'] = {}
        self.assertIn('cards_no_es_lista', codes(self.evaluate(cand)))
        cand = previous(); cand['collections'][0].pop('pendingCards')  # ausente: no es null (pero pierde una pendiente)
        self.assertNotIn('pendingCards_null', codes(self.evaluate(cand)))

    def test_null_is_blocked_even_if_previous_already_had_it(self):
        prev = previous(); prev['collections'][1]['cards'] = None
        (self.root / 'prev.json').write_text(json.dumps(prev))
        cand = copy.deepcopy(prev)
        self.assertIn('cards_null', codes(self.evaluate(cand)))  # la app no admitiría el catálogo, esté ya publicado o no

    def test_missing_site_in_production_blocks(self):
        (self.root / 'cand.json').write_text(json.dumps(previous()))
        r = evaluate(self.root / 'prev.json', self.root / 'cand.json', root=self.root)  # producción: sin --site
        self.assertEqual((codes(r), r.exit_code), (['indice_no_validado'], EXIT_BLOCKED))


class ArtifactBindingTests(unittest.TestCase):
    """Las guardas identifican el artefacto exacto; el despliegue solo acepta ese artefacto."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name); (self.root / 'importaciones').mkdir()
        self.cat = catalog(col('x', [card('x-1')]), col('y', [card('y-1')]))
        (self.root / 'importaciones/app_catalog_index_v125.json').write_text(json.dumps({'schema_version': 1, 'collections': [
            {'id': 'x', 'name': 'X', 'cards': [], 'card_count': 1}]}))
        (self.root / 'cand.json').write_text(json.dumps(self.cat)); (self.root / 'prev.json').write_text(json.dumps(self.cat))
        self.site = self.root / 'site'; self.site.mkdir()
        build_app_index(self.root, self.site, self.cat); (self.site / 'catalogo.json').write_text(json.dumps(self.cat))

    def digest(self, name):
        import hashlib
        return hashlib.sha256((self.site / name).read_bytes()).hexdigest()

    def validate(self, catalog_hash, index_hash):
        with contextlib.redirect_stdout(io.StringIO()):
            return main(['--validate-site', str(self.site), '--root', str(self.root), '--expect-catalog-sha256', catalog_hash, '--expect-index-sha256', index_hash])

    def test_exact_artifact_is_accepted_and_any_difference_blocks(self):
        good = (self.digest('catalogo.json'), self.digest('catalog-index.json'))
        self.assertEqual(self.validate(*good), EXIT_OK)
        self.assertEqual(self.validate('0' * 64, good[1]), EXIT_BLOCKED)   # catálogo distinto
        self.assertEqual(self.validate(good[0], '0' * 64), EXIT_BLOCKED)   # índice distinto
        (self.site / 'catalogo.json').write_text(json.dumps(catalog(col('x', [card('x-1')]))))  # alterado tras las guardas
        self.assertEqual(self.validate(*good), EXIT_BLOCKED)

    def test_guard_emits_the_hashes_of_the_artifact_it_approved(self):
        out = self.root / 'gh_output'
        with mock.patch.dict('os.environ', {'GITHUB_OUTPUT': str(out)}), contextlib.redirect_stdout(io.StringIO()):
            code = main(['--previous', str(self.root / 'prev.json'), '--candidate', str(self.root / 'cand.json'), '--site', str(self.site), '--root', str(self.root),
                         '--exceptions', str(self.root / 'x.json')])
        self.assertEqual(code, EXIT_OK)
        values = dict(line.split('=', 1) for line in out.read_text().split())
        import hashlib
        self.assertEqual(values['catalog_sha256'], hashlib.sha256((self.root / 'cand.json').read_bytes()).hexdigest())
        self.assertEqual(values['index_sha256'], self.digest('catalog-index.json'))

    def test_guard_emits_nothing_when_blocked(self):
        out = self.root / 'gh_output'
        bad = catalog(col('x', [card('x-1')]))  # pierde la colección y
        (self.root / 'cand.json').write_text(json.dumps(bad))
        with mock.patch.dict('os.environ', {'GITHUB_OUTPUT': str(out)}), contextlib.redirect_stdout(io.StringIO()):
            code = main(['--previous', str(self.root / 'prev.json'), '--candidate', str(self.root / 'cand.json'), '--site', str(self.site), '--root', str(self.root),
                         '--exceptions', str(self.root / 'x.json')])
        self.assertEqual(code, EXIT_BLOCKED); self.assertFalse(out.exists())


class RealCatalogTests(unittest.TestCase):
    def test_current_catalog_against_itself_passes_with_known_defects_as_existing(self):
        path = Path(__file__).resolve().parents[1] / 'catalogo.json'
        r = evaluate(path, path, allow_missing_index=True)
        self.assertEqual((codes(r), r.exit_code), ([], EXIT_OK))
        self.assertGreater(r.existing.get('empty_collection', 0), 0)


if __name__ == '__main__':
    unittest.main()
