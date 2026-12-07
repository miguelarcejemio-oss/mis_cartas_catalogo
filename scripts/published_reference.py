"""Identifica y VERIFICA el commit del último despliegue exitoso: la referencia de «lo publicado».

Por qué no basta `HEAD` ni el `sha` del despliegue:
  * `HEAD` puede contener un commit que se confirmó pero cuyo despliegue falló (no es lo publicado).
  * El `sha` que GitHub registra en un despliegue de Pages es el commit con el que ARRANCÓ el job, no el
    commit que se publicó: el job confirma un commit del bot y luego publica `main`, así que el contenido
    publicado es el del commit siguiente (comprobado en el historial real: 90edea5 se confirmó a las 08:13:51
    y el despliegue de las 08:13:57 se registró con el sha f4021b8).
Por eso la referencia se verifica por CONTENIDO: se toma el último despliegue con estado `success`, se
comprueba que su commit existe y es ancestro de HEAD, y entre ese commit y HEAD se busca el commit cuyo
`catalogo.json` coincide byte a byte (SHA-256) con el `catalogo.json` que sirve GitHub Pages. Si algo de eso
falla (sin despliegues, API no disponible, sitio inaccesible, ningún commit coincide) NO se asume equivalencia
con HEAD: se sale con código 2 y la publicación queda bloqueada.

Solo lee: no modifica datos, catálogo ni historial.

Uso (en el workflow, con `fetch-depth: 0`):
  python scripts/published_reference.py --out "$RUNNER_TEMP/gate/catalogo.publicado.json" \
         --info "$RUNNER_TEMP/gate/referencia.json"
Códigos de salida: 0 = referencia verificada; 2 = no disponible (bloquea).
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

ENVIRONMENT = 'github-pages'
MAX_DEPLOYMENTS = 30       # despliegues revisados hacia atrás hasta encontrar uno con éxito
MAX_COMMITS = 200          # commits que tocan catalogo.json entre el despliegue y HEAD
EXIT_OK, EXIT_UNAVAILABLE = 0, 2


class ReferenceUnavailable(Exception):
    """No se pudo identificar/verificar lo publicado. Nunca se sustituye por HEAD."""


# ---------- entrada/salida inyectables (las pruebas no tocan la red ni GitHub) ----------

def github_get(path, token=None, timeout=20):
    request = urllib.request.Request('https://api.github.com' + path, headers={
        'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28',
        **({'Authorization': 'Bearer ' + token} if token else {})})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 (host fijo)
        return json.loads(response.read().decode('utf-8'))


def live_fetch(url, timeout=30):
    if not url.startswith('https://') or '.github.io/' not in url:
        raise ReferenceUnavailable(f'URL de lo publicado no admitida: {url}')
    request = urllib.request.Request(url, headers={'Cache-Control': 'no-cache', 'Pragma': 'no-cache'})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
        return response.read()


class Git:
    def __init__(self, cwd='.'):
        self.cwd = cwd

    def run(self, *args, binary=False):
        done = subprocess.run(['git', *args], cwd=self.cwd, capture_output=True, check=False)
        if done.returncode:
            raise ReferenceUnavailable('git ' + ' '.join(args) + ': ' + done.stderr.decode('utf-8', 'replace').strip())
        return done.stdout if binary else done.stdout.decode('utf-8').strip()

    def is_commit(self, sha):
        return subprocess.run(['git', 'cat-file', '-e', sha + '^{commit}'], cwd=self.cwd, capture_output=True).returncode == 0

    def is_ancestor(self, sha, head):
        return subprocess.run(['git', 'merge-base', '--is-ancestor', sha, head], cwd=self.cwd, capture_output=True).returncode == 0

    def commits_after(self, sha, head, path):
        out = self.run('rev-list', '--reverse', f'{sha}..{head}', '--', path)
        return out.split() if out else []

    def show(self, sha, path):
        return self.run('show', f'{sha}:{path}', binary=True)


# ---------- lógica ----------

def latest_successful_deployment(api_get, repo, environment=ENVIRONMENT, limit=MAX_DEPLOYMENTS):
    """Último despliegue cuyo ESTADO ACTUAL es success (el primer estado de la lista es el más reciente)."""
    try:
        deployments = api_get(f'/repos/{repo}/deployments?environment={environment}&per_page={limit}')
    except Exception as exc:  # 403/404/red: sin permiso `deployments: read` o API caída
        raise ReferenceUnavailable(f'no se pudo consultar los despliegues de {repo}: {exc}') from exc
    if not isinstance(deployments, list) or not deployments:
        raise ReferenceUnavailable(f'{repo} no tiene despliegues en el entorno {environment}')
    for deployment in deployments[:limit]:
        try:
            statuses = api_get(f"/repos/{repo}/deployments/{deployment['id']}/statuses?per_page=10")
        except Exception as exc:
            raise ReferenceUnavailable(f"no se pudo consultar el estado del despliegue {deployment.get('id')}: {exc}") from exc
        if statuses and statuses[0].get('state') == 'success':
            sha = deployment.get('sha')
            if not isinstance(sha, str) or len(sha) != 40:
                raise ReferenceUnavailable(f"despliegue {deployment['id']} sin sha válido")
            return {'id': deployment['id'], 'sha': sha, 'created_at': deployment.get('created_at')}
    raise ReferenceUnavailable(f'ninguno de los últimos {min(limit, len(deployments))} despliegues terminó con éxito')


def pages_catalog_url(repo):
    owner, _, name = repo.partition('/')
    if not owner or not name:
        raise ReferenceUnavailable(f'repositorio inválido: {repo!r}')
    return f'https://{owner.lower()}.github.io/{name}/catalogo.json'


def find_reference(repo, api_get, git, fetch, head='HEAD', catalog_path='catalogo.json'):
    """Devuelve (info, bytes_del_catalogo_publicado). Lanza ReferenceUnavailable si no se puede verificar."""
    deployment = latest_successful_deployment(api_get, repo)
    sha = deployment['sha']
    if not git.is_commit(sha):
        raise ReferenceUnavailable(f'el commit del último despliegue ({sha[:7]}) no está en el historial descargado '
                                   '(¿checkout superficial? use fetch-depth: 0)')
    if not git.is_ancestor(sha, head):
        raise ReferenceUnavailable(f'el commit del último despliegue ({sha[:7]}) no es ancestro de {head}: historial reescrito')
    url = pages_catalog_url(repo)
    try:
        live = fetch(url)
    except ReferenceUnavailable:
        raise
    except Exception as exc:
        raise ReferenceUnavailable(f'no se pudo leer lo publicado en {url}: {exc}') from exc
    live_hash = hashlib.sha256(live).hexdigest()
    try:
        parsed = json.loads(live.decode('utf-8'))
        if not isinstance(parsed.get('collections'), list) or not parsed['collections']:
            raise ValueError('sin colecciones')
    except (ValueError, AttributeError, UnicodeDecodeError) as exc:
        raise ReferenceUnavailable(f'lo publicado en {url} no es un catálogo válido: {exc}') from exc
    later = git.commits_after(sha, head, catalog_path)
    if len(later) > MAX_COMMITS:
        raise ReferenceUnavailable(f'{len(later)} commits entre el despliegue y {head}: demasiados para verificar')
    # Del más reciente al más antiguo: el primero cuyo catalogo.json coincide con lo servido.
    for commit in [*reversed(later), sha]:
        try:
            blob = git.show(commit, catalog_path)
        except ReferenceUnavailable:
            continue
        if hashlib.sha256(blob).hexdigest() == live_hash:
            return ({'deployment_id': deployment['id'], 'deployment_sha': sha, 'deployment_created_at': deployment['created_at'],
                     'reference_commit': commit, 'published_catalog_sha256': live_hash, 'published_url': url,
                     'commits_checked': len(later) + 1,
                     'verification': 'catalogo.json publicado == catalogo.json del commit de referencia (SHA-256)'}, blob)
    raise ReferenceUnavailable(f'lo publicado en {url} (sha256 {live_hash[:12]}…) no coincide con ningún commit entre '
                               f'{sha[:7]} y {head}: no se asume equivalencia con HEAD')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--repo', default=os.environ.get('GITHUB_REPOSITORY'))
    ap.add_argument('--out', required=True, help='dónde escribir el catálogo publicado verificado')
    ap.add_argument('--info', help='informe JSON de la referencia')
    ap.add_argument('--head', default='HEAD')
    args = ap.parse_args(argv)
    info = {'verified': False}
    try:
        if not args.repo:
            raise ReferenceUnavailable('falta --repo / GITHUB_REPOSITORY')
        token = os.environ.get('GITHUB_TOKEN') or os.environ.get('GH_TOKEN')
        found, blob = find_reference(args.repo, lambda p: github_get(p, token), Git(), live_fetch, args.head)
        Path(args.out).write_bytes(blob)
        info = {'verified': True, **found}
        message = (f"Referencia de lo publicado VERIFICADA: commit {found['reference_commit'][:7]} "
                   f"(despliegue {found['deployment_id']}, sha registrado {found['deployment_sha'][:7]})")
        code = EXIT_OK
    except ReferenceUnavailable as exc:
        Path(args.out).unlink(missing_ok=True)  # que nadie compare contra un fichero obsoleto
        info['error'] = str(exc)
        message = f'REFERENCIA NO DISPONIBLE: {exc}\nSe bloquea la publicación; no se asume equivalencia con HEAD.'
        code = EXIT_UNAVAILABLE
    print(message)
    if args.info:
        Path(args.info).write_text(json.dumps(info, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    summary = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary, 'a', encoding='utf-8') as fh:
            fh.write('### Referencia de lo publicado\n```\n' + message + '\n```\n')
    return code


if __name__ == '__main__':
    sys.exit(main())
