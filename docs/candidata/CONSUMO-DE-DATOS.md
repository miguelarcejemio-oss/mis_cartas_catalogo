# Consumo de datos de la app con el catálogo candidato

Medido con el **código real de la app 1.27** (Chromium, red simulada con el sitio construido de la candidata; `tools/measure_data_usage.cjs`, resultado bruto en `medicion_consumo_datos.json`). «gzip» es una **estimación** de lo que GitHub Pages enviaría comprimido; **no es una medición en el ASUS ROG Phone 6**.

## Cómo carga la app (leído en `public-catalog.js` y `app.js`)
1. Descarga el **índice** `catalog-index.json` (≈ 802 KiB sin comprimir, ≈ 115 KiB gzip; 1.211 entradas, sin cartas).
2. Un **fragmento** (`checklists/<id>-<hash16>.json`) solo se descarga cuando el usuario **añade esa colección** o cuando **cambia el hash** de una colección que ya tiene. Se verifica SHA-256 y se guarda en IndexedDB; con el mismo hash no se vuelve a descargar.
3. `catalogo.json` completo (19,5 MB; ≈ 1,6 MB gzip) **solo** es el último recurso si fallan el índice remoto y el local. En todas las fases medidas: **0 descargas**.

Por tanto el aumento de 4,1 MB de `catalogo.json` **no se traduce en consumo del usuario** en el uso normal.

| Fase | Peticiones | Sin comprimir | gzip (est.) |
|---|---|---|---|
| A · primera apertura (perfil limpio) | 2 (índice ×2: arranque + sincronización) | 1.603 KiB | 230 KiB |
| B · segunda apertura, sin cambios | 1 (índice) | 802 KiB | 115 KiB |
| C · el usuario añade 5 colecciones | 1 fragmento (las otras 4 vienen empaquetadas en la APK) | 15 KiB | 2,6 KiB |
| D/F/H · aperturas posteriores sin cambios | 1 (índice), 0 fragmentos | 802 KiB | 115 KiB |
| E · se publica la candidata (2 fragmentos corregidos) | 1 (índice), **0 fragmentos** (ver hallazgo) | 802 KiB | 115 KiB |
| G · cambia el fragmento de UNA colección remota que el usuario tiene | índice + **1 fragmento** | 817 KiB | 117,5 KiB |

Marcas del usuario conservadas en G (qty 2) y en las dos cartas corregidas (qty 3): verificado con aserciones.

## Hallazgo importante (no bloquea, pero hay que saberlo)
La corrección **Ahien → Aihen** llega al catálogo, al índice y a los fragmentos, pero **la APK 1.27 instalada no la mostrará**:
- `panini-megacracks-2526` viene **empaquetada en la APK** (`catalog/megacracks/index.js`, versión 20) y `repairChecklist` la usa siempre como referencia verificada (descarta el hash del fragmento).
- `panini-megacracks-2021` usa el listado histórico empaquetado (`catalog/historical.js`) cuando el fragmento llega sin cartas; la app actualiza el hash pero conserva las cartas de la APK, por lo que **no descarga** el fragmento corregido.

Ambos archivos de la APK contienen «Ahien Muñoz». La errata solo será visible tras una **futura APK** (que no se genera ahora por instrucción expresa). Consecuencia: publicar la candidata es seguro para los datos del usuario (ningún identificador cambia, las marcas se conservan), pero la errata queda **corregida en el catálogo y pendiente en la app**. Colecciones no empaquetadas (la mayoría: Yu-Gi-Oh!, One Piece…) sí reciben sus correcciones por fragmento (fase G).
