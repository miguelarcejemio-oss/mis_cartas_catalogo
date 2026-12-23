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
        [--expect-catalog-sha256 H --expect-index-sha256 H]  # el despliegue verifica el artefacto exacto que superó las guardas

El catálogo «publicado» (--previous) lo produce scripts/published_reference.py: el del último despliegue
exitoso VERIFICADO por contenido, nunca HEAD por suposición.
En producción el índice es OBLIGATORIO: si falta se bloquea aunque falte también la semilla
(--allow-missing-index solo existe para entornos mínimos de prueba).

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
    from .identity_manifest import check as manifest_check, load_manifest
except ImportError:  # ejecución directa: python scripts/publish_gate.py
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from scripts.catalog_integrity import HARD, SOFT, analyze
    from scripts.catalog_stability import admission_problems, compare, renamed_with_alias
    from scripts.build_app_index import shard_problem
    from scripts.identity_manifest import check as manifest_check, load_manifest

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


def app_contract_problems(catalog):
    """Rechazos de validCatalogCollections() (app) sobre el propio catálogo: `cards` y `pendingCards`, si
    existen, deben ser listas. `null` NO es lo mismo que ausente: la app lo rechaza (y con él el catálogo
    entero). Bloquea siempre, también si ya estuviera publicado: la app no lo admitiría."""
    bad = {}
    for position, col in enumerate(catalog.get('collections') or []):
        if not isinstance(col, dict):
            bad.setdefault('coleccion_no_objeto', []).append(position)
            continue
        for key in ('cards', 'pendingCards'):
            if key in col and not isinstance(col[key], list):
                bad.setdefault(key + '_no_es_lista' if col[key] is not None else key + '_null', []).append(col.get('id', position))
    return bad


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


def validate_index_and_checklists(site, report, seed_path=None, require_index=True):
    """Replica validCatalogCollections() (app.js) y las comprobaciones de PublicCatalog.load().

    require_index=True (producción): si falta el índice SE BLOQUEA, tenga o no tenga el repositorio la
    semilla; la ausencia de semilla no exime de publicar un índice. require_index=False solo para pruebas
    de entornos mínimos."""
    site = Path(site)
    index_path = site / 'catalog-index.json'
    if not index_path.exists():
        if require_index:
            report.block('indice_ausente', f'falta {index_path}: no se publica sin índice'
                         + ('' if seed_path and Path(seed_path).exists() else ' (tampoco hay semilla: no es una excusa)'))
        else:
            report.notes.append('sin índice (entorno mínimo, --allow-missing-index): no hay índice que validar')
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
            if key in entry and not isinstance(entry[key], list):  # null incluido: la app lo rechaza
                bad.append((cid, key + ('_null' if entry[key] is None else '_no_es_lista')))
            else:
                rows += entry.get(key, [])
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
        if problem == 'sin_cartas' and full.get('pendingCards'):
            # Fragmento solo de pendientes ya empaquetado en las APK: la app lo acepta (cards ∪ pendingCards no
            # vacío: public-catalog.js / checklist-store.js). Se valida con las mismas reglas sobre sus filas.
            problem = shard_problem({**full, 'cards': list(full['pendingCards']), 'pendingCards': []})
            pending_only = True
        else:
            pending_only = False
        if full.get('id') != cid:
            bad.append((cid, 'checklist_de_otra_coleccion'))
        elif problem:
            bad.append((cid, problem))
        elif len(full['cards']) != int(entry.get('card_count') or -1) and not (
                pending_only and int(entry.get('card_count') or 0) in (0, len(full['pendingCards']))):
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


def check_identity_manifest(candidate, manifest_path, report):
    """Nivel 0: el candidato debe contener TODA identidad publicada (catálogo anterior + fragmentos de las APK).

    Es independiente de `--previous`: si lo «publicado» fuera una versión antigua o incompleta (p. ej. un
    catalogo.json por detrás de los fragmentos), `compare` no vería ninguna pérdida pero una actualización
    seguiría siendo rechazada por la app. Aquí no hay excepciones: perder un id equivale a perder marcas.
    """
    try:
        problems = manifest_check(load_manifest(manifest_path), candidate)
    except (OSError, ValueError, KeyError) as exc:
        report.not_compared.append(f'manifiesto de identidades no disponible ({manifest_path}): {exc}. '
                                   'No se asume que la comparación pasó.')
        return
    for key, detail in problems.items():
        short = detail if isinstance(detail, list) else {c: (v[:5] if isinstance(v, list) else list(v)[:5]) for c, v in list(detail.items())[:20]}
        report.block('identidades_publicadas_perdidas_' + key, short)
    report.notes.append('manifiesto de identidades: comprobadas las identidades publicadas (cartas, pendientes y variantes)')


def evaluate(previous_path, candidate_path, site=None, root=ROOT, exceptions_path=None, block_on_admission=False,
             allow_missing_index=False, identity_manifest=None):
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
    for code, ids in app_contract_problems(candidate).items():
        report.block(code, ids[:20] if len(ids) <= 20 else ids[:20] + [f'… {len(ids)} en total'])
    if identity_manifest:  # explícito: lo pasa el workflow de despliegue (deploy.yml)
        check_identity_manifest(candidate, identity_manifest, report)
    if previous is not None:
        try:
            check_catalogs(previous, candidate, report, load_exceptions(exceptions_path), block_on_admission)
        except (TypeError, AttributeError, KeyError) as exc:  # estructura que la app tampoco admitiría
            report.block('catalogo_con_estructura_invalida', f'{type(exc).__name__}: {exc}')
    if site:
        validate_index_and_checklists(site, report, Path(root) / 'importaciones/app_catalog_index_v125.json',
                                      require_index=not allow_missing_index)
    elif not allow_missing_index:
        report.block('indice_no_validado', 'no se indicó --site/--build-site: el índice es obligatorio en producción')
    return report


def emit_artifact_hashes(candidate_path, site):
    """Identifica el artefacto exacto que superó las guardas (para que el despliegue lo verifique)."""
    digests = {'catalog_sha256': hashlib.sha256(Path(candidate_path).read_bytes()).hexdigest()}
    index = Path(site) / 'catalog-index.json'
    if index.exists():
        digests['index_sha256'] = hashlib.sha256(index.read_bytes()).hexdigest()
    target = os.environ.get('GITHUB_OUTPUT')
    if target:
        with open(target, 'a', encoding='utf-8') as fh:
            fh.writelines(f'{k}={v}\n' for k, v in digests.items())
    print('artefacto verificado: ' + ', '.join(f'{k}={v[:12]}…' for k, v in digests.items()))
    return digests


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--previous'); ap.add_argument('--candidate', default=str(ROOT / 'catalogo.json'))
    ap.add_argument('--site'); ap.add_argument('--build-site')
    ap.add_argument('--validate-site'); ap.add_argument('--exceptions', default=str(ROOT / 'publicacion_excepciones.json'))
    ap.add_argument('--report'); ap.add_argument('--block-on-admission', action='store_true')
    ap.add_argument('--allow-missing-index', action='store_true', help='solo entornos mínimos de prueba; en producción NO usar')
    ap.add_argument('--reference-info', help='referencia.json de published_reference.py (se incorpora al informe)')
    ap.add_argument('--expect-catalog-sha256'); ap.add_argument('--expect-index-sha256')
    ap.add_argument('--identity-manifest', help='manifiesto de identidades publicadas (el workflow de despliegue pasa reference/identity-manifest.json.gz; si se indica y no se puede leer, bloquea)')
    ap.add_argument('--root', default=str(ROOT), help='raíz del repositorio (semilla del índice); solo pruebas')
    args = ap.parse_args(argv)
    root = Path(args.root)
    if args.validate_site:
        report = validate_index_and_checklists(args.validate_site, Report(), root / 'importaciones/app_catalog_index_v125.json',
                                               require_index=not args.allow_missing_index)
        for flag, name, label in ((args.expect_catalog_sha256, 'catalogo.json', 'catalogo'), (args.expect_index_sha256, 'catalog-index.json', 'indice')):
            if flag:
                target = Path(args.validate_site) / name
                actual = hashlib.sha256(target.read_bytes()).hexdigest() if target.exists() else None
                if actual != flag:
                    report.block(f'artefacto_distinto_del_que_supero_las_guardas_{label}', {'esperado': flag, 'actual': actual})
                else:
                    report.notes.append(f'{name} coincide con el artefacto que superó las guardas ({flag[:12]}…)')
    else:
        if not args.previous:
            ap.error('--previous es obligatorio (o use --validate-site)')
        site = args.site
        build_error = None
        if args.build_site:
            try:
                Path(args.build_site).parent.mkdir(parents=True, exist_ok=True)
                build_candidate_site(root, args.build_site)
                site = args.build_site
            except Exception as exc:  # build_site rechaza catálogos inválidos (ValueError) o falla al leer
                build_error = f'{type(exc).__name__}: {exc}'
        report = evaluate(args.previous, args.candidate, site, root, args.exceptions, args.block_on_admission,
                          args.allow_missing_index, args.identity_manifest)
        if build_error:
            report.block('build_site_rechaza_el_candidato', build_error)
        if args.reference_info and Path(args.reference_info).exists():
            ref = load_json(args.reference_info)
            if ref.get('verified'):
                report.notes.append(f"referencia de lo publicado: commit {ref['reference_commit'][:7]} (despliegue {ref['deployment_id']})")
        if site and report.exit_code == EXIT_OK:
            emit_artifact_hashes(args.candidate, site)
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
