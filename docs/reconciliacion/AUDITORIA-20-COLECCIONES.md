# Auditoría de las 20 colecciones rechazadas (y de los 92 fragmentos)

Informe de diagnóstico previo a la reconciliación (2026-12-23). Versión interactiva: https://claude.ai/artifact/GGXnJP5bPoccdsQYZt4RV6

## Veredicto
Ninguna carta eliminada y ningún id cambiado. `catalogo.json` era la lista antigua e incompleta; el fragmento de la APK 1.27 es la más reciente. La app rechazaba sustituir el fragmento por `catalogo.json` (conservando listas y marcas), por lo que el despliegue no ponía en riesgo marcas; era deuda de contenido.

## Recuento (APK 1.27 frente a `catalogo.json` v28)
APK 8.480 registros (cartas + pendientes) · `catalogo.json` 4.545 · coinciden 4.545 · ausentes 3.935 · nuevos 0 · duplicados 0 en ambos lados. Detalle por colección: `recuentos_antes_despues.csv`; carta a carta: `diferencias_20_colecciones.csv`.

## Causas
| Categoría | Registros | Dónde |
|---|---|---|
| Cartas eliminadas | 0 | — |
| Cambio de identificador | 0 en 19; 1 renumeración (Megacracks 26/27) | los 422 ids antiguos se conservan como pendientes |
| Ficha vacía en `catalogo.json` | 2.291 | las 12 de Pokémon (`cards: []`) |
| Fichas BIS ausentes | 551 | 8 de Panini |
| Series especiales/limitadas ausentes | 487 | 8 de Panini |
| Paralelas «P» como cartas aparte | 85 | Megacracks 26/27 |
| Otras cartas ausentes | 521 | 8 de Panini |
| Marcadores «Carta N» retenidos como pendientes | 970 | 7 de Panini |
| Ids antiguos con nombre retenidos como pendientes | 136 | Megacracks 26/27 |

Nomenclatura: las cartas añadidas de 2020/21 y 2021/22 llevan ids con hash; de 2022/23 en adelante, ids legibles (`…-21bis`, `…-p1`). Conviven sin colisión. Variantes: solo Adrenalyn 2020/21 usa `parallels` dentro de la carta; el resto modela las paralelas como cartas aparte.

## Megacracks 2026/27
`catalogo.json`: 422 cartas (`megacracks-2627-N`, 286 «Carta N»). Fragmento (versión 23, verificado 2026-10-28): 716 cartas con ids nuevos (`el-1`, `base-100`, `starp-445`…) en tres ediciones (530 + 94 + 92) y las 422 antiguas como `pendingCards` («Referencia antigua sin equivalencia comprobada. La marca se conserva.»). De esas 422: 121 coinciden exactamente (n, jugador, serie) con una carta nueva (T1), 15 tienen nombre pero el mismo número apunta a otro jugador (T2) y 286 no tienen jugador (T3).

## Los 92 fragmentos
92 sets `pokemon-tcgdex-*` (30.º aniversario … Black & White), 11.973 cartas, fuente TCGdex. Coherentes (card_count = cartas, ids únicos, sin solapes). Nunca estuvieron en `catalogo.json` (16 versiones, 5-oct a 4-dic): solo en el índice semilla del commit `6cfbd12`. El generador no está en el repositorio.

## Filtros de Actions (rama `fix/actions-optimization`)
De 4.433 archivos rastreados solo 27 quedan fuera del filtro de `ci.yml` (18 de `RECOVERY/`, 7 de `docs/`, `README.md`, `SOURCE_IMPORT.md`). Ninguna prueba, script ni workflow los lee. Simulación de las reglas de GitHub, no una ejecución.

## Reparación propuesta → implementada en esta rama
R1 guarda de no regresión de ids (implementada: manifiesto + `publish_gate`) · R2 reconciliar `catalogo.json` desde los fragmentos (implementada) · R3 alias T1/T2/T3 (T1 como propuesta no activa) · R4 prueba de marcas con la lógica real de la app (implementada) · R5 orden y reversión: `git revert` del commit de reconciliación.
