"""Disponibilidad publicada de todo lo que referencia catalog-index.json.

Las APK 1.25/1.27 piden catalog-index.json y, para cada edición con
public_checklist_file, el fragmento <base>/<public_checklist_file>. Si el sitio
no lo publica, la app cae al archivo empaquetado y nunca recibe actualizaciones.
Esta prueba construye el sitio y exige que cada referencia exista, coincida con
su SHA-256 y describa la misma edición. No cambia identificadores ni cartas.
"""
import hashlib
import json
import re
import tempfile
import unittest
from pathlib import Path

from scripts.build_site import build

ROOT = Path(__file__).resolve().parents[1]
NAME = re.compile(r'^checklists/[a-z0-9_-]+-([a-f0-9]{16})\.json$')


class SiteAvailabilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.site = build(ROOT, Path(cls.tmp.name) / 'site')
        cls.index = json.loads((cls.site / 'catalog-index.json').read_text(encoding='utf-8'))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def entries(self):
        return [c for c in self.index['collections'] if c.get('public_checklist_file')]

    def test_index_ids_unique(self):
        ids = [c['id'] for c in self.index['collections']]
        self.assertEqual(len(ids), len(set(ids)))

    def test_every_referenced_checklist_is_published(self):
        missing = [c['public_checklist_file'] for c in self.entries()
                   if not (self.site / c['public_checklist_file']).is_file()]
        self.assertEqual(missing, [], f'{len(missing)} fragmentos referenciados no se publican; primeros: {missing[:3]}')

    def test_referenced_checklists_match_hash_name_and_edition(self):
        bad = []
        for c in self.entries():
            rel = c['public_checklist_file']
            m = NAME.match(rel)
            path = self.site / rel
            if not m or not path.is_file():
                bad.append((c['id'], 'ruta o archivo no válido'))
                continue
            data = path.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            if digest != c.get('public_checklist_sha256') or m.group(1) != digest[:16]:
                bad.append((c['id'], 'sha256'))
                continue
            full = json.loads(data.decode('utf-8'))
            ids = [x.get('id') for x in full.get('cards', [])]
            if full.get('id') != c['id'] or len(ids) != int(c.get('card_count') or 0) or len(ids) != len(set(ids)):
                bad.append((c['id'], 'edición, número de cartas o identificadores'))
        self.assertEqual(bad, [], f'{len(bad)} incoherencias; primeras: {bad[:3]}')

    def test_referenced_files_live_under_published_checklists_directory(self):
        # Los fragmentos sobrantes (ediciones antiguas) no rompen nada y no se borran aquí;
        # solo se comprueba que ninguno de los referenciados falte en checklists/
        published = {p.name for p in (self.site / 'checklists').glob('*.json')} if (self.site / 'checklists').is_dir() else set()
        referenced = {c['public_checklist_file'].split('/')[1] for c in self.entries()}
        self.assertTrue(referenced <= published)


if __name__ == '__main__':
    unittest.main()


class DeployRetryDoesNotHideDefinitiveFailureTests(unittest.TestCase):
    """El reintento de Pages solo cubre el fallo transitorio; un fallo definitivo debe poner la ejecución en rojo."""

    @classmethod
    def setUpClass(cls):
        try:
            import yaml
        except ImportError:  # pragma: no cover
            raise unittest.SkipTest('PyYAML no instalado')
        wf = yaml.safe_load((ROOT / '.github/workflows/deploy.yml').read_text(encoding='utf-8'))
        cls.job = wf['jobs']['deploy']
        cls.steps = cls.job['steps']

    def idx(self, step_id):
        return next(i for i, s in enumerate(self.steps) if s.get('id') == step_id)

    def test_only_the_first_pages_deploy_may_continue_on_error(self):
        flagged = [s for s in self.steps if s.get('continue-on-error')]
        self.assertEqual([s['id'] for s in flagged], ['deployment'])
        self.assertTrue(all('deploy-pages' in s['uses'] for s in flagged))

    def test_retry_runs_only_after_a_failure_of_the_first_attempt_and_cannot_be_skipped_silently(self):
        retry = self.steps[self.idx('deployment_retry')]
        self.assertEqual(retry['if'], "steps.deployment.outcome == 'failure'")
        self.assertNotIn('continue-on-error', retry)
        self.assertTrue(retry['uses'].startswith('actions/deploy-pages@'))
        self.assertGreater(self.idx('deployment_retry'), self.idx('deployment'))

    def test_exactly_one_retry_and_it_is_the_last_step(self):
        deploys = [s for s in self.steps if str(s.get('uses', '')).startswith('actions/deploy-pages@')]
        self.assertEqual(len(deploys), 2)
        self.assertIs(self.steps[-1], deploys[-1])

    def test_environment_url_falls_back_to_the_retry_output(self):
        url = self.job['environment']['url']
        self.assertIn('steps.deployment.outputs.page_url', url)
        self.assertIn('steps.deployment_retry.outputs.page_url', url)
