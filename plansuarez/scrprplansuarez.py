import datetime as dt
import csv
import json
import os
import random
import re
import time
from pathlib import Path
from decimal import Decimal, InvalidOperation
from urllib.parse import parse_qs, urlencode, urljoin, urlparse, urlunparse
from bs4 import BeautifulSoup
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

BASE_URL = "https://www.plansuarez.com"
REQUEST_TIMEOUT = 40
ARCHIVO_SALIDA = Path(__file__).resolve().parent / "catalogo_plansuarez.csv"
CHECKPOINT = Path(__file__).resolve().parents[1] / 'logs/plansuarez_fichas_checkpoint.jsonl'
COLUMNAS = [
    "product_id",
    "ean",
    "nombre",
    "categoria_padre",
    "subcategoria",
    "precio_con_iva_bs",
    "precio_sin_iva_bs",
    "precio_principal",
    "moneda_precio_principal",
    "imagen_url",
    "producto_url",
    "fecha_extraccion",
]
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-ES,es;q=0.9",
}


class VerificacionAcceso(RuntimeError):
    pass


class CacheFichas(dict):
    """Guarda cada ficha confirmada; reanudar conserva su fecha real de extracción."""
    def __init__(self, path, scope, resume=False):
        super().__init__()
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if resume and self.path.exists():
            valid_end = 0
            with self.path.open('rb') as source:
                if json.loads(next(source).decode('utf-8')) != {'scope': scope}:
                    raise ValueError('Cambió el alcance de Plan Suárez; ejecuta sin --resume')
                valid_end = source.tell()
                for line in source:
                    if not line.endswith(b'\n'):
                        break
                    record = json.loads(line.decode('utf-8'))
                    if not record['datos'].get('fecha_extraccion'):
                        raise ValueError('Checkpoint de Plan Suárez sin fecha de extracción')
                    dict.__setitem__(self, record['id'], record['datos'])
                    valid_end = source.tell()
            with self.path.open('r+b') as output:
                output.truncate(valid_end)
        else:
            self.path.write_text(json.dumps({'scope': scope}) + '\n', encoding='utf-8')

    def __setitem__(self, key, value):
        with self.path.open('a', encoding='utf-8') as output:
            output.write(json.dumps({'id': key, 'datos': value}, ensure_ascii=False, default=str) + '\n')
        super().__setitem__(key, value)


def crear_sesion():
    """Reintenta GET ante fallos transitorios y respuestas del servidor."""
    session = requests.Session()
    retry = Retry(
        total=4,
        connect=4,
        read=4,
        status=4,
        backoff_factor=2,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset({"GET"}),
        respect_retry_after_header=True,
    )
    session.mount(BASE_URL + "/", HTTPAdapter(max_retries=retry))
    return session


def limpiar_precio(texto):
    """Devuelve el monto exacto, sin moneda ni separadores de miles."""
    return separar_precio(texto)[0]


def separar_precio(texto):
    """Separa monto y moneda sin asumir que el segundo precio sea USD."""
    match = re.search(r"(Bs\.?|USD|US\$|\$)\s*([\d.,]+)", texto or "", re.I)
    if not match:
        return None, ""
    moneda = match.group(1)
    moneda = "Bs" if moneda.lower().startswith("bs") else "USD" if moneda.upper() in ("USD", "US$") else moneda
    try:
        monto = Decimal(match.group(2).replace(",", ""))
    except InvalidOperation:
        return None, moneda
    return monto, moneda


def extraer_precios(contenedor, detalle=False):
    """Lee el precio visible y el secundario (sin impuestos)."""
    if detalle:
        principal = contenedor.select_one(".product-price-new, .product-price")
        secundario = contenedor.select_one(".product-tax")
    else:
        principal = contenedor.select_one(".price-new, .price-normal")
        secundario = contenedor.select_one(".price-tax")

    precio_1, moneda_1 = separar_precio(principal.get_text(" ", strip=True) if principal else "")
    texto_2 = secundario.get_text(" ", strip=True) if secundario else ""
    precio_2, moneda_2 = separar_precio(texto_2)
    es_sin_impuestos = "sin impuestos" in texto_2.lower()

    return {
        "precio_con_iva_bs": precio_1 if moneda_1 == "Bs" else None,
        "precio_sin_iva_bs": precio_2 if moneda_2 == "Bs" and es_sin_impuestos else None,
        "precio_principal": precio_1,
        "moneda_precio_principal": moneda_1,
    }


def extraer_ean_de_imagen(url_img):
    """Extrae el EAN/código incluyendo sufijos opcionales (ej. -500x500h.jpg, -500x500w.jpg)."""
    if not url_img:
        return ""
    match = re.search(r"/(\d+)-\d+x\d+[a-zA-Z]?\.(?:jpg|jpeg|png|webp)(?:\?.*)?$", url_img, re.I)
    return match.group(1) if match else ""


def leer_html(resp):
    """Una pantalla de protección puede responder 200 sin ser un catálogo."""
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    titulo = soup.title.get_text(" ", strip=True).lower() if soup.title else ""
    if any(texto in titulo for texto in ("one moment", "just a moment", "un momento", "attention required")):
        raise VerificacionAcceso(f"Plan Suárez devolvió una verificación de acceso en {resp.url}")
    return soup


def obtener_categorias(session):
    """Obtiene todas las subcategorías hoja del menú principal para evitar duplicados."""
    resp = session.get(BASE_URL, headers=HEADERS, timeout=REQUEST_TIMEOUT)
    soup = leer_html(resp)

    categorias = []
    for main_li in soup.select("#main-menu > ul.j-menu > li.main-menu-item"):
        main_a = main_li.find("a", recursive=False)
        etiqueta = main_a.select_one(".links-text") if main_a else None
        cat_padre = (etiqueta or main_a).get_text(strip=True) if main_a else "General"

        sub_links = main_li.select(".dropdown-menu a[href*='product/category'], .collapse a[href*='product/category']")

        if sub_links:
            for sub_a in sub_links:
                href = sub_a.get("href", "").replace("&amp;", "&")
                nombre_sub = sub_a.get_text(strip=True)
                if href and nombre_sub:
                    categorias.append({
                        "categoria_padre": cat_padre,
                        "subcategoria": nombre_sub,
                        "url": urljoin(resp.url, href),
                    })
        elif main_a and "product/category" in main_a.get("href", ""):
            categorias.append({
                "categoria_padre": cat_padre,
                "subcategoria": cat_padre,
                "url": urljoin(resp.url, main_a.get("href").replace("&amp;", "&")),
            })

    categorias = list({cat["url"]: cat for cat in categorias}.values())
    if not categorias:
        raise RuntimeError("Plan Suárez no entregó categorías; no se publica un catálogo vacío")
    return categorias


def scrapear_categoria(session, cat_info):
    """Sigue el paginador de la categoría y extrae solo sus productos."""
    productos_cat = []
    page = 1
    ids_vistos = set()
    urls_vistas = set()
    max_paginas = None

    parsed = urlparse(cat_info["url"])
    params = parse_qs(parsed.query)
    params.update({"page": ["1"], "limit": ["100"]})
    url_paginada = urlunparse(parsed._replace(query=urlencode(params, doseq=True)))

    while url_paginada not in urls_vistas:
        urls_vistas.add(url_paginada)
        try:
            resp = session.get(url_paginada, headers=HEADERS, timeout=REQUEST_TIMEOUT)
            resp.raise_for_status()
        except requests.RequestException as e:
            raise RuntimeError(f"Error al consultar {url_paginada}: {e}") from e

        soup = leer_html(resp)
        tarjetas = soup.select(".main-products > .product-layout")

        if not tarjetas:
            contenido = soup.select_one("#content")
            vacia = contenido and "no hay productos" in contenido.get_text(" ", strip=True).lower()
            if page == 1 and vacia:
                return []
            raise RuntimeError(f"Página sin tarjetas verificables: {url_paginada}")

        if max_paginas is None:
            resumen = soup.select_one(".pagination-results .text-right")
            if resumen:
                match = re.search(r"\((\d+)\s+P", resumen.get_text(" ", strip=True))
                if match:
                    max_paginas = int(match.group(1))

        nuevos_en_pagina = 0

        for card in tarjetas:
            name_el = card.select_one(".caption .name a[href*='product_id=']")
            nombre = name_el.get_text(strip=True) if name_el else ""
            prod_url = urljoin(resp.url, name_el["href"]) if name_el else ""

            input_id = card.select_one("input[name='product_id']")
            prod_id = input_id.get("value") if input_id else None
            if not prod_id and prod_url:
                prod_id = parse_qs(urlparse(prod_url).query).get("product_id", [None])[0]
            if not prod_id:
                raise RuntimeError(f"Tarjeta sin product_id en {url_paginada}")
            if not nombre or not prod_url:
                raise RuntimeError(f"Producto {prod_id} sin nombre o enlace en {url_paginada}")

            if prod_id in ids_vistos:
                continue
            ids_vistos.add(prod_id)
            nuevos_en_pagina += 1

            img_el = card.select_one(".image img")
            img_url = ""
            if img_el:
                srcset = img_el.get("srcset", "")
                if "2x" in srcset:
                    img_url = srcset.split(",")[-1].strip().split(" ")[0]
                else:
                    img_url = img_el.get("src", "")

            ean = extraer_ean_de_imagen(img_url)
            precios = extraer_precios(card.select_one(".price") or card)

            productos_cat.append({
                "fecha_extraccion": dt.datetime.now(dt.timezone(dt.timedelta(hours=-4))).isoformat(timespec="seconds"),
                "product_id": prod_id,
                "ean": ean,
                "nombre": nombre,
                "categoria_padre": cat_info["categoria_padre"],
                "subcategoria": cat_info["subcategoria"],
                **precios,
                "imagen_url": img_url,
                "producto_url": prod_url,
            })

        if nuevos_en_pagina == 0:
            raise RuntimeError(f"Paginación repetida sin productos nuevos: {url_paginada}")

        print(
            f"  -> {cat_info['subcategoria']} | Pág {page}: {nuevos_en_pagina} productos"
        )
        next_el = soup.select_one(".pagination-results .pagination a.next[href]")
        if next_el and max_paginas is None:
            raise RuntimeError(
                f"No se pudo leer el total de páginas del paginador: {url_paginada}"
            )
        if max_paginas is not None and page >= max_paginas:
            break
        if not next_el:
            if max_paginas is not None and page < max_paginas:
                raise RuntimeError(f"Falta la página siguiente ({page}/{max_paginas}): {url_paginada}")
            break

        proxima_url = urljoin(resp.url, next_el["href"])
        if proxima_url in urls_vistas:
            raise RuntimeError(f"El paginador vuelve a una página visitada: {proxima_url}")
        url_paginada = proxima_url
        page += 1
        time.sleep(0.5)

    return productos_cat


def precios_vacios():
    """Marca explícitamente una ficha cuyo precio no pudo verificarse."""
    return {
        "precio_con_iva_bs": None,
        "precio_sin_iva_bs": None,
        "precio_principal": None,
        "moneda_precio_principal": "",
    }


def completar_precios_desde_fichas(session, productos, cache=None):
    """Confirma los precios y rescata el EAN de la ficha si faltaba en el listado."""
    cache = {} if cache is None else cache
    for index, producto in enumerate(productos, 1):
        if index == 1 or index % 25 == 0:
            print(f'  Consultando ficha {index}/{len(productos)}; {len(cache)} precios confirmados', flush=True)
        prod_id = str(producto["product_id"])
        url = f"{BASE_URL}/index.php?route=product/product&product_id={prod_id}"
        producto["producto_url"] = url
        if prod_id in cache:
            producto["precio_con_iva_bs"] = cache[prod_id]["precio_con_iva_bs"]
            producto["precio_sin_iva_bs"] = cache[prod_id]["precio_sin_iva_bs"]
            producto["precio_principal"] = cache[prod_id]["precio_principal"]
            producto["moneda_precio_principal"] = cache[prod_id]["moneda_precio_principal"]
            producto['fecha_extraccion'] = cache[prod_id]['fecha_extraccion']
            if not producto["ean"] and cache[prod_id].get("ean_ficha"):
                producto["ean"] = cache[prod_id]["ean_ficha"]
            continue

        try:
            if not prod_id.isdecimal():
                raise ValueError("product_id inválido")
            resp = session.get(url, headers=HEADERS, timeout=REQUEST_TIMEOUT)
            resp.raise_for_status()

            soup = leer_html(resp)
            bloque = soup.select_one("#product .price-wrapper")
            if not bloque:
                raise ValueError("no se encontró el bloque de precios")
            precios = extraer_precios(bloque, detalle=True)
            if precios["precio_principal"] is None:
                raise ValueError("no se encontró el precio principal")

            # Respaldo: si no había EAN en la miniatura, intentar extraerlo de la imagen grande o metadatos de la ficha
            ean_ficha = producto["ean"]
            if not ean_ficha:
                img_ficha = soup.select_one("#product .product-image img, #product .swiper-slide img")
                if img_ficha:
                    src_ficha = img_ficha.get("data-largeimg") or img_ficha.get("src") or ""
                    ean_ficha = extraer_ean_de_imagen(src_ficha)
                    if ean_ficha:
                        producto["ean"] = ean_ficha
                        if not producto["imagen_url"] or "placeholder" in producto["imagen_url"]:
                            producto["imagen_url"] = src_ficha

        except VerificacionAcceso:
            producto.update(precios_vacios())
            raise
        except (requests.RequestException, ValueError, RuntimeError) as e:
            print(f"  [ADVERTENCIA] Producto {prod_id}: {e}")
            producto.update(precios_vacios())
            raise RuntimeError(f'No se pudo confirmar la ficha de {prod_id}; se conserva el progreso') from e
        else:
            cache[prod_id] = {**precios, "ean_ficha": ean_ficha,
                             'fecha_extraccion': dt.datetime.now(dt.timezone(dt.timedelta(hours=-4))).isoformat(timespec='seconds')}
            producto.update(precios)
            producto['fecha_extraccion'] = cache[prod_id]['fecha_extraccion']
        finally:
            time.sleep(random.uniform(0.4, 1.0))

    return productos


def validar_productos(productos):
    """Solo publica productos identificados y con precio confirmado en bolívares."""
    if not productos:
        raise ValueError("Plan Suárez no produjo productos; se conserva el CSV anterior")
    for producto in productos:
        precio = producto.get("precio_con_iva_bs")
        if (not str(producto.get("product_id", "")).isdecimal()
                or not producto.get("nombre") or not producto.get("producto_url")
                or producto.get("moneda_precio_principal") != "Bs"
                or precio is None or not Decimal(str(precio)).is_finite()
                or Decimal(str(precio)) < 0):
            raise ValueError(f"Producto {producto.get('product_id')} sin datos o precio Bs confirmado")


def guardar_csv(productos, archivo=ARCHIVO_SALIDA):
    """Reemplaza el CSV al terminar cada categoría sin dejarlo a medio escribir."""
    temporal = f"{archivo}.tmp"
    try:
        with open(temporal, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=COLUMNAS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(productos)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporal, archivo)
    finally:
        if os.path.exists(temporal):
            os.remove(temporal)


def main():
    mode = os.environ.get('PLANSUAREZ_TRANSPORT', 'auto')
    if mode not in ('auto', 'http', 'browser'):
        raise ValueError('PLANSUAREZ_TRANSPORT debe ser auto, http o browser')
    if mode != 'browser':
        try:
            with crear_sesion() as session:
                ejecutar(session)
            return
        except VerificacionAcceso:
            if mode == 'http':
                raise
            print('Verificación de acceso por HTTP; se inicia una corrida nueva con navegador.', flush=True)
    if __package__:
        from .browser_session import BrowserSession
    else:
        from browser_session import BrowserSession
    with BrowserSession() as session:
        ejecutar(session)


def ejecutar(session, archivo=ARCHIVO_SALIDA, checkpoint=None):
    """El CSV publicable se reemplaza solo después de completar todas las categorías."""
    print("Obteniendo árbol de categorías...")
    categorias = obtener_categorias(session)
    print(f"Se encontraron {len(categorias)} subcategorías.")

    todos_los_productos = []
    checkpoint = CHECKPOINT if checkpoint is None else Path(checkpoint)
    cache_precios = CacheFichas(checkpoint, sorted(cat['url'] for cat in categorias),
                               resume=os.environ.get('PLANSUAREZ_RESUME') == '1')
    print(f'Fichas confirmadas en el checkpoint: {len(cache_precios)}', flush=True)
    for cat in categorias:
        print(f"Scrapeando: {cat['categoria_padre']} > {cat['subcategoria']}")
        prods = scrapear_categoria(session, cat)
        completar_precios_desde_fichas(session, prods, cache=cache_precios)
        if prods:
            validar_productos(prods)
        todos_los_productos.extend(prods)
        print(f"  -> Avance: {len(todos_los_productos)} registros")

    # Un producto puede figurar en varias categorías; su identidad es product_id.
    productos = list({p["product_id"]: p for p in todos_los_productos}.values())
    validar_productos(productos)
    guardar_csv(productos, archivo)
    checkpoint.unlink(missing_ok=True)

    print(
        f"\n¡Listo! Se guardaron {len(productos)} productos en '{archivo}'."
    )


if __name__ == "__main__":
    main()
