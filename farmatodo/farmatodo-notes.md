# Scraper Multi-Ciudad Farmatodo Venezuela

Pipeline híbrido (API de catálogo + SSR HTML) para extraer el catálogo completo de productos, disponibilidad y precios por ciudad (56 sedes), y códigos de barras (EAN/UPC) cacheados.

---

## 1. Archivos del Proyecto

* `scraperfarmatodo.py`: Script principal del scraper.
* `session_tokens.json`: Credenciales de sesión web anónima (se renuevan desde Chrome si expiran o dan error `409`/`401`).
* `api_config.json`: Configuración local con `api_key`. La clave que estaba en el script se conservó aquí para no versionarla. Se puede sobrescribir con `FARMATODO_API_KEY`; no se borra al renovar la sesión.
* `cities_stores_map.json`: Caché maestro con las 56 ciudades activas, `default_store_id` y `nearby_stores`. **(No borrar)**.
* `categories_tree.json`: Caché del árbol de categorías y subcategorías válidas. **(No borrar)**.
* `ean_cache.json`: Caché histórico de códigos de barras (`barcode` y `barcodeList`) por `product_id`. **(No borrar)**.
* `checkpoint_products.json` y `completed_cities.json`: Archivos de progreso automático por ciudad.
* `checkpoint_scope.json`: Ciudades y categorías de la corrida; impide mezclar checkpoints con otra selección.
* `farmatodo_multicity.json`: Archivo final exportado al terminar todas las ciudades.

---

## 2. Cómo extraer / renovar `session_tokens.json`

Si el script lanza un error `409 Conflict` ("Ocurrió un error al validar tu sesión") o `401 Unauthorized`:

1. Abre una pestaña en Chrome y entra a **`https://www.farmatodo.com.ve/`**.
2. Presiona **`F12`** (o `Ctrl + Shift + I`) y ve a la pestaña **Console**.
3. Si Chrome bloquea el pegado, escribe `allow pasting` y presiona `Enter`.
4. Pega este comando y presiona `Enter` para generar el JSON limpio directamente en consola:

```javascript
(() => {
  const c = JSON.parse(localStorage.getItem("customer") || "{}");
  const ds = c.tokensDatastore || {};
  const jwt = c.tokensJwt || {};
  const out = {
    idCustomerWebSafe: ds.idCustomerWebSafe,
    tokenIdWebSafe: ds.tokenIdWebSafe,
    token: ds.token,
    accessToken: jwt.accessToken
  };
  console.log(JSON.stringify(out, null, 2));
})();
```

5. Copia el objeto JSON impreso en la consola y pégalo reemplazando el contenido de **`session_tokens.json`**.

---

## 3. Ejecución, Reanudación y Extracción Nueva

### Correr o reanudar una ejecución en curso
```powershell
python scraperfarmatodo.py
```

### Iniciar una extracción completamente nueva (otro día o actualización de precios)
Para hacer un barrido limpio desde cero sin arrastrar datos de una corrida anterior:

La opción recomendada es `python scraperfarmatodo.py --fresh`: reinicia únicamente el progreso y conserva los cachés maestros, EAN y la exportación anterior hasta que se complete la nueva corrida. También se puede hacer manualmente:

1. **Borra únicamente los archivos de checkpoint** (puedes hacerlo desde PowerShell):
   ```powershell
   Remove-Item -ErrorAction Ignore checkpoint_products.json, completed_cities.json, checkpoint_scope.json
   ```
   *(Opcional: si quieres respaldar la exportación anterior antes de sobrescribirla, renombra `farmatodo_multicity.json`).*
2. **NO borres los archivos maestros ni el caché de EAN:**
   * `cities_stores_map.json`
   * `categories_tree.json`
   * `ean_cache.json`
   *(Mantenerlos evita volver a descubrir las 56 sedes y evita consultar de nuevo los códigos de barras de productos ya conocidos, haciendo que la extracción nueva sea mucho más rápida).*
3. **Ejecuta el scraper:**
   ```powershell
   python scraperfarmatodo.py
   ```

---

## 4. ¿Qué hacer si se cae o se detiene a mitad de camino?

* **Si se detiene por corte de internet, `Ctrl + C` o error de red (`WinError 10054` / `500`):**
  * **No borres nada.** El script guarda automáticamente el progreso cada vez que termina una ciudad (`[✓] Checkpoint guardado tras <CIUDAD>`).
  * Simplemente vuelve a ejecutar `python scraperfarmatodo.py`. Saltará las ciudades registradas en `completed_cities.json` y continuará exactamente desde la ciudad donde se quedó.
* **Si se detiene por error `409` (token expirado):**
  * Renueva `session_tokens.json` siguiendo el **Paso 2** y vuelve a ejecutar `python scraperfarmatodo.py` (retomará desde la última ciudad guardada).

---

## 5. Pipeline de automatización

Desde la raíz del repositorio (`scripts/`):

```powershell
# Corrida nueva: reinicia solo el progreso, conserva cachés y salida anterior.
python pipeline.py --store farmatodo --timeout 43200

# Continuar la corrida guardada.
python pipeline.py --store farmatodo --resume --timeout 43200
```

Farmatodo también forma parte de `python pipeline.py --all`. En el pipeline la reanudación requiere `--resume`; la ejecución directa sin argumentos conserva el comportamiento original de reanudar automáticamente.

La salida se publica como **JSON nativo** en `zz-finales/farmatodo/farmatodo_multicity.json`, manteniendo EAN, listas de imágenes, taxonomía y precios/stock por ciudad. No se convierte a un Excel ni se cambia la moneda o el significado de los campos de precio. El resumen de la corrida registra productos, ciudades y registros regionales.

Antes de publicar se exige salida nueva, checkpoint de todas las ciudades del maestro, productos únicos, precios finitos no negativos y cobertura regional completa. Si falla una categoría o se alcanza el límite de Algolia, la ciudad queda pendiente y se conserva la exportación anterior. Las categorías se leen de `categories_tree.json`; solo se descubren por API cuando falta el caché. Se mantiene la selección original de categorías marcadas `is_safe_for_algolia`; esto no constituye una auditoría independiente de toda la taxonomía del sitio.

`session_tokens.json`, `api_config.json`, `ean_cache.json`, checkpoints y JSON de resultados permanecen locales y están excluidos de Git. Los maestros de ciudades y categorías sí se versionan; no deben borrarse al reiniciar una corrida.

Comprobación del 28/11/2026 sobre el catálogo existente: 7.828 productos únicos, 56 ciudades y 320.836 registros regionales. La validación es estructural y de cobertura; no reemplaza la comparación de precios con la web. Pruebas: `python -m unittest discover -s tests -v`.
