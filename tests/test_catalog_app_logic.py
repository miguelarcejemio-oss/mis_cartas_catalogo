"""Contrasta el modelo en Python con la lógica REAL de la app y prueba la migración de marcas.

Requiere el código de la app (checklist-policy.js y app.js). No está en este repositorio:
defina MISCARTAS_APP_DIR con el directorio que los contiene. Sin él, estas pruebas se
OMITEN y la migración efectiva de marcas queda SIN COMPROBAR (bloqueo documentado en la PR).
La prueba contra la 1.25 extraída de la APK no sustituye al proyecto fuente ni a Android.
"""
import copy
import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

from scripts.catalog_stability import admission_problems_for, compare, renamed_with_alias

APP_DIR = os.environ.get('MISCARTAS_APP_DIR')
RUNNER = Path(__file__).with_name('app_logic_runner.js')
AVAILABLE = bool(APP_DIR) and shutil.which('node') is not None and (Path(APP_DIR or '.') / 'checklist-policy.js').exists() and (Path(APP_DIR or '.') / 'app.js').exists()
SKIP = 'Falta el código fuente de la app (MISCARTAS_APP_DIR) o node: migración de marcas NO comprobada'


def run(payload):
    r = subprocess.run(['node', str(RUNNER), APP_DIR], input=json.dumps(payload), capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


def col(cards, **extra):
    return {'id': 'c', 'name': 'C', 'cards': cards, **extra}


def card(cid, parallels=None, n=1, **extra):
    c = {'id': cid, 'n': n, 'player': 'Jugador', **extra}
    if parallels is not None:
        c['parallels'] = parallels
    return c


V_GOLD = {'id': 'gold', 'name': 'Gold', 'type': 'color'}
V_RED = {'id': 'red', 'name': 'Red', 'type': 'color'}


class ThreeLevelsModelTests(unittest.TestCase):
    """Integridad del catálogo ≠ admisión por la app ≠ migración de marcas (modelo, sin app)."""

    def cats(self, old_col, new_col):
        return {'collections': [old_col]}, {'collections': [new_col]}

    def test_renamed_with_alias_passes_catalog_but_not_app_admission(self):
        old, new = self.cats(col([card('a-91')]), col([card('a-base-91')], cardAliases={'a-91': 'a-base-91'}))
        self.assertEqual(compare(old, new), {})  # nivel 1: catálogo íntegro
        self.assertEqual(renamed_with_alias(old, new), {'c': {'a-91': 'a-base-91'}})  # necesita migración (nivel 3)
        self.assertEqual(admission_problems_for(old['collections'][0], new['collections'][0]), [('id_perdido', 'a-91')])  # nivel 2

    def test_lost_variant_detected_at_both_levels(self):
        old, new = self.cats(col([card('a', [V_GOLD, V_RED])]), col([card('a', [V_GOLD])]))
        self.assertEqual(compare(old, new), {'dropped_variants': {'c': {'a': ['red']}}})
        self.assertEqual(admission_problems_for(old['collections'][0], new['collections'][0]), [('variante_perdida', 'a:red')])

    def test_lost_variant_on_aliased_card_detected(self):
        old, new = self.cats(col([card('a', [V_GOLD, V_RED])]), col([card('b', [V_GOLD])], cardAliases={'a': 'b'}))
        self.assertEqual(compare(old, new), {'dropped_variants': {'c': {'a': ['red']}}})

    def test_variants_without_id_match_by_name_and_type(self):
        gold = {'name': 'Gold', 'type': 'color'}
        old, new = self.cats(col([card('a', [gold])]), col([card('a', [{'name': 'Gold', 'type': 'color'}])]))
        self.assertEqual(compare(old, new), {})
        old, new = self.cats(col([card('a', [gold])]), col([card('a', [{'name': 'Gold', 'type': 'foil'}])]))
        self.assertIn('dropped_variants', compare(old, new))

    def test_added_variants_are_fine(self):
        old, new = self.cats(col([card('a', [V_GOLD])]), col([card('a', [V_GOLD, V_RED])]))
        self.assertEqual((compare(old, new), admission_problems_for(old['collections'][0], new['collections'][0])), ({}, []))

    def test_pending_card_with_variants_is_tracked(self):
        old, new = self.cats(col([], pendingCards=[card('p', [V_GOLD])]), col([], pendingCards=[card('p', [])]))
        self.assertEqual(compare(old, new), {'dropped_variants': {'c': {'p': ['gold']}}})

    def test_checklist_version_downgrade_rejected_by_admission_only(self):
        old, new = self.cats(col([card('a')], checklistVersion='2'), col([card('a')], checklistVersion='1'))
        self.assertEqual(compare(old, new), {})
        self.assertEqual(admission_problems_for(old['collections'][0], new['collections'][0]), [('checklistVersion_menor', '2>1')])

    def test_pending_card_removed_while_main_card_remains(self):
        old = col([card('a')], pendingCards=[card('p', n=7)])
        new = col([card('a')], pendingCards=[])
        self.assertEqual(admission_problems_for(old, new), [('pendiente_perdida', 'p')])
        # Integridad del catálogo: también es una pérdida (nivel 1, distinto del 2).
        self.assertEqual(compare({'collections': [old]}, {'collections': [new]}), {'dropped_cards': {'c': ['p']}})
        # Sigue admitida si la carta pendiente pasa a cards.
        self.assertEqual(admission_problems_for(old, col([card('a'), card('p', n=7)])), [])

    def test_provisional_card_may_move_to_pending(self):
        prov = card('a', player='Carta 12')
        new = col([], pendingCards=[dict(prov)])
        self.assertEqual(admission_problems_for(col([prov]), new), [])
        self.assertEqual(admission_problems_for(col([card('a')]), new), [('id_perdido', 'a')])


@unittest.skipUnless(AVAILABLE, SKIP)
class RealAppLogicTests(unittest.TestCase):
    """Ejecuta ChecklistPolicy/canReplaceChecklist/migrateChecklistState reales (APK, no Android)."""

    SCENARIOS = {
        'identico': (col([card('a', [V_GOLD])]), col([card('a', [V_GOLD])])),
        'renombrado_con_alias': (col([card('a')]), col([card('b')], cardAliases={'a': 'b'})),
        'variante_perdida': (col([card('a', [V_GOLD, V_RED])]), col([card('a', [V_GOLD])])),
        'variante_anadida': (col([card('a', [V_GOLD])]), col([card('a', [V_GOLD, V_RED])])),
        'carta_anadida': (col([card('a')]), col([card('a'), card('z')])),
        'carta_perdida': (col([card('a'), card('z')]), col([card('a')])),
        'provisional_a_pendiente': (col([card('a', player='Carta 3')]), col([], pendingCards=[card('a', player='Carta 3')])),
        'pendiente_retirada_con_main_valida': (col([card('a')], pendingCards=[card('p', n=7)]), col([card('a')], pendingCards=[])),
        'pendiente_pasa_a_cards': (col([card('a')], pendingCards=[card('p', n=7)]), col([card('a'), card('p', n=7)])),
        'pendiente_retirada_con_variantes': (col([card('a')], pendingCards=[card('p', [V_GOLD], n=7)]), col([card('a')], pendingCards=[card('p', n=7)])),
        'no_provisional_a_pendiente': (col([card('a')]), col([], pendingCards=[card('a')])),
    }

    def test_python_model_agrees_with_real_compatible(self):
        for name, (old, new) in self.SCENARIOS.items():
            real = run({'op': 'compatible', 'old': old, 'new': new})['result']
            model = not admission_problems_for(old, new)
            self.assertEqual(model, real, name)

    def test_real_app_rejects_alias_rename_and_lost_variant(self):
        # Reproduce lo que Codex halló en 1.27, ahora con la lógica de 1.25 extraída.
        for name in ('renombrado_con_alias', 'variante_perdida', 'pendiente_retirada_con_main_valida'):
            old, new = self.SCENARIOS[name]
            self.assertFalse(run({'op': 'compatible', 'old': old, 'new': new})['result'], name)
            self.assertFalse(run({'op': 'canReplace', 'old': old, 'new': new})['result'], name)

    def test_real_migration_moves_marks_to_alias_target_including_variants(self):
        old = col([card('a', [V_GOLD, V_RED])])
        new = col([card('b', [V_GOLD, V_RED])], cardAliases={'a': 'b'})
        state = {'c_a': {'qty': 2}, 'c_a_p_0': {'qty': 1}, 'c_a_p_1': {'qty': 3}}
        out = run({'op': 'migrate', 'collections': [new], 'state': state})['state']
        self.assertEqual(out['c_b']['qty'], 2)
        self.assertEqual((out['c_b_p_0']['qty'], out['c_b_p_1']['qty']), (1, 3))
        self.assertTrue(out['c_b']['aliasMigrated'])
        self.assertEqual(out['c_a']['qty'], 2)  # no se borra el origen

    def test_real_migration_does_not_move_marks_of_variants_missing_in_target(self):
        new = col([card('b', [V_GOLD])], cardAliases={'a': 'b'})
        state = {'c_a': {'qty': 1}, 'c_a_p_0': {'qty': 1}, 'c_a_p_1': {'qty': 4}}
        out = run({'op': 'migrate', 'collections': [new], 'state': state})['state']
        self.assertIn('c_b_p_0', out)
        self.assertNotIn('c_b_p_1', out)  # la marca de la variante perdida no llega al destino
        self.assertEqual(out['c_a_p_1']['qty'], 4)  # sigue en el origen, no se pierde del almacén

    def test_real_migration_keeps_existing_target_mark(self):
        new = col([card('b')], cardAliases={'a': 'b'})
        out = run({'op': 'migrate', 'collections': [new], 'state': {'c_a': {'qty': 1}, 'c_b': {'qty': 5}}})['state']
        self.assertEqual(out['c_b']['qty'], 5)
        self.assertTrue(out['c_b']['needsReview'])


if __name__ == '__main__':
    unittest.main()
