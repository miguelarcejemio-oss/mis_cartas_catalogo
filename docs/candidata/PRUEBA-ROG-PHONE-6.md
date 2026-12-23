# Probar el catálogo candidato en el ASUS ROG Phone 6 sin tocar producción ni la APK

## Lo que NO es posible
La APK instalada (1.25/1.27) tiene la dirección del catálogo **fija en el código** (`const CATALOG_URL='https://miguelarcejemio-oss.github.io/mis_cartas_catalogo/catalogo.json'` en `app.js`); no hay opción, ajuste ni parámetro para cambiarla. Por tanto **no se puede** hacer que la app instalada lea otro catálogo sin generar otra APK (prohibido) ni publicar el candidato en producción.

## Lo que SÍ es posible: copia web de pruebas (no es la APK)
`tools/staging_web.py` copia `www` de la app a un directorio temporal, cambia **solo en la copia** esa constante a `http://localhost:8765/catalogo.json` y coloca al lado el sitio candidato construido. No modifica la APK, el repositorio de la app, el catálogo publicado ni Supabase.
```bash
python3 -c "from scripts.build_site import build; build(destination=Path('/tmp/site-cand'))"   # desde la raíz del repositorio, con from pathlib import Path
python3 tools/staging_web.py --app-www RUTA/mis_cartas_app/www --site /tmp/site-cand --out /tmp/staging --serve
adb reverse tcp:8765 tcp:8765            # el móvil ve el PC como localhost (contexto seguro, necesario para crypto.subtle)
# En el Chrome del ROG Phone 6: http://localhost:8765/app/
```
- Origen distinto del de la APK → **no comparte ni altera sus datos**.
- Medir consumo real: `chrome://inspect` en el PC → Network del Chrome del móvil (primera apertura, segunda, añadir una colección).
- Qué valida: carga del índice, descarga y verificación de fragmentos, conservación de marcas, en el motor del móvil.
- Qué **no** valida: la APK, el WebView/plugins de Cordova, el almacenamiento real de la app, la sincronización en nube. **No debe declararse validado Android** con esta prueba.
- Comprobada la generación de la copia (una sola constante sustituida, cero referencias a producción) por `tests/test_candidate.py`; la prueba en el dispositivo físico **no se ha realizado**.
