# Plan Suárez

Ejecutar desde la raíz: `python pipeline.py --store plansuarez --timeout 14400`.

- Fuente directa: `https://www.plansuarez.com`; independiente del catálogo histórico de Dataprecio.
- Trabajo: `catalogo_plansuarez.csv`, escrito al completar todas las categorías y fichas.
- Publicación: `../zz-finales/plansuarez/catalogo_plansuarez.xlsx`.
- Identidad: `product_id`; EAN de las imágenes conservado como texto, sin validación de GTIN.
- Precios: principal en bolívares y secundario sin impuestos solo si la fuente lo etiqueta explícitamente.
- Errores de acceso, paginación incompleta o fichas sin precio impiden reemplazar el catálogo anterior.

El 23/11/2026 el acceso público entregó una verificación sin categorías. No hay una corrida nueva completa validada. El Excel `catalogo_plansuarez_ean_actualizado.xlsx` es una referencia local excluida de Git y no se utiliza como salida del pipeline.
