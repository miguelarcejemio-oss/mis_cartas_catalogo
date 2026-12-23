# Publicación supervisada y reversión

> Nada de esto se ha ejecutado. Requiere autorización expresa del propietario. Las ejecuciones de Actions son facturables.

## Antes
1. Revisión independiente de la rama `fix/catalogo-candidata-20261223` (diff frente a `ade6180` y a `main`).
2. `MISCARTAS_APP_DIR=…/www python3 -m unittest discover -s tests` → 286 OK; `reconcile_catalog.py --check`; `identity_manifest.py check`.
3. Guardas locales: `publish_gate.py --previous <publicado> --candidate catalogo.json --identity-manifest reference/identity-manifest.json.gz --build-site DIR` → «PUEDE PUBLICARSE».
4. Prueba en el móvil con la copia web (ver `PRUEBA-ROG-PHONE-6.md`) y, idealmente, copia de seguridad del JSON de marcas del usuario.
5. Elegir hora: el cron es `17 */6 * * *` UTC (00:17, 06:17, 12:17, 18:17). Fusionar **≥ 30 min después** de uno para evitar solaparse (grupo de concurrencia `pages`).

## Publicación (el propietario, a la vista)
1. Abrir PR candidata → `main`; esperar revisión. Fusionar con *merge commit* (así hay un único commit que revertir).
2. La fusión dispara `deploy.yml`. Vigilar: `gh run watch` → `detect-updates` (guardas con manifiesto) → `deploy`. Si las guardas bloquean, **no se publica nada** y lo publicado se conserva.
3. Con el despliegue terminado: ejecutar `verify_published.py --base-url … --expect-fragments 1147 --expect-collections 1211 --with-catalog` (ver `VERIFICACION-HTTP-SHA256.md`). Esperado: CORRECTO.
4. Abrir la app (copia web o móvil) y comprobar una colección con marcas, una añadida y una nueva Pokémon TCGdex.
5. Pausa de seguridad: observar la siguiente ejecución programada (≤ 6 h).

## Reversión
**Pausar** (inmediato, no cambia el contenido): `gh workflow disable "Deploy Mis Cartas Catalog"` detiene nuevas publicaciones (incluidas las programadas); `enable` lo reactiva.

**Reversión hacia delante (la que pasa las guardas, minutos):** si falla un fragmento o una corrección, publicar un commit que restablezca el fragmento anterior (los fragmentos antiguos se conservan en `checklists/superseded/`) mediante `importaciones/checklist_overrides.json` y subir `checklistVersion`. Probado: la guarda lo acepta (`tests/test_candidate.py::Rollback`).

**Retorno completo al catálogo anterior (v28): bloqueado a propósito.** `git revert` del merge produciría un catálogo con 92 colecciones y miles de cartas menos que lo publicado; las guardas (`removed_collections`, `dropped_cards`, manifiesto) lo rechazan (comprobado en test y simulación) y `deploy.yml` no pasa `--exceptions`. No se ha preparado ningún atajo para saltarse esa protección porque debilitaría la prioridad absoluta (conservar colecciones y marcas). Si algún día hiciera falta, requiere un cambio revisado del workflow y la autorización expresa del propietario.

**Qué protege al usuario aunque el servidor retroceda:** la app rechaza un catálogo al que le falten identificadores que el usuario ya tiene (`canReplaceChecklist`, «conserva tus registros anteriores») y conserva las marcas.
