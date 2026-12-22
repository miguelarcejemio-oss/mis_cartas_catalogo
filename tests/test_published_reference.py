"""Referencia de lo publicado (último despliegue exitoso verificado) y vinculación del despliegue al artefacto exacto.
Sin red ni GitHub: la API y la lectura de lo publicado se inyectan; los commits son de un repositorio git temporal."""
import contextlib
import hashlib
import io
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import published_reference as pr
from scripts.build_site import build

ROOT = Path(__file__).resolve().parents[1]
REPO = 'Owner/mis_cartas_catalogo'


def cat(tag):
    return json.dumps({'version': tag, 'collections': [{'id': 'a', 'name': 'A', 'cards': [{'id': 'a-1', 'n': 1, 'player': 'P'}]}]},
                      sort_keys=True).encode()


class Repo:
    """Historial git temporal: C1 (publicado antes), C2 (commit del bot que SÍ se desplegó), C3 (confirmado, no desplegado)."""
    def __init__(self, test):
        self.tmp = tempfile.TemporaryDirectory(); test.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.git('init', '-q', '-b', 'main'); self.git('config', 'user.email', 't@t'); self.git('config', 'user.name', 't')
        self.shas = {}

    def git(self, *a):
        return subprocess.run(['git', *a], cwd=self.dir, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, name, tag):
        (self.dir / 'catalogo.json').write_bytes(cat(tag)); self.git('add', '.'); self.git('commit', '-q', '-m', name)
        self.shas[name] = self.git('rev-parse', 'HEAD'); return self.shas[name]


def api(deployments, statuses):
    def get(path):
        if '/statuses' in path:
            return statuses[int(re.search(r'/deployments/(\d+)/', path).group(1))]
        return deployments
    return get


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        self.r = Repo(self)
        self.c1, self.c2, self.c3 = self.r.commit('c1', 'v1'), self.r.commit('c2', 'v2'), self.r.commit('c3', 'v3')
        self.git = pr.Git(str(self.r.dir))

    def find(self, deployments, statuses, live, **kw):
        return pr.find_reference(REPO, api(deployments, statuses), self.git, live if callable(live) else (lambda url: live), **kw)

    def dep(self, i, sha): return {'id': i, 'sha': sha, 'created_at': '2026-12-07T08:13:57Z'}

    def test_reference_is_the_deployed_commit_not_head_nor_the_recorded_sha(self):
        # El despliegue registra c1 (commit con el que arrancó el job) pero publicó el contenido de c2; c3 está confirmado y NO desplegado.
        info, blob = self.find([self.dep(1, self.c1)], {1: [{'state': 'success'}]}, cat('v2'))
        self.assertEqual(info['reference_commit'], self.c2)
        self.assertNotEqual(info['reference_commit'], self.r.shas['c3'])  # no es HEAD
        self.assertNotEqual(info['reference_commit'], info['deployment_sha'])
        self.assertEqual(blob, cat('v2'))
        self.assertEqual(info['published_catalog_sha256'], hashlib.sha256(cat('v2')).hexdigest())

    def test_published_equal_to_head_is_verified_as_head(self):
        info, _ = self.find([self.dep(1, self.c2)], {1: [{'state': 'success'}]}, cat('v3'))
        self.assertEqual(info['reference_commit'], self.c3)

    def test_recorded_commit_itself_can_be_the_reference(self):
        info, _ = self.find([self.dep(1, self.c1)], {1: [{'state': 'success'}]}, cat('v1'))
        self.assertEqual(info['reference_commit'], self.c1)

    def test_skips_failed_and_in_progress_deployments_to_the_last_successful(self):
        deployments = [self.dep(3, self.c3), self.dep(2, self.c2), self.dep(1, self.c1)]
        statuses = {3: [{'state': 'failure'}, {'state': 'in_progress'}],      # estado actual: fallo
                    2: [{'state': 'in_progress'}, {'state': 'queued'}],        # aún sin terminar
                    1: [{'state': 'success'}, {'state': 'in_progress'}]}       # el más reciente es success
        info, _ = self.find(deployments, statuses, cat('v1'))
        self.assertEqual((info['deployment_id'], info['reference_commit']), (1, self.c1))

    def test_a_success_that_was_later_superseded_by_failure_is_not_used(self):
        with self.assertRaises(pr.ReferenceUnavailable) as e:
            self.find([self.dep(1, self.c1)], {1: [{'state': 'failure'}, {'state': 'success'}]}, cat('v1'))
        self.assertIn('terminó con éxito', str(e.exception))

    def unavailable(self, *a, **kw):
        with self.assertRaises(pr.ReferenceUnavailable) as e:
            self.find(*a, **kw)
        return str(e.exception)

    def test_no_deployments_is_unavailable(self):
        self.assertIn('no tiene despliegues', self.unavailable([], {}, cat('v3')))

    def test_api_error_is_unavailable_not_head(self):
        def boom(path): raise OSError('HTTP 403')
        with self.assertRaises(pr.ReferenceUnavailable) as e:
            pr.find_reference(REPO, boom, self.git, lambda u: cat('v3'))
        self.assertIn('no se pudo consultar', str(e.exception))

    def test_deployed_sha_missing_from_history_is_unavailable(self):  # p. ej. checkout superficial
        self.assertIn('fetch-depth', self.unavailable([self.dep(1, 'a' * 40)], {1: [{'state': 'success'}]}, cat('v3')))

    def test_deployed_sha_not_ancestor_of_head_is_unavailable(self):
        self.r.git('checkout', '-q', '-b', 'otra', self.c1); other = self.r.commit('otra', 'vX')
        self.r.git('checkout', '-q', 'main')
        self.assertIn('no es ancestro', self.unavailable([self.dep(1, other)], {1: [{'state': 'success'}]}, cat('v3')))

    def test_live_content_matching_no_commit_is_unavailable_never_head(self):
        msg = self.unavailable([self.dep(1, self.c1)], {1: [{'state': 'success'}]}, cat('v-desconocida'))
        self.assertIn('no se asume equivalencia con HEAD', msg)

    def test_live_unreachable_or_invalid_is_unavailable(self):
        def down(url): raise OSError('timeout')
        self.assertIn('no se pudo leer lo publicado', self.unavailable([self.dep(1, self.c1)], {1: [{'state': 'success'}]}, down))
        for bad in (b'', b'{', b'{"collections": []}', b'[]'):
            self.assertIn('no es un catálogo válido', self.unavailable([self.dep(1, self.c1)], {1: [{'state': 'success'}]}, bad))

    def test_too_many_commits_to_verify_is_unavailable(self):
        with mock.patch.object(pr, 'MAX_COMMITS', 1):
            self.assertIn('demasiados', self.unavailable([self.dep(1, self.c1)], {1: [{'state': 'success'}]}, cat('v3')))

    def test_pages_url_is_derived_and_restricted(self):
        self.assertEqual(pr.pages_catalog_url(REPO), 'https://owner.github.io/mis_cartas_catalogo/catalogo.json')
        with self.assertRaises(pr.ReferenceUnavailable):
            pr.pages_catalog_url('sin-barra')
        with self.assertRaises(pr.ReferenceUnavailable):
            pr.live_fetch('http://evil.example/catalogo.json')


class CliTests(unittest.TestCase):
    def setUp(self):
        self.r = Repo(self)
        self.c1, self.c2 = self.r.commit('c1', 'v1'), self.r.commit('c2', 'v2')
        self.out, self.info = self.r.dir / 'publicado.json', self.r.dir / 'ref.json'

    def run_cli(self, live, deployments=None):
        deployments = [{'id': 1, 'sha': self.c1, 'created_at': 'x'}] if deployments is None else deployments
        git = pr.Git(str(self.r.dir))
        with mock.patch.object(pr, 'Git', lambda: git), mock.patch.object(pr, 'live_fetch', live), \
                mock.patch.object(pr, 'github_get', lambda p, t=None: ([{'state': 'success'}] if '/statuses' in p else deployments)), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            code = pr.main(['--repo', REPO, '--out', str(self.out), '--info', str(self.info)])
        return code, out.getvalue()

    def test_verified_reference_exit_0_and_writes_published_catalog(self):
        code, text = self.run_cli(lambda url: cat('v2'))
        self.assertEqual(code, 0); self.assertEqual(self.out.read_bytes(), cat('v2'))
        self.assertTrue(json.loads(self.info.read_text())['verified']); self.assertIn('VERIFICADA', text)

    def test_unavailable_exit_2_and_removes_any_stale_file(self):
        self.out.write_bytes(cat('v-obsoleta'))
        code, text = self.run_cli(lambda url: cat('v-desconocida'))
        self.assertEqual(code, 2); self.assertFalse(self.out.exists(), 'no debe quedar un fichero contra el que comparar')
        info = json.loads(self.info.read_text()); self.assertFalse(info['verified']); self.assertIn('error', info)
        self.assertIn('no se asume equivalencia con HEAD', text)

    def test_no_deployments_exit_2(self):
        code, _ = self.run_cli(lambda url: cat('v2'), deployments=[])
        self.assertEqual(code, 2)

    def test_missing_repo_exit_2(self):
        with mock.patch.dict('os.environ', {}, clear=True), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(pr.main(['--out', str(self.out)]), 2)


class GateAgainstReferenceTests(unittest.TestCase):
    """De extremo a extremo con el comparador: la comparación usa lo publicado (verificado), no HEAD."""
    def test_regression_against_published_blocks_even_if_head_already_contained_it(self):
        from scripts.publish_gate import evaluate
        r = Repo(self)
        rich = {'collections': [{'id': 'a', 'name': 'A', 'cards': [{'id': 'a-1', 'n': 1, 'player': 'P'}, {'id': 'a-2', 'n': 2, 'player': 'P'}], 'card_count': 2}]}
        poor = {'collections': [{'id': 'a', 'name': 'A', 'cards': [{'id': 'a-1', 'n': 1, 'player': 'P'}], 'card_count': 1}]}
        (r.dir / 'catalogo.json').write_text(json.dumps(rich)); r.git('add', '.'); r.git('commit', '-q', '-m', 'publicado'); published = r.git('rev-parse', 'HEAD')
        (r.dir / 'catalogo.json').write_text(json.dumps(poor)); r.git('add', '.'); r.git('commit', '-q', '-m', 'HEAD ya perdió una carta; nunca se desplegó')
        live = (r.dir / 'catalogo.json')  # el candidato es igual a HEAD (pobre)
        info, blob = pr.find_reference(REPO, api([{'id': 1, 'sha': published, 'created_at': 'x'}], {1: [{'state': 'success'}]}),
                                       pr.Git(str(r.dir)), lambda u: json.dumps(rich).encode())
        self.assertEqual(info['reference_commit'], published)
        (r.dir / 'pub.json').write_bytes(blob)
        report = evaluate(r.dir / 'pub.json', live, root=r.dir, allow_missing_index=True)
        self.assertIn('dropped_cards', [b['code'] for b in report.blocking])  # comparar contra HEAD lo habría dejado pasar


class WorkflowBindingTests(unittest.TestCase):
    """El despliegue queda vinculado al commit y al artefacto exactos que superaron las guardas."""
    @classmethod
    def setUpClass(cls):
        cls.text = (ROOT / '.github/workflows/deploy.yml').read_text(encoding='utf-8')
        try:
            import yaml
            cls.wf = yaml.safe_load(cls.text)
        except ImportError:
            cls.wf = None

    def job(self, name):
        start = self.text.index(f'\n  {name}:\n'); nxt = re.search(r'\n  [a-z-]+:\n', self.text[start + 3:])
        return self.text[start:start + 3 + nxt.start()] if nxt else self.text[start:]

    def test_frequency_and_minimal_permissions_unchanged(self):
        self.assertIn("cron: '17 */6 * * *'", self.text)
        self.assertRegex(self.text, r'(?m)^permissions:\n  contents: read\n')
        detect, deploy = self.job('detect-updates'), self.job('deploy')
        self.assertIn('contents: write', detect); self.assertIn('deployments: read', detect)
        self.assertNotIn('pages: write', detect); self.assertNotIn('id-token', detect)
        self.assertIn('pages: write', deploy); self.assertIn('id-token: write', deploy)
        self.assertNotIn('contents: write', deploy)
        self.assertNotRegex(self.text, r'permissions:\s*write-all')

    def test_deploy_checks_out_the_exact_guarded_commit_never_main(self):
        deploy = self.job('deploy')
        self.assertIn('ref: ${{ needs.detect-updates.outputs.commit }}', deploy)
        self.assertNotRegex(deploy, r'ref:\s*main')
        self.assertIn('git rev-parse HEAD', deploy)
        self.assertLess(deploy.index('Require provenance'), deploy.index('Checkout the guarded commit'))

    def test_deploy_verifies_the_exact_artifact_hashes(self):
        deploy = self.job('deploy')
        self.assertIn('--expect-catalog-sha256', deploy); self.assertIn('--expect-index-sha256', deploy)
        self.assertIn('needs.detect-updates.outputs.catalog_sha256', deploy)
        self.assertLess(deploy.index('--expect-catalog-sha256'), deploy.index('upload-pages-artifact'))

    def test_detect_updates_exposes_commit_and_hashes_from_the_guard(self):
        detect = self.job('detect-updates')
        for out in ('commit:', 'catalog_sha256:', 'index_sha256:'):
            self.assertIn(out, detect)
        self.assertIn('id: gate', detect); self.assertIn('id: record', detect)
        self.assertLess(detect.index('Commit detected updates'), detect.index('Record exact commit'))

    def test_previous_is_the_verified_reference_not_head(self):
        detect = self.job('detect-updates')
        self.assertNotIn('git show HEAD:catalogo.json', detect)
        self.assertIn('scripts/published_reference.py', detect)
        self.assertLess(detect.index('published_reference.py'), detect.index('scripts/publish_gate.py'))
        self.assertLess(detect.index('scripts/publish_gate.py'), detect.index('Commit detected updates'))
        self.assertIn('fetch-depth: 0', detect)

    def test_guard_failure_stops_before_commit_and_deploy(self):
        detect = self.job('detect-updates')
        gate = detect[detect.index('Publication guards'):detect.index('Upload guards report')]
        self.assertNotIn('continue-on-error', gate); self.assertNotIn('|| true', gate)
        # continue-on-error solo se admite en el paso que despliega a Pages (reintento por visibilidad del
        # artefacto); jamas en las guardas ni en ningun otro paso.
        self.assertEqual(self.text.count('continue-on-error'), self.text.count(
            'id: deployment\n        continue-on-error: true\n        uses: actions/deploy-pages@v4'))
        self.assertNotIn('continue-on-error', self.job('detect-updates'))
        self.assertIn("needs.detect-updates.result == 'success'", self.job('deploy'))

    def test_yaml_is_valid_and_structure_is_as_expected(self):
        if self.wf is None:
            self.skipTest('PyYAML no instalado')
        self.assertEqual(self.wf[True]['schedule'], [{'cron': '17 */6 * * *'}])
        self.assertEqual(set(self.wf['jobs']), {'detect-updates', 'deploy'})
        self.assertEqual(self.wf['permissions'], {'contents': 'read'})
        self.assertEqual(self.wf['jobs']['detect-updates']['permissions'], {'contents': 'write', 'deployments': 'read'})


class DeterministicArtifactTests(unittest.TestCase):
    def test_site_index_is_reproducible_so_the_deploy_can_verify_it(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            build(ROOT, Path(a) / 's'); build(ROOT, Path(b) / 's')
            for name in ('catalog-index.json', 'catalogo.json'):
                self.assertEqual(hashlib.sha256((Path(a) / 's' / name).read_bytes()).hexdigest(),
                                 hashlib.sha256((Path(b) / 's' / name).read_bytes()).hexdigest(), name)


if __name__ == '__main__':
    unittest.main()
