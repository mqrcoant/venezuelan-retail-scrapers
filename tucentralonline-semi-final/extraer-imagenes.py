"""Añade URL de imagen al consolidado de TuCentral sin volver a extraer precios.

Prueba: python tucentralonline-semi-final/extraer-imagenes.py --limite 5
Completo: python tucentralonline-semi-final/extraer-imagenes.py
Reanuda automáticamente desde logs/tucentral_imagenes_checkpoint.jsonl.
"""

from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from openpyxl import load_workbook


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'zz-finales' / 'tucentralonline' / 'inventario_consolidado_tucentral.xlsx'
OUTPUT = SOURCE.with_name('inventario_consolidado_tucentral_con_imagenes.xlsx')
CHECKPOINT = ROOT / 'logs' / 'tucentral_imagenes_checkpoint.jsonl'


def imagen_de_pagina(html: str, pagina_url: str) -> str:
    soup = BeautifulSoup(html, 'html.parser')
    etiqueta = soup.find('meta', attrs={'property': 'og:image'})
    candidato = etiqueta.get('content', '').strip() if etiqueta else ''
    if not candidato:
        imagen = soup.select_one('img.wp-post-image')
        candidato = (imagen.get('data-large_image') or imagen.get('src') or '').strip() if imagen else ''
    imagen_url = urljoin(pagina_url, candidato)
    return imagen_url if candidato and urlparse(imagen_url).scheme in ('http', 'https') else ''


def consultar_imagen(session: requests.Session, url: str) -> tuple[str, str]:
    if urlparse(url).netloc.lower() not in ('tucentralonline.com', 'www.tucentralonline.com'):
        return '', 'url_invalida'
    for intento in range(3):
        try:
            respuesta = session.get(url, timeout=30)
        except requests.RequestException as exc:
            if intento == 2:
                raise RuntimeError(f'Error de red en {url}: {exc}') from exc
            time.sleep(5 * (intento + 1))
            continue
        if respuesta.status_code in (429, 500, 502, 503, 504):
            if intento == 2:
                raise RuntimeError(f'HTTP {respuesta.status_code} en {url}')
            time.sleep(5 * (intento + 1))
            continue
        if respuesta.status_code not in (200, 404, 410):
            raise RuntimeError(f'HTTP {respuesta.status_code} en {url}')
        if respuesta.status_code == 404:
            return '', 'pagina_ausente'
        if 'Wordfence' in respuesta.text or 'Tu acceso a este sitio ha sido limitado' in respuesta.text:
            raise RuntimeError(f'Bloqueo de acceso en {url}')
        imagen = imagen_de_pagina(respuesta.text, respuesta.url)
        return imagen, 'ok' if imagen else 'sin_imagen'
    raise RuntimeError(f'No se pudo consultar {url}')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--limite', type=int, help='consulta solo esta cantidad de URL nuevas, para probar')
    parser.add_argument('--reiniciar', action='store_true', help='descarta el checkpoint de imágenes')
    args = parser.parse_args()
    if args.limite is not None and args.limite < 1:
        parser.error('--limite debe ser positivo')
    if not SOURCE.is_file():
        raise FileNotFoundError(SOURCE)

    libro = load_workbook(SOURCE)
    hoja = libro.active
    columnas = {celda.value: celda.column for celda in hoja[1]}
    if 'URL del Producto' not in columnas:
        raise RuntimeError('El consolidado no tiene la columna URL del Producto')
    url_col = columnas['URL del Producto']
    urls = [str(hoja.cell(fila, url_col).value or '').strip() for fila in range(2, hoja.max_row + 1)]
    urls_unicas = list(dict.fromkeys(url for url in urls if url))

    CHECKPOINT.parent.mkdir(parents=True, exist_ok=True)
    if args.reiniciar:
        CHECKPOINT.unlink(missing_ok=True)
    guardadas = {}
    if CHECKPOINT.exists():
        with CHECKPOINT.open(encoding='utf-8') as archivo:
            for linea in archivo:
                registro = json.loads(linea)
                guardadas[registro['url']] = registro
    pendientes = [url for url in urls_unicas if url not in guardadas]
    if args.limite is not None:
        pendientes = pendientes[:args.limite]
    print(f'{len(urls_unicas)} URL únicas; {len(guardadas)} guardadas; {len(pendientes)} por consultar', flush=True)

    session = requests.Session()
    session.headers.update({'User-Agent': 'Mozilla/5.0', 'Accept': 'text/html,application/xhtml+xml'})
    with CHECKPOINT.open('a', encoding='utf-8') as archivo:
        for indice, url in enumerate(pendientes, 1):
            imagen, estado = consultar_imagen(session, url)
            registro = {'url': url, 'imagen': imagen, 'estado': estado}
            archivo.write(json.dumps(registro, ensure_ascii=False) + '\n')
            archivo.flush()
            guardadas[url] = registro
            print(f'{indice}/{len(pendientes)} {estado}: {url}', flush=True)
            time.sleep(random.uniform(2.5, 4.0))

    faltan = [url for url in urls_unicas if url not in guardadas]
    if faltan:
        print(f'Prueba o corrida parcial: faltan {len(faltan)} URL; reejecuta sin --limite.', flush=True)
        return
    imagen_col = hoja.max_column + 1
    hoja.cell(1, imagen_col, 'Imagen')
    for fila, url in enumerate(urls, 2):
        hoja.cell(fila, imagen_col, guardadas.get(url, {}).get('imagen', ''))
    temporal = OUTPUT.with_name(OUTPUT.stem + '.tmp.xlsx')
    libro.save(temporal)
    temporal.replace(OUTPUT)
    encontradas = sum(bool(registro['imagen']) for registro in guardadas.values() if registro['url'] in urls_unicas)
    print(f'Excel: {OUTPUT} | imágenes encontradas: {encontradas}/{len(urls_unicas)}', flush=True)


if __name__ == '__main__':
    main()
