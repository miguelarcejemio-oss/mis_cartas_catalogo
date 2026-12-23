#!/usr/bin/env python3
"""Prepara una COPIA WEB de la app que lee el catálogo candidato desde localhost.

No toca la APK instalada, ni el catálogo de producción, ni el repositorio de la app: copia `www` a un directorio
temporal, cambia la constante CATALOG_URL de la copia y coloca el sitio candidato al lado.
En el ROG Phone 6: `adb reverse tcp:8765 tcp:8765` y abrir http://localhost:8765/app/ en Chrome (contexto seguro).
El origen es distinto del de la APK, así que no comparte ni modifica sus datos.
Uso: staging_web.py --app-www RUTA/www --site RUTA/sitio_candidato --out DIR [--port 8765] [--serve]
"""
import argparse, functools, http.server, re, shutil, socketserver, sys
from pathlib import Path

PRODUCTION = "https://miguelarcejemio-oss.github.io/mis_cartas_catalogo/"


def build(app_www: Path, site: Path, out: Path, port: int) -> Path:
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(site, out)
    app = out / "app"
    shutil.copytree(app_www, app)
    js = app / "app.js"
    text = js.read_text(encoding="utf-8")
    pattern = re.compile(r"const CATALOG_URL='" + re.escape(PRODUCTION) + r"catalogo\.json';")
    if len(pattern.findall(text)) != 1:
        raise SystemExit("No se encontró exactamente una constante CATALOG_URL de producción; la app cambió, revisar a mano")
    js.write_text(pattern.sub(f"const CATALOG_URL='http://localhost:{port}/catalogo.json';", text), encoding="utf-8")
    (out / "LEEME-STAGING.txt").write_text(
        "COPIA DE PRUEBA. No es la app instalada.\n"
        f"Catálogo: http://localhost:{port}/catalogo.json (sitio candidato en esta carpeta).\n"
        f"adb reverse tcp:{port} tcp:{port}  ->  Chrome del móvil: http://localhost:{port}/app/\n", encoding="utf-8")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--app-www", required=True, type=Path)
    ap.add_argument("--site", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--serve", action="store_true")
    a = ap.parse_args(argv)
    out = build(a.app_www, a.site, a.out, a.port)
    print(f"Preparado en {out}")
    if a.serve:
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(out))
        with socketserver.TCPServer(("127.0.0.1", a.port), handler) as srv:
            print(f"Sirviendo en http://localhost:{a.port}/app/ (Ctrl+C para parar)")
            srv.serve_forever()


if __name__ == "__main__":
    sys.exit(main())
