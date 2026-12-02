import datetime as dt
import requests
from bs4 import BeautifulSoup
import csv
import json
import time
from urllib.parse import urlparse
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from playwright.sync_api import sync_playwright


class PlazaAccesoBloqueado(RuntimeError):
    """La protección del sitio impide llegar al formulario de acceso."""


class RespuestaNavegador:
    def __init__(self, status_code, text, url):
        self.status_code = status_code
        self.text = text
        self.url = url

    def json(self):
        return json.loads(self.text)


class SesionNavegador:
    """Navega con un Chrome/Edge ya abierto por el usuario mediante CDP local."""

    def __init__(self, page):
        self.page = page

    def _respuesta(self, estado):
        for _ in range(90):
            if 'Just a moment' not in self.page.title() and 'Un momento' not in self.page.title():
                break
            print('  Esperando verificación manual en el navegador...', flush=True)
            time.sleep(2)
        titulo = self.page.title()
        if 'Just a moment' in titulo or 'Un momento' in titulo:
            raise PlazaAccesoBloqueado(f'La verificación del navegador no terminó en {self.page.url}')
        return RespuestaNavegador(200 if estado == 403 else estado,
                                 self.page.content(), self.page.url)

    def _fetch(self, url, method, data=None, headers=None, timeout=15):
        resultado = self.page.evaluate("""async ({url, method, data, headers, timeout}) => {
            const control = new AbortController();
            const reloj = setTimeout(() => control.abort(), timeout * 1000);
            try {
                const cabeceras = new Headers(headers || {});
                let cuerpo;
                if (method === 'POST') {
                    cabeceras.set('Content-Type', 'application/x-www-form-urlencoded; charset=UTF-8');
                    cuerpo = new URLSearchParams(data).toString();
                }
                const respuesta = await fetch(url, {
                    method, headers: cabeceras, body: cuerpo,
                    credentials: 'include', signal: control.signal
                });
                return {status: respuesta.status, text: await respuesta.text(), url: respuesta.url};
            } finally { clearTimeout(reloj); }
        }""", {'url': url, 'method': method, 'data': data,
                 'headers': headers, 'timeout': timeout})
        if resultado['status'] == 403 and 'Just a moment' in resultado['text']:
            raise PlazaAccesoBloqueado(f'Plaza bloqueó la petición del carrito en {url}')
        return RespuestaNavegador(resultado['status'], resultado['text'], resultado['url'])

    def get(self, url, headers=None, timeout=15):
        if headers:
            return self._fetch(url, 'GET', headers=headers, timeout=timeout)
        respuesta = self.page.goto(url, wait_until='domcontentloaded', timeout=timeout * 1000)
        return self._respuesta(respuesta.status if respuesta else 0)

    def post(self, url, data, headers=None, timeout=15):
        if 'customer/account/loginPost/' not in url:
            return self._fetch(url, 'POST', data=data, headers=headers, timeout=timeout)
        formulario = self.page.locator('form').filter(
            has=self.page.locator('input[name="login[username]"]')).first
        formulario.locator('input[name="login[username]"]').fill(data['login[username]'])
        formulario.locator('input[name="login[password]"]').fill(data['login[password]'])
        with self.page.expect_navigation(wait_until='domcontentloaded', timeout=timeout * 1000) as navegacion:
            formulario.locator('button[type="submit"], input[type="submit"]').first.click()
        return self._respuesta(navegacion.value.status if navegacion.value else 0)

SEDES_DISPONIBLES = [
    "https://higuerote.elplazas.com/",
    "https://buenaventura.elplazas.com/",
    "https://avila.elplazas.com/",
    "https://lagunita.elplazas.com/",
    "https://cafetal.elplazas.com/",
    "https://naranjos.elplazas.com/",
    "https://santaeduvigis.elplazas.com/",
    "https://centroplaza.elplazas.com/",
    "https://samanes.elplazas.com/",
    "https://vallearriba.elplazas.com/",
    "https://cedros.elplazas.com/",
    "https://galerias.elplazas.com/",
    "https://chaguaramos.elplazas.com/",
    "https://prado.elplazas.com/",
    "https://sanbernardino.elplazas.com/",
    "https://paraiso.elplazas.com/",
    "https://vistaalegre.elplazas.com/",
    "https://sanantonio.elplazas.com/"
]

def configurar_sesion_robusta():
    session = requests.Session()
    estrategia_reintentos = Retry(
        total=5, 
        backoff_factor=1,  
        status_forcelist=[429, 500, 502, 503, 504], 
        allowed_methods=["GET", "POST"]
    )
    session.mount("https://", HTTPAdapter(max_retries=estrategia_reintentos))
    session.headers.update({
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
    })
    return session

def iniciar_sesion_magento(url_base, email, password, session):
    print(f"  -> Autenticando usuario en {url_base}...")
    url_login_get = f"{url_base}customer/account/login/"
    url_login_post = f"{url_base}customer/account/loginPost/"
    
    try:
        respuesta_get = session.get(url_login_get, timeout=15)
        if ('customer/account/' in respuesta_get.url and
                'customer/account/login' not in respuesta_get.url and respuesta_get.status_code == 200):
            print('  [+] Sesión ya iniciada en el navegador')
            return True
        if respuesta_get.status_code == 403 and 'Just a moment' in respuesta_get.text:
            raise PlazaAccesoBloqueado(f'Plaza devolvió HTTP 403 (verificación JavaScript) en {url_login_get}')
        if respuesta_get.status_code != 200:
            print(f'  [!] Login devolvió HTTP {respuesta_get.status_code} en {url_login_get}')
            return False
        soup = BeautifulSoup(respuesta_get.text, 'html.parser')
        
        input_form_key = soup.select_one('input[name="form_key"]')
        if not input_form_key:
            print(f'  [!] La página de login respondió 200, pero no contiene form_key: {respuesta_get.url}')
            return False
            
        form_key = input_form_key['value']
        
        payload_login = {
            'form_key': form_key,
            'login[username]': email,
            'login[password]': password,
            'send': ''
        }
        
        respuesta_post = session.post(url_login_post, data=payload_login, timeout=15)
        if respuesta_post.status_code == 403 and 'Just a moment' in respuesta_post.text:
            raise PlazaAccesoBloqueado(f'Plaza devolvió HTTP 403 tras el login en {url_login_post}')
        if respuesta_post.status_code != 200:
            print(f'  [!] El login devolvió HTTP {respuesta_post.status_code}')
            return False
        
        if 'customer/account/' in respuesta_post.url and 'customer/account/login' not in respuesta_post.url:
            print("  [+] ¡Sesión iniciada correctamente!")
            return True
        else:
            print("  [-] Fallo el inicio de sesión. Verifica credenciales.")
            return False
            
    except PlazaAccesoBloqueado:
        raise
    except Exception as e:
        print(f"  [!] Error durante el login: {e}")
        return False

def obtener_categorias(url_sede, session):
    print(f"\nObteniendo categorías principales de {url_sede}...")
    try:
        respuesta = session.get(url_sede, timeout=15)
    except Exception as e:
        print(f"Error crítico al acceder a la página principal: {e}")
        return []
    
    if respuesta.status_code != 200:
        return []

    soup = BeautifulSoup(respuesta.text, 'html.parser')
    categorias = []
    urls_vistas = set() 
    
    enlaces_cat = soup.select('li.level0 > a')
    
    for a in enlaces_cat:
        url = a.get('href')
        texto_bruto = a.text.strip()
        nombre_cat = texto_bruto.split('(')[0].strip() if '(' in texto_bruto else texto_bruto
        
        if url and url not in urls_vistas:
            urls_vistas.add(url)
            categorias.append({
                'nombre': nombre_cat,
                'url': url
            })
            
    return categorias

def scrapear_categoria(url_base, nombre_categoria, nombre_sede, productos_dict, session, nombre_archivo):
    pagina_actual = 1

    while True:
        print(f"  -> Scrapeando [{nombre_categoria}] - página {pagina_actual}...")
        url_paginada = f"{url_base}?p={pagina_actual}"
        
        time.sleep(1) 
        
        try:
            respuesta = session.get(url_paginada, timeout=15)
        except PlazaAccesoBloqueado:
            raise
        except Exception as e:
            print(f"  [!] Error de conexión en la página {pagina_actual}: {e}")
            break
            
        if respuesta.status_code != 200:
            break

        soup = BeautifulSoup(respuesta.text, 'html.parser')
        productos = soup.select('li.product-item')
        
        if not productos:
            break
            
        input_form_key_global = soup.select_one('input[name="form_key"]')
        form_key_global = input_form_key_global['value'] if input_form_key_global else None
        dominio_base = f"{url_base.split('/')[0]}//{url_base.split('/')[2]}/"

        for prod in productos:
            elem_form = prod.select_one('form[data-product-sku]')
            sku = elem_form['data-product-sku'] if elem_form else None
            
            if not sku:
                continue
                
            # 1. Comprobación en memoria mejorada
            if sku in productos_dict:
                # Agregamos la sede actual a la disponibilidad
                if nombre_sede not in productos_dict[sku]['tiendas_disponibles']:
                    productos_dict[sku]['tiendas_disponibles'].append(nombre_sede)
                
                # Si ya logramos capturar el precio sin IVA anteriormente, evitamos el carrito y saltamos
                if productos_dict[sku].get('precio_sin_iva') is not None:
                    continue
                # Si el precio_sin_iva es None, NO hacemos continue. 
                # Dejamos que el script intente meterlo al carrito en esta nueva sede.
                
            # 2. Extracción de datos públicos
            elem_nombre = prod.select_one('.product-item-name a')
            nombre = elem_nombre.text.strip() if elem_nombre else None
            
            elem_precio = prod.select_one('[data-price-amount]')
            precio_bruto = float(elem_precio['data-price-amount']) if elem_precio else None
            precio_ref_final = round(precio_bruto, 2) if precio_bruto is not None else None
            
            elem_img = prod.select_one('.product-image-photo')
            img_url = elem_img['src'] if elem_img else None
            
            # 3. Extracción del precio sin IVA interactuando con el carrito loggeado
            precio_sin_iva = None
            if elem_form and form_key_global:
                action_url = elem_form.get('action')
                input_product = elem_form.select_one('input[name="product"]')
                
                if action_url and input_product:
                    product_id = input_product['value']
                    
                    payload = {
                        'product': product_id,
                        'selected_configurable_option': '',
                        'related_product': '',
                        'item': product_id,
                        'form_key': form_key_global,
                        'qty': '1'
                    }
                    
                    headers_ajax = {
                        'X-Requested-With': 'XMLHttpRequest',
                        'Referer': url_paginada
                    }
                    
                    try:
                        session.post(action_url, data=payload, headers=headers_ajax, timeout=10)
                        
                        timestamp = int(time.time() * 1000)
                        url_json = f"{dominio_base}customer/section/load/?sections=cart&_={timestamp}"
                        resp_json = session.get(url_json, headers=headers_ajax, timeout=10).json()
                        
                        if 'cart' in resp_json and 'items' in resp_json['cart']:
                            for item in resp_json['cart']['items']:
                                if item.get('product_sku') == sku:
                                    precio_sin_iva = item.get('product_price_value')
                                    item_id_to_delete = item.get('item_id')
                                    
                                    if item_id_to_delete:
                                        url_delete = f"{dominio_base}checkout/cart/delete/"
                                        payload_delete = {
                                            'id': item_id_to_delete,
                                            'form_key': form_key_global
                                        }
                                        session.post(url_delete, data=payload_delete, headers=headers_ajax, timeout=10)
                                    break
                                    
                    except PlazaAccesoBloqueado:
                        raise
                    except Exception as e:
                        print(f"    [!] Error al obtener precio sin IVA para {sku}: {e}")

            # 4. Guardar en el diccionario maestro
            # Preservamos las tiendas acumuladas si el producto ya existía
            tiendas_acumuladas = productos_dict[sku]['tiendas_disponibles'] if sku in productos_dict else [nombre_sede]
            
            productos_dict[sku] = {
                'fecha_extraccion': dt.datetime.now(dt.timezone(dt.timedelta(hours=-4))).isoformat(timespec="seconds"),
                'categoria': nombre_categoria,
                'sku': sku,
                'nombre': nombre,
                'precio_ref_final': precio_ref_final,
                'precio_sin_iva': precio_sin_iva,
                'imagen': img_url,
                'tiendas_disponibles': tiendas_acumuladas
            }
        
        guardar_csv_maestro(productos_dict, nombre_archivo, silencioso=True)
            
        boton_siguiente = soup.select_one('.pages-item-next a.next')
        if not boton_siguiente:
            break
            
        pagina_actual += 1

def guardar_csv_maestro(productos_dict, nombre_archivo="maestro_elplazas.csv", silencioso=False):
    if not productos_dict:
        return

    cabeceras = ['categoria', 'sku', 'nombre', 'precio_ref_final', 'precio_sin_iva', 'imagen', 'tiendas_disponibles', 'fecha_extraccion']
    
    with open(nombre_archivo, mode='w', newline='', encoding='utf-8') as archivo_csv:
        escritor = csv.DictWriter(archivo_csv, fieldnames=cabeceras)
        escritor.writeheader()
        
        for sku, datos in productos_dict.items():
            fila = datos.copy()
            fila['tiendas_disponibles'] = ", ".join([f"plazas {sede}" for sede in datos['tiendas_disponibles']])
            escritor.writerow(fila)
        
    if not silencioso:
        print(f"\n¡Se guardaron {len(productos_dict)} productos únicos en el archivo: {nombre_archivo}!")

if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from local_env import cargar_credenciales_plaza
    cargar_credenciales_plaza()
    print("=== INICIANDO EXTRACCIÓN MASIVA EN TIEMPO REAL (18 SEDES) ===")
    
    ARCHIVO_MAESTRO = "maestro_elplazas.csv"
    ARCHIVO_TRABAJO = "maestro_elplazas.tmp.csv"
    import os
    MI_EMAIL = os.environ.get("PLAZA_EMAIL")
    MI_PASSWORD = os.environ.get("PLAZA_PASSWORD")
    if not MI_EMAIL or not MI_PASSWORD:
        raise SystemExit("Faltan PLAZA_EMAIL y PLAZA_PASSWORD; no se inicia el scraping")
    
    playwright = browser = browser_page = None
    url_cdp = os.environ.get('PLAZA_CDP_URL')
    if url_cdp:
        if urlparse(url_cdp).hostname not in ('127.0.0.1', 'localhost'):
            raise RuntimeError('PLAZA_CDP_URL debe apuntar a localhost')
        playwright = sync_playwright().start()
        browser = playwright.chromium.connect_over_cdp(url_cdp)
        if not browser.contexts:
            raise RuntimeError('El navegador CDP no tiene un contexto abierto')
        browser_page = browser.contexts[0].new_page()
        sesion_global = SesionNavegador(browser_page)
    else:
        sesion_global = configurar_sesion_robusta()
    productos_dict = {}
    
    alguna_sede_autenticada = False
    
    for url_sede in SEDES_DISPONIBLES:
        nombre_sede = url_sede.split('//')[1].split('.')[0]
        print(f"\n--- Procesando Sede: {nombre_sede.upper()} ---")
        
        if not iniciar_sesion_magento(url_sede, MI_EMAIL, MI_PASSWORD, sesion_global):
            print("Saltando sede por fallo de autenticación...")
            continue
        if not alguna_sede_autenticada:
            guardar_csv_maestro(productos_dict, ARCHIVO_TRABAJO, silencioso=True)
            alguna_sede_autenticada = True
        
        lista_categorias = obtener_categorias(url_sede, sesion_global)
        if not lista_categorias:
            continue
            
        print(f"Se encontraron {len(lista_categorias)} categorías en plazas {nombre_sede}.\n")
        
        for cat in lista_categorias:
            scrapear_categoria(cat['url'], cat['nombre'], nombre_sede, productos_dict, sesion_global, ARCHIVO_TRABAJO)
            
    if not alguna_sede_autenticada:
        raise RuntimeError('Ninguna sede permitió iniciar sesión; se conserva el CSV anterior')
    guardar_csv_maestro(productos_dict, ARCHIVO_TRABAJO, silencioso=False)
    Path(ARCHIVO_TRABAJO).replace(ARCHIVO_MAESTRO)
    if browser_page:
        browser_page.close()
    if playwright:
        playwright.stop()
