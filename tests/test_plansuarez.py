from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from plansuarez import scrprplansuarez as scraper


def respuesta(html, url="https://www.plansuarez.com/index.php?route=product/category&path=1"):
    return Mock(text=html, url=url, raise_for_status=Mock())


def tarjeta(product_id="1"):
    return f'''<div class="product-layout"><div class="caption"><div class="name">
      <a href="index.php?route=product/product&amp;product_id={product_id}">Arroz</a>
      </div></div><input name="product_id" value="{product_id}">
      <div class="price"><span class="price-normal">Bs 1,234.56</span>
      <span class="price-tax">Sin impuestos: Bs 1,064.28</span></div></div>'''


def pagina(product_id="1", paginas=1, siguiente=""):
    return (f'<div class="main-products">{tarjeta(product_id)}</div>'
            f'<div class="pagination-results"><div class="text-right">( {paginas} Páginas)</div>'
            f'<ul class="pagination">{siguiente}</ul></div>').replace('( ', '(')


def producto():
    return dict.fromkeys(scraper.COLUMNAS, "") | {
        "product_id": "1", "ean": "0012345678905", "nombre": "Arroz",
        "producto_url": "https://www.plansuarez.com/index.php?route=product/product&product_id=1",
        "precio_con_iva_bs": "1234.56", "precio_principal": "1234.56",
        "moneda_precio_principal": "Bs",
    }


class PlanSuarezTests(unittest.TestCase):
    def test_verificacion_http_200_no_es_catalogo(self):
        session = Mock()
        session.get.return_value = respuesta('<title>One moment, please...</title>')
        with self.assertRaisesRegex(RuntimeError, "verificación"):
            scraper.obtener_categorias(session)

    def test_menu_ausente_no_es_exito(self):
        session = Mock()
        session.get.return_value = respuesta('<title>Tienda</title>')
        with self.assertRaisesRegex(RuntimeError, "categorías"):
            scraper.obtener_categorias(session)

    def test_deduplica_y_resuelve_categorias_relativas(self):
        session = Mock()
        link = '<a href="index.php?route=product/category&amp;path=1">Víveres</a>'
        session.get.return_value = respuesta(
            '<div id="main-menu"><ul class="j-menu"><li class="main-menu-item">'
            f'{link}<div class="dropdown-menu">{link}{link}</div></li></ul></div>')
        categorias = scraper.obtener_categorias(session)
        self.assertEqual(len(categorias), 1)
        self.assertTrue(categorias[0]["url"].startswith(scraper.BASE_URL))

    def test_precios_y_ean_con_ceros(self):
        bloque = scraper.BeautifulSoup(tarjeta(), "html.parser")
        precios = scraper.extraer_precios(bloque)
        self.assertEqual(str(precios["precio_con_iva_bs"]), "1234.56")
        self.assertEqual(str(precios["precio_sin_iva_bs"]), "1064.28")
        self.assertEqual(scraper.extraer_ean_de_imagen('/0012345678905-500x500h.jpg'), '0012345678905')

    @patch.object(scraper.time, "sleep")
    def test_recorre_todas_las_paginas(self, _sleep):
        siguiente = '<a class="next" href="?route=product/category&amp;path=1&amp;page=2">Siguiente</a>'
        session = Mock()
        session.get.side_effect = [respuesta(pagina("1", 2, siguiente)), respuesta(pagina("2", 2))]
        productos = scraper.scrapear_categoria(session, {"url": scraper.BASE_URL + '?path=1',
                                                        "categoria_padre": "Víveres", "subcategoria": "Arroz"})
        self.assertEqual([p["product_id"] for p in productos], ["1", "2"])

    def test_no_publica_paginacion_truncada(self):
        session = Mock()
        session.get.return_value = respuesta(pagina(paginas=2))
        with self.assertRaisesRegex(RuntimeError, "siguiente"):
            scraper.scrapear_categoria(session, {"url": scraper.BASE_URL, "categoria_padre": "A", "subcategoria": "B"})

    @patch.object(scraper.time, "sleep")
    def test_ficha_fallida_no_reutiliza_precio_del_listado(self, _sleep):
        session = Mock()
        session.get.return_value = respuesta('<title>One moment, please...</title>')
        productos = [producto()]
        scraper.completar_precios_desde_fichas(session, productos)
        self.assertIsNone(productos[0]["precio_con_iva_bs"])
        with self.assertRaises(ValueError):
            scraper.validar_productos(productos)

    def test_categoria_fallida_conserva_csv_anterior(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'catalogo.csv'
            target.write_text('catalogo anterior', encoding='utf-8')
            with patch.object(scraper, 'obtener_categorias', return_value=[
                {"categoria_padre": "A", "subcategoria": "B"}, {"categoria_padre": "C", "subcategoria": "D"}
            ]), patch.object(scraper, 'scrapear_categoria', side_effect=[[producto()], RuntimeError('fallo')]), \
                    patch.object(scraper, 'completar_precios_desde_fichas'):
                with self.assertRaises(RuntimeError):
                    scraper.ejecutar(Mock(), target)
            self.assertEqual(target.read_text(encoding='utf-8'), 'catalogo anterior')

    def test_corrida_completa_deduplica_productos(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'catalogo.csv'
            with patch.object(scraper, 'obtener_categorias', return_value=[{"categoria_padre": "A", "subcategoria": "B"}]), \
                    patch.object(scraper, 'scrapear_categoria', return_value=[producto(), producto()]), \
                    patch.object(scraper, 'completar_precios_desde_fichas'):
                scraper.ejecutar(Mock(), target)
            with target.open(encoding='utf-8-sig', newline='') as source:
                rows = list(scraper.csv.DictReader(source))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['ean'], '0012345678905')


if __name__ == '__main__':
    unittest.main()
