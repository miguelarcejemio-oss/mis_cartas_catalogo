"""Verifica un sitio publicado (o construido): índice, fragmentos, SHA-256 e identidades. Solo lectura.

Modos:
  --site DIR        sitio construido en disco (antes de desplegar; mismas comprobaciones, sin HTTP)
  --base-url URL    sitio desplegado: GET de catalog-index.json, de cada fragmento y (con --with-catalog) de catalogo.json

Por cada entrada del índice con `public_checklist_file`:
  HTTP 200 · nombre `<id>-<sha[:16]>.json` · SHA-256 del contenido == `public_checklist_sha256` · id correcto ·
  `card_count` == len(cards) · ids únicos · `pending_count` coherente.
Además: todas las colecciones del manifiesto de identidades existen y conservan sus ids (índice sí, fragmento sí),
y con --with-catalog también en catalogo.json. Sale con 0 si todo es correcto, 1 si hay algún fallo, 2 si no se pudo comprobar.

Ejemplos:
  python scripts/verify_published.py --site site
  python scripts/verify_published.py --base-url https://miguelarcejemio-oss.github.io/mis_cartas_catalogo/ --with-catalog
"""
import argparse
import concurrent.futures as cf
import hashlib
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import identity_manifest as im  # noqa: E402

FILE_RE = re.compile(r'^checklists/([a-z0-9_-]+)-([a-f0-9]{16})\.json$')


class Fetcher:
    def __init__(self, base=None, site=None, retries=3, timeout=40):
        self.base, self.site, self.retries, self.timeout = base, site, retries, timeout
        self.bytes = 0

    def get(self, rel):
        """Devuelve (status, bytes)."""
        if self.site is not None:
            path = Path(self.site) / rel
            return (200, path.read_bytes()) if path.is_file() else (404, b'')
        url = self.base.rstrip('/') + '/' + rel + ('?v=%d' % time.time() if rel == 'catalog-index.json' else '')
        last = None
        for attempt in range(self.retries):
            try:
                request = urllib.request.Request(url, headers={'Cache-Control': 'no-cache', 'User-Agent': 'mis-cartas-verify/1'})
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    data = response.read()
                    self.bytes += len(data)
                    return response.status, data
            except urllib.error.HTTPError as exc:
                if exc.code in (404, 410):
                    return exc.code, b''
                last = exc
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last = exc
            time.sleep(1 + attempt)
        raise ConnectionError(f'{rel}: {last}')


def check_entry(fetcher, entry):
    rel, digest = entry['public_checklist_file'], entry['public_checklist_sha256']
    cid, problems = entry['id'], []
    match = FILE_RE.match(rel)
    if not match or match.group(1) != cid or not digest.startswith(match.group(2)):
        return {'id': cid, 'file': rel, 'problems': ['nombre_no_coincide_con_hash_o_id'], 'ids': set()}
    status, data = fetcher.get(rel)
    if status != 200:
        return {'id': cid, 'file': rel, 'problems': [f'http_{status}'], 'ids': set()}
    actual = hashlib.sha256(data).hexdigest()
    if actual != digest:
        problems.append('sha256_distinto:' + actual[:12])
    ids = set()
    try:
        shard = json.loads(data.decode('utf-8'))
        rows = [r for f in ('cards', 'pendingCards') for r in shard.get(f) or []]
        ids = {r['id'] for r in rows}
        if shard.get('id') != cid:
            problems.append('id_de_otra_coleccion')
        if len(shard.get('cards') or []) != int(entry.get('card_count') or 0) and not (
                not shard.get('cards') and shard.get('pendingCards')):
            problems.append('card_count_distinto')
        if len(ids) != len(rows):
            problems.append('ids_duplicados')
        for key in ('pending_count', 'legacy_count'):  # significado: pendientes de verificar / registros antiguos retenidos
            if key in entry and key in shard and int(entry[key] or 0) != int(shard[key] or 0):
                problems.append(key + '_distinto')
        if 'checklistVersion' in entry and str(shard.get('checklistVersion')) != str(entry['checklistVersion']):
            problems.append('checklistVersion_distinta')
    except (ValueError, KeyError, UnicodeDecodeError) as exc:
        problems.append('json_invalido:' + type(exc).__name__)
    return {'id': cid, 'file': rel, 'problems': problems, 'ids': ids, 'size': len(data)}


def verify(fetcher, manifest=None, with_catalog=False, workers=8):
    report = {'errors': [], 'checked': 0, 'index_collections': 0, 'bytes': 0}
    status, data = fetcher.get('catalog-index.json')
    if status != 200:
        raise ConnectionError(f'catalog-index.json: HTTP {status}')
    index = json.loads(data.decode('utf-8'))
    entries = index['collections']
    report['index_collections'] = len(entries)
    report['index_sha256'] = hashlib.sha256(data).hexdigest()
    if len({e['id'] for e in entries}) != len(entries):
        report['errors'].append('indice_con_ids_duplicados')
    with_file = [e for e in entries if e.get('public_checklist_file')]
    report['with_checklist_file'] = len(with_file)
    if len({e['public_checklist_file'] for e in with_file}) != len(with_file):
        report['errors'].append('fragmento_compartido_por_dos_entradas')
    shard_ids = {}
    with cf.ThreadPoolExecutor(max_workers=workers) as pool:
        for result in pool.map(lambda e: check_entry(fetcher, e), with_file):
            report['checked'] += 1
            shard_ids[result['id']] = result['ids']
            for problem in result['problems']:
                report['errors'].append(f"{result['id']}: {problem} ({result['file']})")
    if manifest:
        by_entry = {e['id'] for e in entries}
        for cid, expected in manifest['collections'].items():
            if cid not in by_entry:
                report['errors'].append(f'{cid}: falta_en_el_indice')
            elif cid in shard_ids and shard_ids[cid] and set(expected['ids']) - shard_ids[cid]:
                lost = sorted(set(expected['ids']) - shard_ids[cid])
                report['errors'].append(f'{cid}: fragmento_pierde_{len(lost)}_ids ({lost[:3]})')
    if with_catalog:
        status, data = fetcher.get('catalogo.json')
        if status != 200:
            report['errors'].append(f'catalogo.json: http_{status}')
        else:
            catalog = json.loads(data.decode('utf-8'))
            report['catalog_collections'] = len(catalog['collections'])
            report['catalog_sha256'] = hashlib.sha256(data).hexdigest()
            if manifest:
                for key, value in im.check(manifest, catalog).items():
                    report['errors'].append(f'catalogo.json: {key} ({len(value)})')
    report['bytes'] = fetcher.bytes
    return report


def main(argv=None):
    ap = argparse.ArgumentParser()
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument('--site')
    group.add_argument('--base-url')
    ap.add_argument('--manifest', default=str(ROOT / 'reference' / 'identity-manifest.json.gz'))
    ap.add_argument('--with-catalog', action='store_true')
    ap.add_argument('--expect-fragments', type=int, help='nº esperado de fragmentos con fichero (p. ej. 1147)')
    ap.add_argument('--expect-collections', type=int, help='nº esperado de colecciones en el índice (p. ej. 1211)')
    ap.add_argument('--report')
    args = ap.parse_args(argv)
    try:
        manifest = im.load_manifest(args.manifest) if args.manifest and Path(args.manifest).exists() else None
        report = verify(Fetcher(base=args.base_url, site=args.site), manifest, args.with_catalog)
    except (ConnectionError, OSError, ValueError, KeyError) as exc:
        print('NO SE PUDO COMPROBAR:', exc)
        return 2
    if args.expect_fragments is not None and report['with_checklist_file'] != args.expect_fragments:
        report['errors'].append(f"fragmentos_esperados_{args.expect_fragments}_encontrados_{report['with_checklist_file']}")
    if args.expect_collections is not None and report['index_collections'] != args.expect_collections:
        report['errors'].append(f"colecciones_esperadas_{args.expect_collections}_encontradas_{report['index_collections']}")
    if args.report:
        Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f"índice: {report['index_collections']} colecciones · fragmentos comprobados: {report['checked']} · bytes descargados: {report['bytes']}")
    for error in report['errors'][:40]:
        print('FALLO', error)
    print('RESULTADO:', 'CORRECTO' if not report['errors'] else f"{len(report['errors'])} FALLO(S)")
    return 1 if report['errors'] else 0


if __name__ == '__main__':
    sys.exit(main())
