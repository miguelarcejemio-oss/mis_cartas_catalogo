# Rama candidata `fix/catalogo-candidata-20261223` — informe y veredicto

Base: `ade6180` (reconciliación) + integración de `main` `63fd097`. No se ha fusionado `main`, ni desplegado, ni tocado Supabase, ni generado APK, ni lanzado Actions.

## Objetivos
1. **Cambios de `main` tras `8724a98`**: dos commits automáticos (`19dfcf7`, `63fd097`) que solo tocan `catalog-health.json` y `portadas/*`. `catalogo.json` de `main` es idéntico al anterior. Dato a vigilar: el descubrimiento pasó de 1.308 a 743 colecciones encontradas (variación transitoria de fuente; no afecta a identificadores).
2. **Integración**: `git merge --no-ff origin/main` sin conflictos; `reconcile --check` y manifiesto siguen correctos.
3. **Errata**: «Ahien Muñoz» → «Aihen Muñoz» en `panini-megacracks-2526` (314 BIS, PDF oficial Panini) y, por ser el mismo jugador y equipo, en `panini-megacracks-2021` (259 BIS; sin checklist oficial de 2020/21 → **confirmar**). Identificadores intactos; solo cambia `player` (test); `checklistVersion` +1; fragmentos nuevos con hash nuevo (`…2526-5ab9cd385128e9de`, `…2021-3040f1e2750ec083`); los antiguos se conservan en `checklists/superseded/`; superposición en `importaciones/checklist_overrides.json`; `scripts/apply_shard_corrections.py` es idempotente.
   **Informado, no cambiado** (no aprobado): `panini-megacracks-2324` tiene «Aihen Muñóz» con tilde incorrecta.
4. **Coherencia catálogo ↔ índice ↔ fragmentos**: 1.211 colecciones; 1.147 con fragmento; para los 1.147 el conjunto de ids (cartas + pendientes) y el número de cartas coinciden con `catalogo.json`; 64 entradas sin fragmento (sin cartas). 0 discrepancias.
5. **Cómo carga la app**: índice pequeño + fragmentos bajo demanda y en caché; `catalogo.json` completo solo como último recurso. Ver `CONSUMO-DE-DATOS.md`.
6. **Consumo**: primera apertura ≈ 115 KiB gzip por petición de índice (802 KiB sin comprimir), aperturas sin cambios igual, 0 fragmentos; añadir una colección ≈ 2,6 KiB gzip; actualizar una colección = un fragmento. Estimación en Chromium, **no** en el móvil.
7. **Probar en el ROG Phone 6**: la app instalada no admite cambiar el catálogo (URL fija); sí una **copia web** (`tools/staging_web.py`) por `adb reverse`. No valida Android. Ver `PRUEBA-ROG-PHONE-6.md`.
8. **Pruebas**: 284 + 2 = **286** (270 anteriores + 16 nuevas), todas OK con la app; sin app 273 OK + 13 omitidas. E2E Chromium OK. Guardas: «PUEDE PUBLICARSE». `verify_published.py` sobre el sitio construido: 1.147 fragmentos, CORRECTO.
9. **Procedimiento de publicación y reversión**: `PROCEDIMIENTO-PUBLICACION-Y-REVERSION.md`. La reversión completa a v28 por la tubería está **bloqueada por las guardas a propósito**; sí hay pausa inmediata y reversión hacia delante.
10. **Verificación HTTP + SHA-256**: `VERIFICACION-HTTP-SHA256.md` y `scripts/verify_published.py` (con pruebas de mutación: fragmento alterado o ausente → fallo).
11. **Protección de 1.211 colecciones**: manifiesto de identidades (72.925 ids) comprobado sobre `catalogo.json` y sobre el sitio construido; ningún id perdido.

## Hallazgo que condiciona la expectativa
La APK instalada **no mostrará** la errata corregida (listas empaquetadas en la APK con «Ahien»); sí lo hará una futura APK. No bloquea: los datos y marcas quedan a salvo.

## Cartas promocionales Pokémon ausentes (no bloquea)
La cifra era **46**, no 47 (suma: 8 + 9 + 6 + 12 + 11; la «47» de un informe anterior era un error de suma, corregido en la documentación). `docs/reconciliacion/promos_pokemon_ausentes.csv` lista cada número: **28 confirmadas** por fuentes públicas independientes (Bulbapedia, pokecardex, pokellector, TCDb, etc.) y **18 sin confirmar** en esta revisión (energías/cartas de los Trainer Kit y SVP 085/102). **No se ha añadido ningún registro**: faltan nombre/tipo/rareza fiables en TCGdex y no se inventan. Acción propuesta: reintento periódico contra TCGdex.
Seis BIS «Last Moment» (24, 85, 97, 203, 277, 363 BIS): siguen **no verificadas**; no bloquean.

## Veredicto
**GO** para la revisión independiente y para una publicación supervisada **cuando el propietario la autorice**.
**NO-GO** para fusionar o desplegar sin esa autorización, y **NO-GO para declarar Android validado**: falta la prueba real en el ROG Phone 6. Aliases desactivados. Riesgo residual declarado: la reversión completa no es automática (por diseño) y la errata no se verá hasta una nueva APK.
