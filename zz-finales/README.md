<!-- corrida-actual-inicio -->
## Corrida del 01/12/2026 18:10 (Venezuela)

Abrir los Excel de esta carpeta. Las tiendas fallidas conservan su catálogo anterior; no representan una extracción de hoy.

Farmatodo queda excluido de la corrida y de la entrega por indicación del usuario: su catálogo ya está actualizado.

| Tienda | Resultado | Archivos nuevos |
|---|---|---|
| celicor | Sitio en mantenimiento (HTTP 503; Retry-After: 3600 s), comprobado el 01/12 a las 18:56. | [Log](../logs/20261201_181030_celicor-final_scrpr-celicor-cast.log) |
| emporium | Actualizada; fecha verificada por fila | [catalogo_emporium.xlsx](emporium/catalogo_emporium.xlsx), [revisar_emporium.xlsx](emporium/revisar_emporium.xlsx) |
| gama | Actualizada; fecha verificada por fila | [catalogo_gama_con_imagenes.xlsx](catalogo_gama_con_imagenes.xlsx) |
| kalea | Actualizada; fecha verificada por fila | [kalea_catalogo_completo.xlsx](kalea/kalea_catalogo_completo.xlsx), [kalea_caracas_estandar.xlsx](kalea/kalea_caracas_estandar.xlsx), [kalea_caracas_ecom.xlsx](kalea/kalea_caracas_ecom.xlsx), [kalea_caracas_faltantes.xlsx](kalea/kalea_caracas_faltantes.xlsx), [kalea_carabobo_estandar.xlsx](kalea/kalea_carabobo_estandar.xlsx), [kalea_carabobo_ecom.xlsx](kalea/kalea_carabobo_ecom.xlsx), [kalea_carabobo_faltantes.xlsx](kalea/kalea_carabobo_faltantes.xlsx) |
| locatel | Actualizada; fecha verificada por fila | [prods_locatel.xlsx](locatel/prods_locatel.xlsx) |
| madison | Límite de consultas (HTTP 429; Retry-After: 60 s), incluso después de esperar y consultar un lote menor; comprobado el 01/12 a las 18:38. | [Log](../logs/20261201_181030_madison-final_scrap-madisoncenter.log) |
| MiBodega | Actualizada; fecha verificada por fila | [mibodega_maestro_total.xlsx](mibodega_maestro_total.xlsx) |
| rio-market | Actualizada; fecha verificada por fila | [riomarket_maestro_total.xlsx](riomarket_maestro_total.xlsx) |
| saas | Actualizada; fecha verificada por fila | [prods_saas.xlsx](saas/prods_saas.xlsx), [saas-faltantes.xlsx](saas/saas-faltantes.xlsx), [saas-sin-precio.xlsx](saas/saas-sin-precio.xlsx) |
| superfreshmarket | Actualizada; fecha verificada por fila | [maestro_super_fresh_market.xlsx](maestro_super_fresh_market.xlsx) |
| tucentralonline | En ejecución o en cola |  |
| tuzonamarket | Actualizada; fecha verificada por fila | [productos_tuzonamarket_completo.xlsx](productos_tuzonamarket_completo.xlsx) |
| viva | Actualizada; fecha verificada por fila | [catalogo_viva.xlsx](catalogo_viva.xlsx) |

Los datos y conteos de la revisión anterior se conservan debajo como referencia histórica.
<!-- corrida-actual-fin -->

# Catálogos de nuevas corridas

**Farmatodo (28/11/2026):** el pipeline publica `farmatodo/farmatodo_multicity.json` en formato JSON nativo. La reanudación con los archivos locales existentes conserva 7.828 productos, 56 ciudades y 320.836 registros regionales. Es una comprobación de estructura/cobertura del catálogo recibido, no una nueva consulta de precios. El JSON voluminoso queda local, excluido de Git. Ver [notas de Farmatodo](../farmatodo/farmatodo-notes.md).

Todos los `.xlsx` de esta carpeta son resultados creados **después** de la versión primitiva del repositorio. Los archivos anteriores se recuperan exactamente desde el [commit `72e8c2b`](https://github.com/mqrcoant/kuantip-scrapers/tree/72e8c2b); también existe un respaldo local íntegro en `../../sandbox/respaldo-scripts-primitivo.zip`. Los CSV dentro de carpetas de tiendas son archivos de trabajo y pueden haber sido reemplazados por una corrida nueva: para comparar con el pasado, usa ese commit.

| Tienda | Excel nuevos | Filas | Observación |
|---|---|---:|---|
| Kalea | `kalea/kalea_catalogo_completo.xlsx` y seis archivos por sede/tipo | 36.328 en el maestro | Separados por Caracas/Carabobo, estándar/ecommerce/faltantes. |
| Celicor | `celicor_la_castellana.xlsx` | 2.361 | Corrida nueva. |
| Gama | `catalogo_gama_con_imagenes.xlsx` | 3.081 | Corrida nueva. |
| MiBodega | `mibodega_maestro_total.xlsx` | 1.511 | Corrida nueva. |
| Río Market | `riomarket_maestro_total.xlsx` | 4.500 | Corrida nueva. |
| Farma Actual | `farma-actual/maestro_tu_farmacia_actual.xlsx` y `maestro_tu_farmacia_actual_base.xlsx` | 3.644 bruto; 3.642 depurados | La base queda vacía cuando el IVA individual no está informado; tasa BCV 904,45. |
| Locatel | `locatel/prods_locatel.xlsx` | 11.121 | Actualizado el 14/11; BCV 911,62. |
| Madison | `maestro_madison.xlsx` | 3.927 | Incluye todas las variantes expuestas; la fuente no entregó EAN. |
| Tuzona Market | `productos_tuzonamarket_completo.xlsx` | 11.533 | Corrida nueva. |
| Viva | `catalogo_viva.xlsx` | 1.974 | Corrida nueva. |
| Superfresh | `maestro_super_fresh_market.xlsx` | 4.228 | Precio base vacío por IVA no informado. |
| SaaS | `saas/prods_saas.xlsx`, `saas/saas-sin-precio.xlsx`, `saas/saas-faltantes.xlsx` | 11.100; 13.037; 1.063 | Actualizado el 14/11; precio visible VTEX `Price`. |
| Emporium | `emporium/catalogo_emporium.xlsx` y `revisar_emporium.xlsx` | 3.672; 50 para revisión | El segundo archivo reúne 45 EAN dudosos y 5 precios no positivos. |

**Farmatención:** el Excel situado en `../farmatencion/catalogo_completo_farmatencion.xlsx` es **histórico**, con 3.274 productos distintos y 25.985 filas. La nueva extracción está detenida; su salida previa de 5.000 nombres no pasó la verificación de precios. **TuCentral:** completó las 18 sedes el 15/11; `tucentralonline/` contiene el consolidado (6.835 filas) y el detalle por sede (71.764 filas). El usuario verificó los precios; falta ejecutar `tucentralonline-semi-final/extraer-imagenes.py` para crear un consolidado aparte con URLs de imágenes.
