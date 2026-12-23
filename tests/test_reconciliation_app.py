"""Reconciliación con la lógica REAL de la app (admisión de listas, migración de marcas y contadores).

Igual que tests/test_catalog_app_logic.py: necesita el código de la app (MISCARTAS_APP_DIR con
checklist-policy.js y app.js) y node; sin ellos se omite y la conservación de marcas NO queda comprobada.
Nunca toca datos personales: las marcas son simuladas (una por cada id y variante).
"""
import copy
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.reconcile_catalog import TWENTY, TCGDEX_PREFIX, load_shards  # noqa: E402

APP_DIR = os.environ.get('MISCARTAS_APP_DIR')
RUNNER = ROOT / 'tests' / 'app_counters_runner.js'
SKIP = 'Falta el código fuente de la app (MISCARTAS_APP_DIR) o node: contadores y marcas NO comprobados'
HAVE_APP = bool(APP_DIR) and (Path(APP_DIR) / 'app.js').exists() and subprocess.run(
    ['node', '--version'], capture_output=True).returncode == 0

CATALOG = json.loads((ROOT / 'catalogo.json').read_text(encoding='utf-8'))
BY_ID = {c['id']: c for c in CATALOG['collections']}
SHARDS = load_shards(ROOT)
ALL112 = list(TWENTY) + sorted(k for k in SHARDS if k.startswith(TCGDEX_PREFIX))
PROPOSAL = json.loads((ROOT / 'docs' / 'reconciliacion' / 'aliases_megacracks_2627.json').read_text(encoding='utf-8'))
MEG = 'panini-megacracks-2627'


def run(payload):
    result = subprocess.run(['node', str(RUNNER), APP_DIR], input=json.dumps(payload), capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stderr[:2000])
    return json.loads(result.stdout)


def every_mark(entry, qty=1):
    state = {}
    for field in ('cards', 'pendingCards'):
        for card in entry.get(field) or []:
            state[f"{entry['id']}_{card['id']}"] = {'qty': qty, 'lastChanged': 1}
            for i, _ in enumerate(card.get('parallels') or []):
                state[f"{entry['id']}_{card['id']}_p_{i}"] = {'qty': 1, 'lastChanged': 1}
    return state


@unittest.skipUnless(HAVE_APP, SKIP)
class AppAdmissionTests(unittest.TestCase):
    def test_app_accepts_replacing_the_stored_apk_list_for_all_112(self):
        pairs = [{'old': SHARDS[cid], 'new': BY_ID[cid]} for cid in ALL112]
        results = run({'op': 'admit', 'pairs': pairs})['results']
        self.assertEqual(len(results), 112)
        for r in results:
            self.assertTrue(r['compatible'], r['id'])
            self.assertTrue(r['canReplace'], r['id'])

    def test_before_the_reconciliation_the_app_rejected_the_20(self):
        """Control negativo: con el catálogo v28 anterior la app rechazaba exactamente las 20 colecciones."""
        import gzip
        with gzip.open(ROOT / 'reference' / 'catalogo-v28-publicado.json.gz', 'rt', encoding='utf-8') as fh:
            published = {c['id']: c for c in json.load(fh)['collections']}
        pairs = [{'old': SHARDS[cid], 'new': published[cid]} for cid in TWENTY]
        results = run({'op': 'admit', 'pairs': pairs})['results']
        self.assertEqual([r['id'] for r in results if not (r['compatible'] and r['canReplace'])], list(TWENTY))


@unittest.skipUnless(HAVE_APP, SKIP)
class MarkConservationTests(unittest.TestCase):
    def test_marks_on_every_id_and_variant_survive_and_statistics_do_not_change(self):
        for cid in ALL112:
            with self.subTest(collection=cid):
                entry = BY_ID[cid]
                state = every_mark(entry, qty=2)
                before = copy.deepcopy(state)
                out = run({'collections': [entry], 'state': state, 'migrate': True,
                           'verified': [{'id': MEG, 'cards': BY_ID[MEG]['cards']}]})
                self.assertEqual(out['state'], before)  # sin alias activos: ninguna marca cambia ni se crea
                self.assertEqual(out['before'], out['after'])  # owned/count idénticos

    def test_counters_equal_the_ones_of_the_stored_apk_list(self):
        for cid in TWENTY:
            with self.subTest(collection=cid):
                state = every_mark(SHARDS[cid])
                old = run({'collections': [SHARDS[cid]], 'state': copy.deepcopy(state),
                           'verified': [{'id': MEG, 'cards': SHARDS[MEG]['cards']}]})['before'][cid]
                new = run({'collections': [BY_ID[cid]], 'state': copy.deepcopy(state),
                           'verified': [{'id': MEG, 'cards': BY_ID[MEG]['cards']}]})['before'][cid]
                self.assertEqual(old, new)


@unittest.skipUnless(HAVE_APP, SKIP)
class FutureAliasActivationTests(unittest.TestCase):
    """Si algún día se activan los 121 alias T1, ni los contadores ni las estadísticas deben cambiar."""

    def with_aliases(self):
        entry = copy.deepcopy(BY_ID[MEG])
        entry['cardAliases'] = dict(PROPOSAL['aliases'])
        return entry

    def run_state(self, state, entry):
        return run({'collections': [entry], 'state': copy.deepcopy(state), 'migrate': True,
                    'verified': [{'id': MEG, 'cards': entry['cards']}]})

    def test_old_marks_only(self):
        state = {f"{MEG}_{p['id']}": {'qty': 1, 'lastChanged': 1} for p in BY_ID[MEG]['pendingCards']}
        plain = self.run_state(state, copy.deepcopy(BY_ID[MEG]))
        aliased = self.run_state(state, self.with_aliases())
        self.assertEqual(plain['before'][MEG], aliased['after'][MEG])  # owned y count no se duplican
        self.assertEqual(aliased['before'][MEG]['owned'], 422)
        for key, value in state.items():
            self.assertEqual(aliased['state'][key]['qty'], value['qty'])  # claves antiguas intactas
        copied = {k for k, v in aliased['state'].items() if v.get('aliasMigrated')}
        targets = {f'{MEG}_{v}' for v in PROPOSAL['aliases'].values()}
        self.assertTrue(targets <= copied)  # los 121 destinos reciben la marca antigua
        # Efecto colateral conocido de la app: las cartas `limited-el-N` (reviewLegacyId = el-N) heredan un aviso de
        # revisión con qty 0 cuando el destino `el-N` ya tiene marca. No cambia ningún contador.
        extra = copied - targets
        self.assertTrue(extra and all(k.split('_', 1)[1].startswith('limited-el-') for k in extra), extra)
        for k in extra:
            self.assertEqual(aliased['state'][k]['qty'], 0)
            self.assertTrue(aliased['state'][k]['needsReview'])

    def test_old_and_new_marks_are_not_summed(self):
        state = {f"{MEG}_{p['id']}": {'qty': 1, 'lastChanged': 1} for p in BY_ID[MEG]['pendingCards']}
        targets = list(PROPOSAL['aliases'].values())[:10]
        for t in targets:
            state[f'{MEG}_{t}'] = {'qty': 3, 'lastChanged': 9}
        plain = self.run_state(state, copy.deepcopy(BY_ID[MEG]))
        aliased = self.run_state(state, self.with_aliases())
        self.assertEqual(plain['after'][MEG], aliased['after'][MEG])
        for t in targets:
            self.assertEqual(aliased['state'][f'{MEG}_{t}']['qty'], 3)  # se conserva la marca nueva, no se suma
            self.assertTrue(aliased['state'][f'{MEG}_{t}']['needsReview'])  # discrepancia 1 vs 3: se avisa

    def test_new_marks_only_are_untouched(self):
        state = {f'{MEG}_{c["id"]}': {'qty': 1, 'lastChanged': 1} for c in BY_ID[MEG]['cards'][:50]}
        plain = self.run_state(state, copy.deepcopy(BY_ID[MEG]))
        aliased = self.run_state(state, self.with_aliases())
        self.assertEqual(aliased['state'], plain['state'])  # los alias no alteran a quien solo marcó ids nuevos
        self.assertEqual(aliased['before'][MEG], aliased['after'][MEG])
        for key, value in state.items():
            self.assertEqual(aliased['state'][key]['qty'], value['qty'])

    def test_aliasing_never_lowers_owned_count(self):
        state = {f"{MEG}_{p['id']}": {'qty': 2, 'lastChanged': 1} for p in BY_ID[MEG]['pendingCards']}
        out = self.run_state(state, self.with_aliases())
        self.assertGreaterEqual(out['after'][MEG]['owned'], out['before'][MEG]['owned'])
        self.assertEqual(out['after'][MEG]['count'], out['before'][MEG]['count'])


if __name__ == '__main__':
    unittest.main()
