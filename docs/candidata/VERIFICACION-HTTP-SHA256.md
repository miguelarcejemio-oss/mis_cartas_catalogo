# Verificar los 1.147 fragmentos tras el despliegue (HTTP + SHA-256)

## Automática (recomendada)
```bash
python3 scripts/verify_published.py \
  --base-url https://miguelarcejemio-oss.github.io/mis_cartas_catalogo/ \
  --manifest reference/identity-manifest.json.gz \
  --expect-fragments 1147 --expect-collections 1211 --with-catalog \
  --report informe-verificacion.json
```
Comprueba, para cada entrada del índice con fragmento: nombre `<id>-<hash16>.json` coherente con el hash, **HTTP 200**, **SHA-256 del cuerpo = `public_checklist_sha256`**, `id` y `card_count` correctos, identificadores únicos, `pending_count`/`legacy_count` y `checklistVersion` iguales a los del índice; y que **ningún identificador del manifiesto** (1.211 colecciones, 72.925 ids) falte, incluido `catalogo.json` si se pide `--with-catalog`.
Código de salida: **0** correcto · **1** discrepancias · **2** no se pudo comprobar (red, índice ilegible). Ante 1 o 2 aplicar la reversión del procedimiento.
Ejecución local previa (sitio candidato construido): `--site DIR` en lugar de `--base-url` → «1.147 fragmentos, CORRECTO».

## Manual independiente (sin nuestro script)
```bash
B=https://miguelarcejemio-oss.github.io/mis_cartas_catalogo
curl -fsS "$B/catalog-index.json?v=$(date +%s)" -o index.json
python3 - <<'PY' > lista.txt
import json
for e in json.load(open('index.json'))['collections']:
    if e.get('public_checklist_file'): print(e['public_checklist_sha256'], e['public_checklist_file'])
PY
wc -l lista.txt                                   # debe ser 1147
while read h f; do
  s=$(curl -fsS "$B/$f" | sha256sum | cut -d' ' -f1)
  [ "$s" = "$h" ] || echo "DISTINTO $f"
done < lista.txt
echo hecho
```
Los hashes de referencia son los del propio índice y los de `checklists/SHA256SUMS` del repositorio (ese archivo no se publica en el sitio).
Referencia esperada de la candidata: `catalogo.json` sha256 `61dd6f06bbfb56e19e1c1e5c1f58a237d2f7367ac926c4cfa3d29bb66556bbeb`, `catalog-index.json` sha256 `5060207355941f7cdd2647084f7cd46e2675fcf03c7a993ff3cc2960c549bcaf` (construcción determinista del commit candidato; si cambia el commit, cambian).
