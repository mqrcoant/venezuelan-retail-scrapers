# Plan Suárez

Ejecutar desde la raíz: `python pipeline.py --store plansuarez --timeout 14400`.

- Fuente directa: `https://www.plansuarez.com`; independiente del catálogo histórico de Dataprecio.
- Trabajo: `catalogo_plansuarez.csv`, escrito al completar todas las categorías y fichas.
- Publicación: `../zz-finales/plansuarez/catalogo_plansuarez.xlsx`.
- Identidad: `product_id`; EAN de las imágenes conservado como texto, sin validación de GTIN.
- Precios: principal en bolívares y secundario sin impuestos solo si la fuente lo etiqueta explícitamente.
- Errores de acceso, paginación incompleta o fichas sin precio impiden reemplazar el catálogo anterior.
- El transporte automático prueba HTTP y, ante una verificación de acceso, abre un navegador normal con un perfil aislado en `logs/plansuarez_thorium_normal_profile/`. Usa Thorium si está instalado, o Chromium. No reutiliza los perfiles personales del usuario.
- `PLANSUAREZ_TRANSPORT=browser` fuerza el navegador; `http` desactiva la alternativa. `PLANSUAREZ_BROWSER_EXECUTABLE` permite indicar el ejecutable.
- Cada ficha confirmada se guarda en `logs/plansuarez_fichas_checkpoint.jsonl`. Para continuar la misma corrida: `python pipeline.py --store plansuarez --resume --timeout 28800`. La reanudación conserva las fechas originales de las fichas y exige el mismo conjunto de categorías.

El 01/12/2026 se comprobó el acceso con una sesión normal de Thorium y una ficha con precio en Bs. Se corrigió la lectura de subcategorías en contenedores `collapse`, además del menú anterior `dropdown-menu`. El Excel `catalogo_plansuarez_ean_actualizado.xlsx` sigue siendo una referencia local excluida de Git y no se utiliza como salida del pipeline.
