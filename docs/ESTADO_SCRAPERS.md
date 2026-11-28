# Estado de los scrapers — 23/11/2026

## Farmatodo incorporado el 28/11/2026

Integrado a `--store farmatodo`, `--all` y `--resume`. Su JSON nativo se publica en `zz-finales/farmatodo/farmatodo_multicity.json` tras validar cobertura regional y checkpoints. El catálogo local recibido contiene 7.828 productos únicos y 320.836 registros regionales en 56 ciudades. Esta comprobación no revalida precios en la web ni acredita por sí sola todas las categorías del sitio. Las notas y los maestros se versionan; credenciales, EAN, checkpoints y resultados voluminosos se conservan locales. Ver [notas completas](../farmatodo/farmatodo-notes.md).

Los diagnósticos de las demás tiendas que siguen a continuación corresponden al 23/11; no se repitieron el 28/11.

## Acceso comprobado hoy

Se hicieron peticiones públicas desde esta máquina. Para Dataprecio se comprobó además la carga con Chromium sin interfaz y sus respuestas de red. Un bloqueo desde esta conexión no demuestra que el sitio falle para todos los visitantes. No se ejecutaron corridas completas de todas las tiendas ni se volvieron a validar todos sus precios.

| Scraper | Resultado actual | Qué arreglar o verificar |
|---|---|---|
| Plan Suárez | La portada respondió 200 con una verificación de acceso y sin categorías. La ejecución real del pipeline terminó en error sin publicar archivos. | Conseguir acceso permitido al catálogo y repetir la corrida completa. Revisar muestras de precio, moneda y EAN antes de aprobarlo. La integración y los controles de publicación ya están implementados. |
| Badan | HTTP 403, pantalla `Just a moment...`. | Resolver el acceso permitido antes de cambiar selectores. El script también debe distinguir bloqueo y fin de paginación; hoy puede terminar con código cero sin CSV nuevo. |
| BodegaBE | HTTP 403 en `/la-tienda/page/1/?perpage=100`. | Verificar una sesión de navegador admitida y exigir tarjetas reales. Se corrigió la ruta de salida a `zz-finales/`, pero eso no resuelve el acceso. |
| Farmago | HTTP 522: tiempo de espera del servidor de origen. | Reintentar cuando el origen responda; después validar todas las categorías y usar `BCV_RATE` de la corrida. Cambiar selectores o el navegador no corrige por sí solo un 522. |
| Licores Mundiales | HTTP 403, pantalla `Just a moment...`. | Resolver el acceso permitido y probar navegación/paginación antes de relanzar todo el catálogo. |
| Plaza | HTTP 403 en el login de Higuerote. | Estabilizar acceso y sesión. El intento con Thorium del 15/11 avanzó solo en Higuerote y falló por bloqueo del carrito; quedó un CSV temporal. Exigir las 18 sedes y confirmar precio base antes de publicar. El código pendiente todavía puede saltar sedes con login fallido y publicar el resto. |
| Dataprecio | La interfaz responde 200, pero las API `/api/search/products` y `/api/search/sample-products` responden 403. Chromium mostró 0 tarjetas reales y ningún paginador. | Restablecer acceso permitido a las API; después verificar paginación y cobertura de las 17 tiendas. Los Excel históricos en `comercios-separados/` no acreditan una corrida actual. |

Evidencia local, excluida de Git: `logs/diagnostico_http_20261123.json`, `logs/diagnostico_dataprecio_20261123.json` y `logs/20261123_214141_plansuarez_scrprplansuarez.log`.

## Calidad pendiente de resolver

Estos hallazgos proceden de las revisiones anteriores conservadas en el repositorio y en `../sandbox/`; no son una nueva auditoría completa del 23/11.

| Scraper | Pendiente | Corrección recomendada |
|---|---|---|
| Farmatención | La revisión anterior detectó filas asociadas a productos incorrectos. El checkpoint local de la nueva extracción quedó con 38 nombres. | Esperar la actualización del reporte y comprobar que el filtro activo corresponde al producto pedido antes de leer la tabla. El intento de sincronización con la respuesta de red sigue sin validar y quedó fuera de los commits. Volver a extraer sin reutilizar registros dudosos; luego comprobar cobertura y muestras producto/zona/precio. |
| Farma Actual | El catálogo del 12/11 tuvo diferencias frente a fichas consultadas el 14/11. Esto también puede deberse a precios o tasa distintos entre fechas; no demuestra por sí solo un selector incorrecto. | Repetir extracción y comparación de listado/ficha en la misma ventana de tiempo. Guardar fecha y tasa usadas. No calcular precio base cuando la fuente no informa IVA individual. Sigue fuera de los precios aprobados. |
| Tantovital | Precios declarados no utilizables en `tantovital/NO_USAR.md`. | Revisar lógica de precios y validar producto, moneda e impuestos antes de retirar la exclusión. Los cambios locales siguen fuera de los commits. |

Conviene resolver primero las asociaciones incorrectas de Farmatención y la validación de Farma Actual: pueden producir archivos aparentemente exitosos con datos no confiables. Luego, completar Plaza y atender los bloqueos de acceso. El 522 de Farmago requiere volver a comprobar el origen.

## Catálogos conservados y mejoras pendientes

`ESTADO_PRECIOS.md` conserva las aprobaciones previas de Celicor, Emporium, Gama, Kalea, Locatel, Madison, MiBodega, Río Market, SaaS, Superfresh, TuCentral, Tuzona y Viva. Esa lista describe la revisión anterior, no disponibilidad ni precios garantizados hoy.

- TuCentral completó 18 sedes el 15/11: 6.835 filas consolidadas y 71.764 por sede. Las imágenes y la revisión de dos precios cero siguen pendientes; `extraer-imagenes.py` queda fuera de los commits.
- Emporium conserva el catálogo previamente aprobado y su archivo de revisión. La captura de imágenes y el CSV local nuevo de 3.677 filas no se validaron; ambos quedaron fuera de los commits.
- Madison no entrega EAN desde la fuente consultada. SaaS y Superfresh no acreditan IVA individual para calcular precio base. Son limitaciones de datos que deben seguir explícitas.
- Plan Suárez queda integrado, pero sin catálogo nuevo aprobado. Su Excel de referencia local no se versiona ni se utiliza como salida de una corrida.

## Verificación de esta integración

Pasaron 17 pruebas con `python -m unittest discover -s tests -v`, también sobre una copia aislada del contenido preparado para commit. Cubren paginación, pantallas de protección HTTP 200, preservación del catálogo ante errores, esquemas incompletos, duplicados, salidas antiguas y EAN con ceros iniciales.

Se verificaron la sintaxis de Python, las rutas del registro de tiendas y la generación del ZIP de precios aprobados (12 tiendas, 18 Excel) en esa copia aislada. Los exportadores del pipeline ahora apuntan a `zz-finales/`. `--all` sigue intentando todas las tiendas registradas y no equivale a una selección de tiendas con precios aprobados.
