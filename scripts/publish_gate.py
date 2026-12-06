"""Guardas previas a la publicación: catálogo candidato frente al publicado.

Se ejecuta DESPUÉS de generar el catálogo candidato y ANTES de confirmarlo/publicarlo.
Solo lee: no modifica catálogo, IDs ni datos. Depende de:
  - scripts/catalog_integrity.py  (PR #3)  integridad e identidades
  - scripts/catalog_stability.py  (PR #4)  conservación, variantes, alias y admisión
  - scripts/build_app_index.py    (PR #5)  shard_problem(), contrato de checklists

Uso:
  python scripts/publish_gate.py --previous catalogo.publicado.json --candidate catalogo.json \
         [--site DIR | --build-site DIR] [--exceptions FILE] [--report FILE] [--block-on-admission]
  python scripts/publish_gate.py --validate-site DIR      # solo índice y checklists

Códigos de salida:  0 = puede publicarse;  1 = BLOQUEADO por una regresión;
                    2 = BLOQUEADO porque no se pudo comparar (falta/ilegible la versión
                        anterior o el sitio candidato). Nunca se asume que la comparación pasó.

Qué bloquea y qué solo avisa:
  BLOQUEA  pérdida de colecciones, cartas, pendientes o variantes; alias rotos; fallos duros
           de integridad; card_count inconsistente en colecciones NUEVAS defectuosas; índice
           o checklists inválidos. Un cambio concreto revisado por una persona puede
           autorizarse en el fichero de excepciones.
  AVISA    defectos blandos nuevos (n nulo, tipos mezclados, sin categoría, colecciones
           vacías nuevas...), defectos preexistentes (solo se cuentan) y rechazos de
           admisión por la app (renombrados con alias, bajada de checklistVersion).
           Las colecciones vacías conocidas NUNCA bloquean.
"""
import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

try:
    from .catalog_integrity import HARD, SOFT, analyze
    from .catalog_stability import admission_problems, compare, renamed_with_alias
    from .build_app_index import shard_problem
except ImportError:  # ejecución directa: python scripts/publish_gate.py
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from scripts.catalog_integrity import HARD, SOFT, analyze
    from scripts.catalog_stability import admission_problems, compare, renamed_with_alias
    from scripts.build_app_index import shard_problem

ROOT = Path(__file__).resolve().parents[1]
SHARD_FILE = re.compile(r'^checklists/([a-z0-9_-]+)-([a-f0-9]{16})\.json$')
HEX64 = re.compile(r'^[a-f0-9]{64}$')
# Solo estos defectos blandos bloquean, y solo en colecciones que antes no los tenían:
BLOCKING_WHEN_NEW = ('card_count_mismatch', 'card_count_not_int')
EXIT_OK, EXIT_BLOCKED, EXIT_NOT_COMPARED = 0, 1, 2


class Report:
    def __init__(self):
        self.blocking, self.warnings, self.existing, self.authorized, self.notes = [], [], {}, [], []
        self.not_compared = []

    def block(self, code, detail):
        self.blocking.append({'code': code, 'detail': detail})

    def warn(self, code, detail):
        self.warnings.append({'code': code, 'detail': detail})

    @property
    def exit_code(self):
        if self.not_compared:
            return EXIT_NOT_COMPARED
        return EXIT_BLOCKED if self.blocking else EXIT_OK

    def as_dict(self):
        return {'exit_code': self.exit_code, 'not_compared': self.not_compared, 'blocking': self.blocking,
                'authorized': self.authorized, 'warnings': self.warnings,
                'existing_defects': self.existing, 'notes': self.notes}

    def text(self):
        status = {0: 'PUEDE PUBLICARSE', 1: 'BLOQUEADO (regresión)', 2: 'BLOQUEADO (comparación no realizada)'}[self.exit_code]
        lines = [f'Guardas de publicación: {status}']
        for item in self.not_compared:
            lines.append(f'  SIN COMPARAR: {item}')
        for item in self.blocking:
            lines.append(f'  BLOQUEA {item["code"]}: {_short(item["detail"])}')
        for item in self.authorized:
            lines.append(f'  AUTORIZADO {item["code"]}: {_short(item["detail"])}')
        for item in self.warnings:
            lines.append(f'  aviso {item["code"]}: {_short(item["detail"])}')
        if self.existing:
            lines.append('  defectos existentes (no bloquean): ' + ', '.join(f'{k}={v}' for k, v in sorted(self.existing.items())))
        lines.extend('  nota: ' + n for n in self.notes)
        return '\n'.join(lines)


def _short(detail, limit=300):
    text = json.dumps(detail, ensure_ascii=False) if not isinstance(detail, str) else detail
    return text if len(text) <= limit else text[:limit] + f'… ({len(text)} caracteres)'


def load_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def load_exceptions(path):
    """Cambios concretos autorizados por una persona (vacío por defecto). Coincidencia exacta."""
    if not path or not Path(path).exists():
        return {}
    data = load_json(path)
    return data if isinstance(data, dict) else {}


def _apply_exceptions(problems, exceptions):
    """Separa lo autorizado de lo que sigue bloqueando. Devuelve (restante, autorizado)."""
    remaining, authorized = {}, {}
    for key, value in problems.items():
        allowed = exceptions.get(key)
        if key == 'removed_collections':
            left = [c for c in value if c not in set(allowed or [])]
            ok = [c for c in value if c not in left]
        elif key == 'dropped_cards':
            left, ok = {}, {}
            for col, ids in value.items():
                allow = set((allowed or {}).get(col, []))
                if [i for i in ids if i not in allow]:
                    left[col] = [i for i in ids if i not in allow]
                if [i for i in ids if i in allow]:
                    ok[col] = [i for i in ids if i in allow]
        elif key == 'dropped_variants':
            left, ok = {}, {}
            for col, cards in value.items():
                for cid, variants in cards.items():
                    allow = set(((allowed or {}).get(col) or {}).get(cid, []))
                    miss = [v for v in variants if v not in allow]
                    if miss:
                        left.setdefault(col, {})[cid] = miss
                    if [v for v in variants if v in allow]:
                        ok.setdefault(col, {})[cid] = [v for v in variants if v in allow]
        else:  # bad_aliases y desconocidos: no se autorizan
            left, ok = value, {}
        if left:
            remaining[key] = left
        if ok:
            authorized[key] = ok
    return remaining, authorized


def check_catalogs(previous, candidate, report, exceptions=None, block_on_admission=False):
    prev_issues, cand_issues = analyze(previous), analyze(candidate)
    # 1. Integridad del catálogo: fallos duros siempre bloquean.
    for code in HARD:
        if cand_issues.get(code):
            report.block(code, cand_issues[code])
    # 2. Defectos blandos: existentes solo se cuentan; nuevos avisan (o bloquean si son de recuento).
    for code in SOFT:
        now, before = set(map(str, cand_issues.get(code, []))), set(map(str, prev_issues.get(code, [])))
        new = sorted(now - before)
        if now & before:
            report.existing[code] = len(now & before)
        if not new:
            continue
        if code in BLOCKING_WHEN_NEW:
            report.block(code + '_nuevo', new)
        else:
            report.warn(code + '_nuevo', new if code != 'empty_collection' else f'{len(new)} colecciones nuevas vacías (no bloquea)')
    # 3. Conservación de identidades (nivel 1): pérdidas respecto a lo publicado.
    losses = compare(previous, candidate)
    remaining, authorized = _apply_exceptions(losses, exceptions or {})
    for code, detail in remaining.items():
        report.block(code, detail)
    for code, detail in authorized.items():
        report.authorized.append({'code': code, 'detail': detail})
    # 4. Admisión por la app (nivel 2) y migración necesaria (nivel 3): no equivale a conservación.
    moved = renamed_with_alias(previous, candidate)
    if moved:
        report.warn('renombrados_con_alias_requieren_migracion_de_marcas', {c: len(m) for c, m in moved.items()})
    admission = admission_problems(previous, candidate)
    if admission:
        detail = {c: [r[0] + ':' + str(r[1]) for r in rs][:5] for c, rs in admission.items()}
        (report.block if block_on_admission else report.warn)('la_app_rechazaria_la_actualizacion', detail)
    return report


def validate_index_and_checklists(site, report, seed_path=None):
    """Replica validCatalogCollections() (app.js) y las comprobaciones de PublicCatalog.load()."""
    site = Path(site)
    index_path = site / 'catalog-index.json'
    if not index_path.exists():
        if seed_path and Path(seed_path).exists():
            report.not_compared.append(f'falta {index_path}: índice no validado')
        else:
            report.notes.append('sin importaciones/app_catalog_index_v125.json: no hay índice que validar (entorno mínimo)')
        return report
    try:
        index = load_json(index_path)
    except (OSError, ValueError) as exc:
        report.block('indice_ilegible', str(exc))
        return report
    entries = index.get('collections')
    if not isinstance(entries, list) or not entries:
        report.block('indice_vacio', 'catalog-index.json sin colecciones')
        return report
    seen, bad, seed_unpublished = set(), [], 0
    seed_ids = {c['id'] for c in load_json(seed_path)['collections']} if seed_path and Path(seed_path).exists() else set()
    for position, entry in enumerate(entries):
        cid = entry.get('id') if isinstance(entry, dict) else None
        if not isinstance(cid, str) or not cid or cid in seen:
            bad.append((position, 'id_invalido_o_repetido')); continue
        seen.add(cid)
        if not isinstance(entry.get('name'), str) or not entry['name']:
            bad.append((cid, 'sin_name')); continue
        rows = []
        for key in ('cards', 'pendingCards'):
            if entry.get(key) is not None and not isinstance(entry[key], list):
                bad.append((cid, key + '_no_es_lista'))
            else:
                rows += entry.get(key) or []
        ids = set()
        for row in rows:
            if (not isinstance(row, dict) or not isinstance(row.get('id'), str) or not row['id'] or row['id'] in ids
                    or 'n' not in row or not isinstance(row.get('player'), str)):
                bad.append((cid, 'carta_invalida_en_entrada')); break
            ids.add(row['id'])
        file, digest = entry.get('public_checklist_file'), entry.get('public_checklist_sha256')
        if file is None and digest is None:
            continue
        match = SHARD_FILE.match(file or '')
        if not match or not HEX64.match(digest or '') or match.group(2) != digest[:16]:
            bad.append((cid, 'referencia_de_checklist_invalida')); continue
        path = site / file
        if not path.exists():
            if cid in seed_ids:
                seed_unpublished += 1  # defecto existente: la semilla los remite a lo empaquetado en la APK
            else:
                bad.append((cid, 'checklist_no_publicado'))  # generado por este build: debe estar publicado
            continue
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            bad.append((cid, 'hash_no_coincide')); continue
        try:
            full = json.loads(data.decode('utf-8'))
        except ValueError:
            bad.append((cid, 'checklist_ilegible')); continue
        problem = shard_problem(full)
        if full.get('id') != cid:
            bad.append((cid, 'checklist_de_otra_coleccion'))
        elif problem:
            bad.append((cid, problem))
        elif len(full['cards']) != int(entry.get('card_count') or -1):
            bad.append((cid, 'card_count_no_coincide'))
    if bad:
        report.block('indice_o_checklists_invalidos', bad[:20] if len(bad) <= 20 else bad[:20] + [f'… {len(bad)} en total'])
    if seed_path and Path(seed_path).exists():
        missing = sorted({c['id'] for c in load_json(seed_path)['collections']} - seen)
        if missing:
            report.block('indice_pierde_entradas_de_la_semilla', missing[:20])
    if seed_unpublished:
        report.existing['checklists_de_semilla_no_publicados'] = seed_unpublished
    report.notes.append(f'índice validado: {len(entries)} entradas')
    return report


def build_candidate_site(root, destination):
    try:
        from .build_site import build
    except ImportError:
        from scripts.build_site import build
    return build(Path(root), Path(destination))


def evaluate(previous_path, candidate_path, site=None, root=ROOT, exceptions_path=None, block_on_admission=False):
    report = Report()
    try:
        previous = load_json(previous_path)
        if not isinstance(previous.get('collections'), list) or not previous['collections']:
            raise ValueError('sin colecciones')
    except (OSError, ValueError, AttributeError) as exc:
        report.not_compared.append(f'versión anterior no disponible o inválida ({previous_path}): {exc}. '
                                   'No se asume que la comparación pasó.')
        previous = None
    try:
        candidate = load_json(candidate_path)
    except (OSError, ValueError) as exc:
        report.block('candidato_ilegible', str(exc))
        return report
    if previous is not None:
        check_catalogs(previous, candidate, report, load_exceptions(exceptions_path), block_on_admission)
    if site:
        validate_index_and_checklists(site, report, Path(root) / 'importaciones/app_catalog_index_v125.json')
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--previous'); ap.add_argument('--candidate', default=str(ROOT / 'catalogo.json'))
    ap.add_argument('--site'); ap.add_argument('--build-site')
    ap.add_argument('--validate-site'); ap.add_argument('--exceptions', default=str(ROOT / 'publicacion_excepciones.json'))
    ap.add_argument('--report'); ap.add_argument('--block-on-admission', action='store_true')
    args = ap.parse_args(argv)
    if args.validate_site:
        report = validate_index_and_checklists(args.validate_site, Report(), ROOT / 'importaciones/app_catalog_index_v125.json')
    else:
        if not args.previous:
            ap.error('--previous es obligatorio (o use --validate-site)')
        site = args.site
        build_error = None
        if args.build_site:
            try:
                Path(args.build_site).parent.mkdir(parents=True, exist_ok=True)
                build_candidate_site(ROOT, args.build_site)
                site = args.build_site
            except Exception as exc:  # build_site rechaza catálogos inválidos (ValueError) o falla al leer
                build_error = f'{type(exc).__name__}: {exc}'
        report = evaluate(args.previous, args.candidate, site, ROOT, args.exceptions, args.block_on_admission)
        if build_error:
            report.block('build_site_rechaza_el_candidato', build_error)
    print(report.text())
    if args.report:
        Path(args.report).write_text(json.dumps(report.as_dict(), ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    summary = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary, 'a', encoding='utf-8') as fh:
            fh.write('### Guardas de publicación\n```\n' + report.text() + '\n```\n')
    return report.exit_code


if __name__ == '__main__':
    sys.exit(main())
