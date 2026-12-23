"""Rama candidata: errata Aihen, coherencia catálogo/índice/fragmentos, verificación publicada y protección de identificadores."""
import functools, gzip, hashlib, http.server, json, shutil, subprocess, sys, tempfile, threading, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
FIX = json.loads((ROOT / "importaciones/correcciones_texto.json").read_text(encoding="utf-8"))
OVR = json.loads((ROOT / "importaciones/checklist_overrides.json").read_text(encoding="utf-8"))
CAT = json.loads((ROOT / "catalogo.json").read_text(encoding="utf-8"))
MANIFEST = json.loads(gzip.open(ROOT / "reference/identity-manifest.json.gz", "rt", encoding="utf-8").read())
BY = {c["id"]: c for c in CAT["collections"]}
SITE = {}


def site():
    if "p" not in SITE:
        from build_site import build
        d = Path(tempfile.mkdtemp(prefix="site-cand-test-"))
        build(destination=d)
        SITE["p"] = d
    return SITE["p"]


def run(*args):
    return subprocess.run([sys.executable, str(ROOT / "scripts/verify_published.py"), *args], capture_output=True, text=True)


class Errata(unittest.TestCase):
    def test_aihen_corrected_only_in_player_and_ids_unchanged(self):
        r = subprocess.run(["git", "show", "ade6180:catalogo.json"], cwd=ROOT, capture_output=True)
        if r.returncode:
            self.skipTest("commit ade6180 no disponible")
        old = {c["id"]: c for c in json.loads(r.stdout)["collections"]}
        self.assertEqual(set(old), set(BY))
        changed = []
        for cid in BY:
            a = {x["id"]: x for x in old[cid]["cards"] + old[cid].get("pendingCards", [])}
            b = {x["id"]: x for x in BY[cid]["cards"] + BY[cid].get("pendingCards", [])}
            self.assertEqual(set(a), set(b), cid)
            changed += [(cid, i, {k for k in set(a[i]) | set(b[i]) if a[i].get(k) != b[i].get(k)}) for i in a if a[i] != b[i]]
        want = sorted((f["coleccion"], f["carta"], {"player"}) for f in FIX["correcciones"])
        self.assertEqual(sorted(changed, key=lambda t: t[0]), want)

    def test_no_ahien_left_in_catalog_or_current_shards(self):
        self.assertNotIn("Ahien", (ROOT / "catalogo.json").read_text(encoding="utf-8"))
        for o in OVR["overrides"].values():
            self.assertNotIn("Ahien", (ROOT / o["public_checklist_file"]).read_text(encoding="utf-8"))

    def test_new_hash_matches_content_and_old_shard_kept(self):
        sums = dict(reversed(l.split("  ", 1)) for l in (ROOT / "checklists/SHA256SUMS").read_text().splitlines() if l)
        for cid, o in OVR["overrides"].items():
            f = ROOT / o["public_checklist_file"]
            self.assertEqual(hashlib.sha256(f.read_bytes()).hexdigest(), o["public_checklist_sha256"])
            self.assertTrue(f.name.startswith(cid + "-" + o["public_checklist_sha256"][:16]))
            self.assertEqual(sums[f.name], o["public_checklist_sha256"])
            old = ROOT / "checklists/superseded" / Path(o["supersedes"]).name
            self.assertTrue(old.exists(), "el fragmento anterior se conserva para revertir")
            self.assertIn("Ahien", old.read_text(encoding="utf-8"))
            self.assertGreater(BY[cid]["checklistVersion"], json.loads(old.read_text(encoding="utf-8"))["checklistVersion"])

    def test_correction_script_is_idempotent(self):
        r = subprocess.run([sys.executable, str(ROOT / "scripts/apply_shard_corrections.py"), "--check"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_muñoz_accent_variant_is_reported_not_changed(self):
        names = [c["player"] for c in BY["panini-megacracks-2324"]["cards"] if c["player"].startswith("Aihen")]
        self.assertIn("Aihen Muñóz", names)  # hallazgo informado, no aprobado: no se toca


class Coherence(unittest.TestCase):
    def test_catalog_index_shards_agree(self):
        idx = json.loads((site() / "catalog-index.json").read_text(encoding="utf-8"))["collections"]
        self.assertEqual(len(idx), 1211)
        withfile = [e for e in idx if e.get("public_checklist_file")]
        self.assertEqual(len(withfile), 1147)
        for e in withfile:
            raw = (site() / e["public_checklist_file"]).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), e["public_checklist_sha256"])
            sh = json.loads(raw)
            ids = {x["id"] for x in sh["cards"] + sh.get("pendingCards", [])}
            c = BY[e["id"]]
            self.assertEqual(ids, {x["id"] for x in c["cards"] + c.get("pendingCards", [])}, e["id"])
            self.assertEqual(len(sh["cards"]), e["card_count"])

    def test_1211_collections_and_all_ids_protected(self):
        self.assertEqual(set(MANIFEST["collections"]), set(BY))
        self.assertEqual(len(BY), 1211)
        lost = []
        for cid, rec in MANIFEST["collections"].items():
            have = {x["id"] for x in BY[cid]["cards"] + BY[cid].get("pendingCards", [])}
            lost += [(cid, i) for i in rec["ids"] if i not in have] if isinstance(rec, dict) and "ids" in rec else []
        self.assertEqual(lost, [])
        r = subprocess.run([sys.executable, str(ROOT / "scripts/identity_manifest.py"), "check"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class VerifyPublished(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="vp-"))
        cls.copy = cls.tmp / "site"
        shutil.copytree(site(), cls.copy)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_clean_site_passes(self):
        r = run("--site", str(site()), "--expect-fragments", "1147", "--expect-collections", "1211", "--with-catalog")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_http_mode_against_local_server(self):
        h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(site()))
        h.log_message = lambda *a, **k: None
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), h)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            r = run("--base-url", f"http://127.0.0.1:{srv.server_port}/", "--expect-fragments", "1147", "--expect-collections", "1211")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        finally:
            srv.shutdown()

    def test_tampered_shard_is_detected(self):
        idx = json.loads((self.copy / "catalog-index.json").read_text(encoding="utf-8"))["collections"]
        f = self.copy / next(e for e in idx if e.get("public_checklist_file"))["public_checklist_file"]
        orig = f.read_bytes()
        f.write_bytes(orig.replace(b'"player":"', b'"player":"X', 1))
        try:
            r = run("--site", str(self.copy))
            self.assertNotEqual(r.returncode, 0)
        finally:
            f.write_bytes(orig)

    def test_missing_shard_is_detected(self):
        idx = json.loads((self.copy / "catalog-index.json").read_text(encoding="utf-8"))["collections"]
        f = self.copy / [e for e in idx if e.get("public_checklist_file")][5]["public_checklist_file"]
        data = f.read_bytes()
        f.unlink()
        try:
            self.assertNotEqual(run("--site", str(self.copy)).returncode, 0)
        finally:
            f.write_bytes(data)

    def test_wrong_expected_counts_fail(self):
        self.assertNotEqual(run("--site", str(site()), "--expect-fragments", "1146").returncode, 0)


class Workflow(unittest.TestCase):
    def test_deploy_still_passes_identity_manifest(self):
        self.assertIn("--identity-manifest", (ROOT / ".github/workflows/deploy.yml").read_text(encoding="utf-8"))

    def test_staging_replaces_exactly_one_constant(self):
        app = Path("/home/claude/work/basewt/www")
        if not app.exists():
            self.skipTest("sin app")
        out = Path(tempfile.mkdtemp()) / "st"
        subprocess.run([sys.executable, str(ROOT / "tools/staging_web.py"), "--app-www", str(app), "--site", str(site()), "--out", str(out)], check=True, capture_output=True)
        js = (out / "app/app.js").read_text(encoding="utf-8")
        self.assertIn("const CATALOG_URL='http://localhost:8765/catalogo.json'", js)
        self.assertNotIn("github.io/mis_cartas_catalogo/catalogo.json", js)
        self.assertEqual((app / "app.js").read_text(encoding="utf-8").count("github.io/mis_cartas_catalogo/catalogo.json") >= 1, True)


class Rollback(unittest.TestCase):
    """La reversión por la tubería está protegida a propósito: solo se admite hacia delante (sin perder identificadores)."""

    def gate(self, previous, candidate):
        return subprocess.run([sys.executable, str(ROOT / "scripts/publish_gate.py"), "--previous", str(previous), "--candidate", str(candidate),
                               "--identity-manifest", str(ROOT / "reference/identity-manifest.json.gz"), "--allow-missing-index"], capture_output=True, text=True)

    def test_full_return_to_v28_is_blocked_by_gate(self):
        d = Path(tempfile.mkdtemp())
        (d / "v28.json").write_bytes(gzip.open(ROOT / "reference/catalogo-v28-publicado.json.gz").read())
        r = self.gate(ROOT / "catalogo.json", d / "v28.json")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("removed_collections", r.stdout)

    def test_forward_rollback_of_the_two_corrections_passes(self):
        cat = json.loads((ROOT / "catalogo.json").read_text(encoding="utf-8"))
        for col in cat["collections"]:
            for f in FIX["correcciones"]:
                if col["id"] == f["coleccion"]:
                    for x in col["cards"]:
                        if x["id"] == f["carta"]:
                            x["player"] = f["de"]
                    col["checklistVersion"] += 1
        d = Path(tempfile.mkdtemp())
        (d / "fwd.json").write_text(json.dumps(cat, ensure_ascii=False), encoding="utf-8")
        r = self.gate(ROOT / "catalogo.json", d / "fwd.json")
        self.assertEqual(r.returncode, 0, r.stdout)


if __name__ == "__main__":
    unittest.main()
