# Integración controlada del catálogo — 2026-12-23

Rama: `fix/catalogo-integracion-20261223` (desde `main` @ `8724a98`). **No fusionada con main. Sin despliegue.**

## Qué contiene (en orden de historial)
1. Fusiones `--no-ff` de las PR #3, #4, #5 y #6 (esta última sobre #3–#5 ya integradas: la suma de líneas añadidas, 2 309, coincide con 315+430+206+1 358, sin duplicados).
2. Parches 0001 (publicar fragmentos + prueba de disponibilidad), 0002 (reintento de Pages) y 0003 (la prueba de la PR #6 admite `continue-on-error` solo en el paso de despliegue), aplicados con `git am` y conservados además en `docs/auditoria-parches/`.
3. Ajuste del reintento (ver más abajo) y sus pruebas.
4. `checklists/`: 1 141 fragmentos + `SHA256SUMS`.
5. `scripts/simulate_update.py`, `tests/test_publication_conservation.py`, `tools/e2e_app_remote.cjs`.

## Origen de los fragmentos (fuentes verificadas)
APK `Mis_Cartas_1_27.apk` (SHA-256 `a72d345a…1eb1602`, el mismo del informe de importación). Su `assets/public/catalog/public/index.json` es idéntico al índice semilla del repositorio (1 205 entradas). De sus 1 157 archivos `checklists/*.json` se copian los 1 141 que el índice construido referencia; **0 hashes distintos** frente a `public_checklist_sha256`. Los otros 16 archivos del APK (2 ediciones sustituidas por edición en línea —Mundial 2026 y Daima— y 14 sin referencia) no se publican. `checklists/SHA256SUMS` permite recomprobarlos (`cd checklists && sha256sum -c SHA256SUMS`).

## Reintento de Pages (punto 5)
- Primer despliegue: `continue-on-error: true` solo en ese paso (id `deployment`).
- Si falla: espera 45 s y **un** segundo `deploy-pages` (id `deployment_retry`) **sin** `continue-on-error`: si también falla, el trabajo y la ejecución terminan en rojo. Es el último paso del trabajo.
- URL del entorno: `page_url` del primer intento o, si no existe, del reintento.
- Pruebas (`DeployRetryDoesNotHideDefinitiveFailureTests`): solo el primer despliegue puede tener `continue-on-error`; el reintento solo corre tras fallo del primero y no lo tiene; exactamente dos despliegues y el segundo es el último paso; la URL cae al reintento. La prueba de la PR #6 impide `continue-on-error` en las guardas y en `detect-updates`.
- Límite: no se ha podido ejecutar el workflow (sin ejecuciones facturables ni despliegue); la lógica se validó con YAML y pruebas estructurales, no en GitHub.

## Resultados
| Comprobación | Resultado |
|---|---|
| Suite completa | **222 pruebas OK** (209 previas + 4 de reintento + 9 de conservación), 5 omitidas sin el código de la app; **222 OK, 0 omitidas** con `MISCARTAS_APP_DIR` (lógica real `ChecklistPolicy`/`canReplaceChecklist` de la 1.27 LAB) |
| Sitio completo en local | 1 211 entradas de índice; 1 147 fragmentos (1 141 del repositorio + 6 colecciones nuevas generadas por la PR #5) |
| Referenciados que existen en el sitio | 1 147 de 1 147 (100 %), ruta `checklists/<id>-<sha[:16]>.json`, SHA-256 correcto, id/edición/`card_count`/ids de carta únicos |
| Identificadores | 1 205 del índice semilla presentes (0 ausentes), orden relativo igual, 6 nuevos añadidos; solo Mundial 2026 y Daima cambian de hash (edición en línea, ya conocido) |
| Catálogo vs versiones anteriores | `catalogo.json` idéntico entre `edeed8d9` y `main`; 0 colecciones, cartas ni variantes perdidas |
| Simulación de actualización (fragmento publicado → `catalogo.json`) | 1 029 con las mismas identidades; 0 aceptadas con pérdida de claves de marcas (cartas y variantes `_p_i`); **20 rechazadas** por la política de la app (que conserva la lista guardada y las marcas); 92 fragmentos sin colección en `catalogo.json` (conservados por el índice) |
| E2E con la app real en Chromium (12 colecciones remoto-primero) | 0 × 404, hash correcto, cartas = `card_count`; actualización con carta nueva llega sin APK nueva y conserva marcas; con fragmento ausente se conserva la lista y la marca. Código 1.27 LAB (`5473e13`) y rama con corrección `publicUpdatePending` |

### Las 20 colecciones rechazadas (decisión del propietario, no se tocan)
`catalogo.json` ya no contiene algunos ids de carta que sí tienen los fragmentos publicados del APK (p. ej. `panini-megacracks-2627`, `pokemon-sv-*`, `panini-adrenalyn-laliga-2021`). No es pérdida de datos: los usuarios siguen con su lista y marcas y el índice sigue apuntando al fragmento del APK. Pero esas colecciones no recibirán la lista nueva hasta que se publique con alias o se decida el contenido (fase B de contenido). **No se cambia ningún identificador.**

## Medidas (punto 14)
| | main | rama | Δ |
|---|---|---|---|
| Sitio (bytes) | 17 214 889 | 30 351 996 | +13,1 MB (+76 %) |
| Archivos | 10 | 1 157 | +1 147 |
| Artefacto Pages (zip) | 2,44 MB | 4,87 MB | +2,43 MB |
| Repositorio (checklists, tar.gz) | — | 1,65 MB | +1,65 MB |
| Construcción del sitio | 0,28 s | 0,38 s | +0,1 s |
| Suite de pruebas | — | ≈ 12 s | — |
Pages admite 1 GB: uso < 3 %. La subida/despliegue de 2,4 MB adicionales no es apreciable frente a los 6–11 s del despliegue actual; el reintento añade 45 s solo si el primer intento falla. Repositorio público: sin coste de minutos.

## Compatibilidad
- **1.27 LAB**: comprobada en Chromium con el código real (ver E2E). **No** probada en Android.
- **1.25**: sin APK; **no validada**. La política de admisión se probó con el código de 1.27, que es la que modela `catalog_stability.py`.
- Dispositivo físico (ASUS ROG Phone 6): **no validado**.

## GO / NO-GO
- **GO** para abrir PR de esta rama hacia `main` y revisar.
- **NO-GO** hasta tener autorización explícita para: (a) fusionar, (b) un primer despliegue manual vigilado (`workflow_dispatch`), (c) comprobar tras él que `https://miguelarcejemio-oss.github.io/mis_cartas_catalogo/checklists/…` responde 200 con los hashes.
