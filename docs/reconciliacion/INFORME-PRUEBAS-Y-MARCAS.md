# Informe de pruebas y conservación de marcas — rama de reconciliación

Entorno: Linux, Python 3.12, Node, Chromium sin cabeza; **sin red real, sin Supabase, sin datos personales, sin dispositivo Android**. Las marcas son simuladas.
Código de la app: el de la APK 1.27 LAB (`checklist-policy.js`, `app.js`) vía `MISCARTAS_APP_DIR`; ese código no está en este repositorio.

## Resultados
| Comprobación | Resultado |
|---|---|
| Las 222 pruebas previas | 222 de 222 correctas, tanto antes de tocar nada como después (con la app: 0 omitidas; sin ella: 5 omitidas, las que necesitan el código de la app) |
| Pruebas nuevas | 48: 40 en `tests/test_reconciliation.py` y 8 en `tests/test_reconciliation_app.py` |
| Suite completa | **270 de 270 correctas** con la app (`MISCARTAS_APP_DIR=… python -m unittest discover -s tests`); sin la app 257 correctas y 13 omitidas |
| `validate_catalog.py` | OK: 1.211 colecciones, 71.819 cartas |
| `simulate_update.py` (modelo de admisión) | 1.141 fragmentos: 1.141 con las mismas identidades, 0 rechazados (antes: 20 rechazados) |
| Lógica real de la app: `compatible` y `canReplaceChecklist` | 112 de 112 aceptadas. Control negativo: con el catálogo v28 la app rechazaba exactamente las 20 |
| `publish_gate.py --build-site` (v28 → reconciliado, con manifiesto) | PUEDE PUBLICARSE; 1 aviso: `mixed_number_types_nuevo` en 6 colecciones Panini (el fragmento ya mezclaba `n` numérico y texto) |
| `publish_gate.py` (reconciliado → v28, y v28 → v28) | BLOQUEA: ids, colecciones y cartas perdidas |
| Prueba extremo a extremo (`tools/e2e_app_remote.cjs`, Chromium, red simulada) | E2E OK: descarga con hash, actualización con marca conservada y modo degradado |
| Sitio construido antes/después | `catalog-index.json` y `checklists/` idénticos byte a byte; `catalogo.json` +4,1 MB |

## Conservación de marcas (lógica real de la app)
Para cada una de las 112 colecciones: una marca simulada en **cada** carta, pendiente y variante, tras la migración de la app con el catálogo reconciliado.
Resultado: estado idéntico (ninguna clave creada, borrada ni alterada) y `owned`/`count` idénticos antes y después.
Para las 20: los contadores con la lista reconciliada igualan a los de la lista almacenada del APK.

## Activación futura de los alias T1 (simulada, no activa)
| Escenario | Resultado |
|---|---|
| Solo marcas en ids antiguos (422) | `owned` 422 y `count` 422 antes y después; claves antiguas intactas; 121 marcas copiadas a ids nuevos |
| Marca antigua (qty 1) y nueva (qty 3) en 10 destinos | no se suman: se conserva la nueva y se marca `needsReview` |
| Solo marcas nuevas | estado idéntico con y sin alias |
| Efecto colateral | 4 avisos de revisión con qty 0 en `limited-el-3…6` (regla `reviewLegacyId` de la app); no cambia contadores |

## Actualizador automático
Probado en `tests/test_reconciliation.py::AutomaticUpdaterTests` y `RegressionAgainstPublishedTests`:
`merge_verified` acepta íntegras 6 de 8 colecciones Panini y rechaza 2 por identificadores ambiguos (no degrada); rechaza fuentes más cortas en las 8;
`tcg_catalogs.publish` rechaza fuentes que quitan cartas; la guarda con manifiesto bloquea sustituir una lista completa por la antigua (8 colecciones),
quitar un solo id (cartas y pendientes), quitar una variante, quitar una colección y sustituir un id por un alias.

## Límites
- No se ha ejecutado ninguna Action ni se ha desplegado; el comportamiento real de `deploy.yml` (manifiesto en el workflow) solo se probó localmente.
- Sin prueba en el ASUS ROG Phone 6: **Android no validado**. No se ha probado auth/sincronización real.
- La lógica de la app es la de la 1.27 LAB; no se ha probado con la 1.25 instalada.
- Los contrastes con fuentes externas son los de `FUENTES-Y-VERIFICACION.md`; varias colecciones quedan en nivel C o D.
