import csv
import importlib.util
from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]


def load_scraper(name, relative_path):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FechasExtraccionTests(unittest.TestCase):
    def test_normalizador_conserva_fecha_con_distintos_encabezados(self):
        with patch('os.path.exists', return_value=False):
            normalizer = load_scraper('normalizador_fechas', 'backoffice/normalizador.py')
        import pandas as pd
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'entrada.csv'
            output = Path(directory) / 'salida.csv'
            for column in ('fecha_extraccion', 'Fecha de Extraccion', 'scraped_at', 'FECHA ORIGEN'):
                pd.DataFrame({'nombre': ['Arroz'], column: ['2026-12-01T10:00:00-04:00']}).to_csv(source, index=False)
                with patch('builtins.print'):
                    normalizer.normalizar_dataset(str(source), str(output))
                frame = pd.read_csv(output, dtype=str)
                self.assertEqual(frame.iloc[0]['fecha_extraccion'], '2026-12-01T10:00:00-04:00')

    def test_madison_respeta_retry_after_sin_publicar_catalogo_parcial(self):
        scraper = load_scraper('madison_reintentos', 'madison-final/scrap-madisoncenter.py')
        response = Mock(status_code=429, headers={'Retry-After': '60'})
        with patch.object(scraper.requests, 'Session') as session, patch.object(scraper.time, 'sleep') as sleep:
            session.return_value.get.return_value = response
            with self.assertRaises(RuntimeError):
                scraper.scrapear_madison_shopify([{'categoria': 'Alimentos', 'url_path': '/collections/alimentos'}],
                                                'https://www.madisoncenter.com')
            self.assertEqual([call.args[0] for call in sleep.call_args_list], [60, 60])

    def test_celicor_guarda_fecha_de_captura_y_ean_como_texto(self):
        scraper = load_scraper('celicor_fechas', 'celicor-final/scrpr-celicor-cast.py')
        response = Mock(status_code=200)
        response.json.return_value = {'items': [{'id': '1', 'sku': '0012345678905'}], 'hasMore': False}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'catalogo.csv'
            with patch.object(scraper, 'OUTPUT_FILE', output), patch.object(scraper.session, 'get', return_value=response):
                scraper.scrape_celicor()
            with output.open(encoding='utf-8-sig', newline='') as source:
                row = next(csv.DictReader(source))
            self.assertEqual(row['ean_sku'], '0012345678905')
            self.assertEqual(datetime.fromisoformat(row['fecha_extraccion']).utcoffset(), timedelta(hours=-4))

    def test_celicor_no_reemplaza_catalogo_si_falla_una_pagina(self):
        scraper = load_scraper('celicor_fallo', 'celicor-final/scrpr-celicor-cast.py')
        first = Mock(status_code=200)
        first.json.return_value = {'items': [{'id': '1', 'sku': '00123'}], 'hasMore': True}
        failed = Mock(status_code=503, headers={})
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'catalogo.csv'
            output.write_text('anterior', encoding='utf-8')
            with patch.object(scraper, 'OUTPUT_FILE', output), \
                    patch.object(scraper.session, 'get', side_effect=[first, failed, failed, failed]), \
                    patch.object(scraper.time, 'sleep'):
                with self.assertRaises(RuntimeError):
                    scraper.scrape_celicor()
            self.assertEqual(output.read_text(encoding='utf-8'), 'anterior')

    def test_celicor_no_reintenta_durante_mantenimiento(self):
        scraper = load_scraper('celicor_mantenimiento', 'celicor-final/scrpr-celicor-cast.py')
        failed = Mock(status_code=503, headers={'Retry-After': '3600'})
        with patch.object(scraper.session, 'get', return_value=failed) as request, patch.object(scraper.time, 'sleep') as sleep:
            with self.assertRaisesRegex(RuntimeError, '3600s'):
                scraper.scrape_celicor()
            self.assertEqual(request.call_count, 1)
            sleep.assert_not_called()

    def test_consolidado_tucentral_conserva_fecha_mas_antigua_por_sede(self):
        scraper = load_scraper('tucentral_fechas', 'tucentralonline-semi-final/scraper-centralmad.py')
        base = {'SKU': '00123', 'Nombre': 'Arroz', 'Categoría 1': 'Víveres', 'Categoría 2': 'Arroz',
                'Precio': 2.5, 'Stock Level': 1, 'Estado de Stock': 'instock', 'URL del Producto': 'https://example.com/arroz'}
        rows = [{**base, 'Sede': 'A', 'fecha_extraccion': '2026-12-01T12:00:00-04:00'},
                {**base, 'Sede': 'B', 'fecha_extraccion': '2026-12-01T13:00:00-04:00'}]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'consolidado.xlsx'
            with patch('builtins.print'):
                detail = scraper.procesar_y_guardar_excel(rows, output)
            import pandas as pd
            consolidated = pd.read_excel(output, dtype={'SKU': str})
            self.assertEqual(consolidated.iloc[0]['fecha_extraccion'], rows[0]['fecha_extraccion'])
            self.assertEqual(detail['fecha_extraccion'].tolist(), [row['fecha_extraccion'] for row in rows])
            self.assertEqual(consolidated.iloc[0]['SKU'], '00123')


if __name__ == '__main__':
    unittest.main()
