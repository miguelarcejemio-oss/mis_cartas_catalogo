# Reconciliación del catálogo — 2026-12-23

Rama `fix/catalogo-reconciliacion-20261223` (creada desde `fix/catalogo-integracion-20261223` @ `2c87b5b`).
Nada de esto se ha fusionado en `main`, desplegado ni probado en Android real.

| Documento | Contenido |
|---|---|
| `INFORME-RECONCILIACION-20261223.md` | Qué cambia, qué no, hallazgos, decisiones y GO/NO-GO |
| `AUDITORIA-20-COLECCIONES.md` | Informe de auditoría de las 20 colecciones incompletas |
| `diferencias_20_colecciones.csv` | 5.041 filas: cada carta del APK frente a `catalogo.json` |
| `recuentos_antes_despues.csv` | Cartas y pendientes de las 112 colecciones antes y después |
| `inventario_92_pokemon_tcgdex.csv` | Los 92 sets `pokemon-tcgdex-*` con su fragmento y hash |
| `FUENTES-Y-VERIFICACION.md` | Fuente y nivel de verificación de cada colección |
| `megacracks_2526_bis_92_vs_86.csv` | Las 92 fichas BIS de Megacracks 2025/26 frente al PDF oficial (86) |
| `aliases_megacracks_2627.json` | 121 alias T1: **propuesta, NO activa** |
| `alias_T2_para_revision_manual.csv` | 15 casos T2 para revisión manual (**no aplicados**) |
| `INFORME-PRUEBAS-Y-MARCAS.md` | Pruebas (222 previas + 48 nuevas) y conservación de marcas |

Herramientas nuevas: `scripts/reconcile_catalog.py`, `scripts/identity_manifest.py`, `reference/` (manifiesto de identidades,
último catálogo publicado v28 y campos protegidos).
