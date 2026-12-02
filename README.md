# Scrapers de Kuantip

Este repositorio tiene como raíz la antigua carpeta `scripts`. El commit `72e8c2b` conserva la versión primitiva de los scripts y datos de scraping, con tokens privados sustituidos por variables de entorno. El respaldo local íntegro anterior a cualquier cambio está en `../sandbox/respaldo-scripts-primitivo.zip` y no se publica.

## Estructura

- `pipeline.py`: ejecuta una tienda, las aprobadas (`--good`) o todas; comprueba que cada salida sea de la corrida nueva y tenga fecha de extracción, y convierte CSV finales a XLSX sin transformar EAN/SKU en números.
- Farmatodo conserva su salida JSON nativa con precios y stock por ciudad; [notas y configuración](farmatodo/farmatodo-notes.md).
- `zz-finales/`: resultados nuevos listos para revisar. Las tiendas con múltiples archivos usan una subcarpeta (`kalea`, `dataprecio`, `emporium`, `farmago`, `locatel`, `saas`, `farma-actual`, `tucentralonline`).
- [`zz-finales/README.md`](zz-finales/README.md): índice que distingue cada catálogo nuevo del histórico conservado en el commit primitivo.
- Carpeta de cada tienda: scraper, pruebas históricas y archivos de trabajo. Las tiendas con precios aprobados llevan `-final`; `dataprecio-final` conserva su nombre anterior, pero aún no tiene catálogo nuevo validado. Los archivos antiguos que siguen allí no representan necesariamente una corrida actual.
- `logs/`: un log por script y resumen JSON por corrida; no se publica.
- `backoffice/` y `experimento-iva/`: trabajos exteriores a tiendas, organizados y excluidos de las corridas.
- `tantovital/NO_USAR.md`: precios no confiables; se omite por decisión expresa del usuario.
- `tests/`: pruebas de integración y controles de publicación de Plan Suárez.
- [`docs/ESTADO_SCRAPERS.md`](docs/ESTADO_SCRAPERS.md): bloqueos comprobados, problemas de calidad y correcciones pendientes.

## Ejecutar

```powershell
python -m pip install -r requirements.txt
python -m playwright install chromium
python pipeline.py --list
$env:BCV_RATE = '904.45'  # indicar la tasa correspondiente a la fecha de la corrida
python pipeline.py --store kalea
python pipeline.py --good --timeout 43200
python pipeline.py --all --timeout 1800
```

No escribas credenciales en scripts ni en archivos rastreados por Git. Para Plaza, rellena `PLAZA_EMAIL` y `PLAZA_PASSWORD` en `.env` dentro de esta carpeta; el pipeline y el scraper directo lo cargan automáticamente. `.env` está excluido de Git. `BCV_RATE` es necesaria para Farmago, Locatel y Farma Actual. El pipeline informa `pendiente` si falta algún dato.

Dataprecio ejecuta en orden el scraper inicial, los dos rescates y el separador. Fusiona por `ID_Dataprecio` y `Tienda` y exige las 17 tiendas antes de publicar los Excel. Si el sitio no muestra productos reales o la paginación verificable, no se publica un resultado incompleto.

Los scripts con navegación pesada pueden requerir un `--timeout` mayor. Un código de salida cero sin archivos nuevos se considera error. El resumen y los logs muestran la causa; no se reutilizan archivos antiguos como éxitos.

`--good` consulta la columna «Precio bueno» de `ESTADO_PRECIOS.md`; incluye las 13 tiendas aprobadas, también TuCentral. `--all` incluye tiendas pendientes de aprobación. Los Excel que debes abrir están en `zz-finales/`, no en las carpetas de trabajo de cada tienda. `--zip-good` reúne los catálogos aprobados existentes y no los vuelve a extraer.

Todos los scrapers de tiendas incluyen fecha de extracción: los que no tenían fecha agregan `fecha_extraccion` con fecha, hora y zona de Venezuela (`-04:00`) al capturar cada registro. Se conservan las columnas ya existentes de Locatel, Farmago, SaaS y Río Market; Farmatodo conserva `scraped_at` por ciudad. La fecha se mantiene al convertir a Excel y al reanudar; no se reemplazan fechas de datos anteriores por la fecha de publicación. Los checkpoints antiguos sin fecha requieren una corrida nueva. En el consolidado de TuCentral se muestra la fecha más antigua de las sedes agrupadas; el detalle conserva la fecha de cada fila.

SaaS, Emporium, Superfreshmarket, TuCentral y Farmatención guardan puntos de reanudación locales en `logs/`. Tras una interrupción, usa `python pipeline.py --store saas --resume --timeout 14400` (sustituye `saas` por la tienda correspondiente). No copies un CSV histórico como si fuera una corrida nueva. TuCentral produce un consolidado y un detalle de precio y stock por sede.

Farma Actual muestra precios al público, pero en el HTML consultado no informa el IVA de cada producto. Su archivo `maestro_tu_farmacia_actual_base.xlsx` deja vacía la base cuando `estado_iva=no_informado`; solo calcula base si una fuente futura aporta `iva_pct` explícito (0 o 16). La tasa usada en la corrida del 12/11/2026 fue 904,45 Bs/USD.

En SaaS, el campo público VTEX `Price` coincide con el precio mostrado en la ficha; `Tax` no debe sumarse otra vez. `precio_con_iva` usa `Price` y `precio_base` queda vacío mientras no se verifique el tratamiento fiscal por producto. Los checkpoints antiguos se corrigen al generar el CSV final.

Superfresh conserva los 4.228 precios finales publicados, pero deja `precio_base_ref` vacío y marca `estado_iva=no_informado` porque la regla por categoría del script anterior no acreditaba el IVA de cada artículo.

TuCentral usa Playwright visible y pausas aleatorias de 3,5 a 7,5 segundos por página, como el flujo original. Una prueba de tres páginas con esa configuración devolvió 200 y todos los productos; el checkpoint permite reanudar una corrida larga si vuelve a aparecer 403/503. El pipeline exige datos de las 18 sedes antes de generar sus dos Excel.

Emporium guarda el catálogo completo y un archivo `revisar_emporium.xlsx` con códigos de barras de formato dudoso o precios no positivos. SaaS separa productos con precio, sin precio y sin EAN/SKU; ninguna de estas tres salidas suma `Tax` al precio mostrado.

Farmatención usa ahora `scraper-farmatencion-playwright.py`; el antiguo Selenium queda como referencia. En la revisión del 14/11/2026, la lista pública mostró 5.001 nombres y la tabla sin filtrar 27.664 filas. Para exigir una cobertura comparable en esa corrida, define `FARMATENCION_MIN_PRODUCTS=5000` y `FARMATENCION_MIN_ROWS=27000` antes de usar `--store farmatencion --resume`.

## Plan Suárez

```powershell
python pipeline.py --store plansuarez --timeout 14400
python -m unittest discover -s tests -v
```

El scraper directo está en `plansuarez/scrprplansuarez.py`. Recorre categorías y paginación, confirma precios en las fichas y genera `plansuarez/catalogo_plansuarez.csv`. El pipeline valida el esquema y publica `zz-finales/plansuarez/catalogo_plansuarez.xlsx`, conservando EAN como texto y precios como números. Un producto aparece una sola vez por `product_id`, aunque pertenezca a varias categorías.

Si faltan categorías, páginas o precios confirmados en bolívares, la corrida falla y conserva los archivos anteriores. Plan Suárez permite continuar la misma corrida con `--resume`: conserva las fichas confirmadas y sus fechas en `logs/plansuarez_fichas_checkpoint.jsonl`. El CSV publicable se reemplaza al completar todas las categorías. El transporte automático usa un navegador normal con perfil aislado si HTTP recibe una verificación de acceso; no utiliza los perfiles personales. La columna `ean` proviene del nombre de la imagen; no acredita por sí sola que el código sea un GTIN válido.

La consulta del 23/11/2026 encontró una verificación de acceso sin catálogo. La integración está probada localmente; falta completar y revisar una corrida real antes de incluir Plan Suárez entre los precios aprobados o en `--zip-good`. El Excel local `catalogo_plansuarez_ean_actualizado.xlsx` se conserva como referencia y queda fuera de Git.

## Farmatodo

```powershell
python pipeline.py --store farmatodo --timeout 43200
python pipeline.py --store farmatodo --resume --timeout 43200
```

La primera orden inicia una corrida nueva; la segunda continúa el progreso guardado. Ambas conservan los maestros de ciudades/categorías y el caché de EAN. También se incluye en `--all`. El pipeline requiere `farmatodo/session_tokens.json` y una clave API en `farmatodo/api_config.json` o `FARMATODO_API_KEY`; si faltan, informa `pendiente`. Las notas explican cómo renovar la sesión ante HTTP 401/409.

El resultado se publica de forma atómica en `zz-finales/farmatodo/farmatodo_multicity.json` tras comprobar productos únicos, precios válidos, todas las ciudades esperadas y un checkpoint completo. Se mantiene el JSON anidado, incluyendo precios, stock e imágenes por producto y disponibilidad regional. Los tokens, claves, cachés de EAN, checkpoints y resultados voluminosos quedan fuera de Git.
