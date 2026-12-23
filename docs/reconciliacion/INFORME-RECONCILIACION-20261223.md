# Informe de reconciliación del catálogo — 2026-12-23

## Resumen
`catalogo.json` estaba por detrás de los fragmentos de checklist que ya llevan las APK instaladas (extraídos de la APK 1.27).
Esta rama lo **sube** al nivel de los fragmentos sin quitar ni renombrar ningún identificador:

| | Antes (v28 publicado) | Después |
|---|---|---|
| Colecciones | 1.119 | 1.211 (+92 Pokémon `pokemon-tcgdex-*`) |
| Cartas (`cards`) | 57.017 | 71.819 (+14.802) |
| Registros pendientes (`pendingCards`) | 0 | 1.106 (7 colecciones Panini; son los ids antiguos que la APK ya conservaba) |
| Colecciones que la app rechazaría al actualizar | 20 | 0 (1.141 de 1.141 fragmentos aceptados) |
| Tamaño de `catalogo.json` | 15,4 MB | 19,5 MB (+4,1 MB) |

Las 20 colecciones pasan de 4.545 a 8.480 registros (7.374 cartas + 1.106 pendientes). `catalog-index.json` y los 1.141 fragmentos
publicados son **byte a byte idénticos** antes y después (la reconciliación solo cambia `catalogo.json`).

## Cómo se ha reconciliado
- `scripts/reconcile_catalog.py` (determinista, idempotente, `--check`): para las 20 colecciones toma `cards` y `pendingCards`
  del fragmento publicado; para las 92 añade la colección completa al final. Aborta si algún id o variante existente no estuviera en el fragmento.
- **Campos de identidad intactos** en las 1.119 colecciones originales: `id`, `name`, `season`, `brand`, `category`, `country`, `cover`,
  `official_url`, `source` (comprobado contra `reference/protected-fields-v28.json`). Las 1.099 colecciones no reconciliadas son idénticas byte a byte.
- Campos derivados que sí cambian en las 20: `cards`, `pendingCards`, `card_count`, `expected_note` (el recuento descrito), `checklist_status`, y
  `status` solo cuando era `catalog-only`. Se añaden los metadatos de checklist del fragmento (`checklistVersion`, fuentes, verificación).
- Registros antiguos: los ids «Carta N» y los 422 de Megacracks 2026/27 siguen **solo** en `pendingCards` (con `legacyRecord`/`reviewRetained`);
  no se duplican como cartas reales y la app no los cuenta (`ChecklistPolicy.legacyRecord`).
- Las 92 nuevas no llevan `public_checklist_*` ni `bundled_checklist` (el índice semilla ya las referencia; mismo criterio que las 1.049 ya existentes).
- **Alias**: ninguno activado. `cardAliases` queda como estaba en todas las colecciones.

## Guardas añadidas (puntos 7, 13)
- `reference/identity-manifest.json.gz`: 1.211 colecciones y 72.925 identificadores (cartas, pendientes, variantes) del catálogo v28 **y** de los
  fragmentos de las APK. Solo crece (`identity_manifest.py build --extend`).
- `scripts/publish_gate.py --identity-manifest …` (ya pasado en `deploy.yml`): bloquea cualquier candidato que pierda una colección, un id o una
  variante publicados, **aunque `--previous` sea una versión antigua**. Un alias no sustituye al id antiguo (la app no consulta alias al admitir).
- Cadena del actualizador: `merge_verified` y `tcg_catalogs.publish` ya rechazan fuentes más cortas y conservan `pendingCards`/`reviewRetainedIds`/`cardAliases`
  (probado sobre las colecciones reconciliadas). La guarda del manifiesto es la red final antes de confirmar y desplegar.
- Control negativo: con lo «publicado» = v28 y candidato = v28 (el actualizador regenerando las listas antiguas) la guarda **bloquea** (92 colecciones y
  ids de las 20); con candidato = catálogo reconciliado pasa.

## Defecto encontrado en mi rama anterior y corregido aquí
Al ejecutar la guarda completa (`--build-site`) sobre `fix/catalogo-integracion-20261223`, **bloqueaba** por `indice_o_checklists_invalidos: sin_cartas`
en 27 fragmentos que solo tienen `pendingCards` (p. ej. `panini-hello-kitty-friends-2025`). La app los acepta (`cards ∪ pendingCards` no vacío en
`public-catalog.js` y `checklist-store.js`); la guarda aplicaba la regla de colecciones nuevas. Esa rama, tal como está publicada, **no habría superado la guarda en el
primer despliegue**. Aquí `publish_gate.py` valida esos fragmentos con la regla de la app. La rama anterior no se ha modificado.

## Investigación
**Megacracks 2025/26: 86 frente a 92 BIS.** El PDF oficial de Panini (3.ª edición) lista 86 BIS. Las 86 del fragmento (sección «Base») coinciden una a una por
número y jugador, con una errata del fragmento: `314 BIS` figura como «Ahien Muñoz» y el PDF dice «Aihen Muñoz». Las 6 restantes (`24, 85, 97, 203, 277, 363 BIS`)
están en una sección «Last Moment» que **no existe en el PDF** y de la que no hay respaldo oficial: **sin verificar**. Se conservan (podrían tener marcas). Detalle en
`megacracks_2526_bis_92_vs_86.csv`.

**Megacracks 2026/27 y series Power.** Panini enlaza solo la checklist de la **3.ª edición** (`Checklist_MGK2026-27-lq-3a-2.pdf`, descubierto en la página oficial); el
visor de esta sesión no pudo abrirla ni el de la 2.ª edición, por lo que **no hay contraste con el PDF oficial**. Lo que sí consta: Panini (lanzamiento) cifra 18 Élite Power,
9 Enjoy Power, 18 Zona VIP Power, 9 Special One Black y 3 Gold; el listado por ediciones de De Cromos con JR suma las «nuevas» de la 3.ª edición (+3 Élite, +3 Enjoy, +3 Zona VIP,
+2 Special One Black, +1 Gold) y da 54 / 89 / 21 / 27 / 15 / 9 / 2 por series, que **cuadra exactamente** con el fragmento (Élite 21, Enjoy 12, Zona VIP 21, Master Rookie 21 + 4 Power,
Stars On 27 + 27 Power, Special One Black 11, Gold 4, Champions 4, Limitada 9, Just 25 2). Es consistencia entre fuentes de terceros y el fragmento, no verificación oficial.
El total de la 3.ª edición varía según la fuente de terceros (65, 96 y 102 cartas): no se pudo resolver.

## Alias (puntos 10-12)
- `aliases_megacracks_2627.json`: 121 alias T1 (n + jugador + sección equivalente, candidato único), marcados «PROPUESTA NO ACTIVA». T2 (15) en `alias_T2_para_revision_manual.csv`; T3 (286 «Carta N») sin alias.
- Con la lógica real de la app: activarlos no duplica `owned` ni `count`, conserva todas las claves antiguas y no suma marca antigua + nueva (se conserva la nueva y se marca `needsReview` si difieren).
  **Efecto colateral conocido:** al copiar la marca a `el-3…el-6`, la regla `reviewLegacyId` de la app crea 4 avisos de revisión con cantidad 0 en `limited-el-3…6` (no cambia ningún contador).

## Qué NO se ha hecho
No se fusionó `main`, no se desplegó, no se modificó la APK, Supabase ni las dos ramas anteriores, no se eliminó ningún id, no se ejecutó ninguna Action (este repositorio solo tiene `deploy.yml`, que se dispara únicamente en `main`, manualmente o por cron: empujar esta rama no activa nada) y no se inició la 1.28.

## Decisiones para el propietario
1. ¿Corregir la errata `Ahien → Aihen` (no cambia ids)? Propuesta: sí, en una rama aparte.
2. Las 6 BIS «Last Moment»: conservarlas marcadas como sin verificar hasta localizar su fuente.
3. +4,1 MB en `catalogo.json`: decidir si importa para datos móviles antes del despliegue.
4. Las 5 sets promocionales (`smp`, `svp`, `swshp`, `tk-sm-l`, `tk-sm-r`) listan menos cartas que las declaradas por TCGdex (46 menos en total; la cifra «47» de un informe anterior era un error de suma): sin resolver, sin efecto en marcas.

## GO / NO-GO
- **GO** para revisión independiente de esta rama y para una prueba en un móvil real con la APK actual sobre esta lista (APK sin cambios).
- **NO-GO** para fusionar o desplegar hasta: autorización expresa; primera ejecución manual vigilada del workflow; prueba real en el ASUS ROG Phone 6 (no realizada: Android **no validado**).
- **NO-GO** para activar alias T1 sin contraste con el PDF oficial; T2/T3 sin evidencia.
