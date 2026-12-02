import os
import ast
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import pandas as pd
import pipeline
from plansuarez import scrprplansuarez as scraper


class PipelineTests(unittest.TestCase):
    def test_rutas_de_todas_las_tiendas_existen(self):
        for script, _, _ in pipeline.STORES.values():
            self.assertTrue((pipeline.ROOT / script).is_file(), script)

    def test_scrapers_no_escriben_en_la_carpeta_finales_anterior(self):
        for script, _, _ in pipeline.STORES.values():
            tree = ast.parse((pipeline.ROOT / script).read_text(encoding='utf-8-sig'))
            self.assertFalse(any(isinstance(node, ast.Constant) and node.value == 'finales'
                                 for node in ast.walk(tree)), script)

    def ejecutar_plansuarez(self, mode):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'plansuarez').mkdir()
            finales = root / 'zz-finales'
            output = finales / 'plansuarez/catalogo_plansuarez.xlsx'
            output.parent.mkdir(parents=True)
            output.write_bytes(b'catalogo anterior')

            def run_script(*_args):
                if mode != 'fallo':
                    row = dict.fromkeys(scraper.COLUMNAS, '') | {
                        'product_id': '1', 'ean': '0012345678905', 'nombre': 'Arroz',
                        'producto_url': 'https://www.plansuarez.com/?product_id=1',
                        'precio_con_iva_bs': '1234.56', 'precio_principal': '1234.56',
                        'moneda_precio_principal': 'Bs',
                        'fecha_extraccion': '2026-12-01T14:30:00-04:00',
                    }
                    if mode == 'sin_precio':
                        row['precio_con_iva_bs'] = ''
                    source = root / 'plansuarez/catalogo_plansuarez.csv'
                    scraper.guardar_csv([row, row] if mode == 'duplicado' else [row], source)
                    if mode == 'esquema':
                        source.write_text('product_id,nombre\n1,Arroz\n', encoding='utf-8-sig')
                    timestamp = time.time() + (5 if mode != 'antiguo' else -60)
                    os.utime(source, (timestamp, timestamp))
                return (1 if mode == 'fallo' else 0), root / 'logs/prueba.log'

            with patch.object(pipeline, 'ROOT', root), patch.object(pipeline, 'FINALES', finales), \
                    patch.object(pipeline, 'run_script', side_effect=run_script):
                result = pipeline.run_store('plansuarez', 10, 'prueba')
            if mode == 'ok':
                self.assertEqual(result['estado'], 'ok', result)
                self.assertEqual(result['archivos'][0]['filas'], 1)
                frame = pd.read_excel(output, dtype={'ean': str})
                self.assertEqual(frame.iloc[0]['ean'], '0012345678905')
                self.assertEqual(frame.iloc[0]['precio_con_iva_bs'], 1234.56)
                self.assertEqual(frame.iloc[0]['fecha_extraccion'], '2026-12-01T14:30:00-04:00')
            else:
                self.assertEqual(result['estado'], 'error', result)
                self.assertEqual(output.read_bytes(), b'catalogo anterior')

    def test_publica_plansuarez_con_identificadores_de_texto(self):
        self.ejecutar_plansuarez('ok')

    def test_fallo_del_scraper_conserva_excel(self):
        self.ejecutar_plansuarez('fallo')

    def test_csv_antiguo_no_es_corrida_nueva(self):
        self.ejecutar_plansuarez('antiguo')

    def test_precio_no_verificado_conserva_excel(self):
        self.ejecutar_plansuarez('sin_precio')

    def test_esquema_incompleto_conserva_excel(self):
        self.ejecutar_plansuarez('esquema')

    def test_identidades_duplicadas_conservan_excel(self):
        self.ejecutar_plansuarez('duplicado')

    def test_fecha_ausente_o_vacia_no_publica_excel(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'catalogo.csv'
            output = Path(directory) / 'salida'
            for row in ({'ean': '00123'}, {'ean': '00123', 'fecha_extraccion': ''},
                        {'ean': '00123', 'fecha_extraccion': 'no es fecha'}):
                pd.DataFrame([row]).to_csv(source, index=False)
                with self.assertRaises(ValueError):
                    pipeline.publish_csv(source, output)
                self.assertFalse(output.exists())

    def test_fecha_existente_se_conserva_sin_reetiquetar(self):
        for column, value in (('fecha_extraccion', '14-11-2026'),
                              ('Fecha de Extraccion', '2026-11-14 12:30:00')):
            self.assertEqual(pipeline.validate_extraction_dates(pd.DataFrame({column: [value]})), column)

    def test_fecha_dia_mes_no_se_interpreta_como_mes_dia(self):
        dates = pipeline.parse_extraction_dates(pd.Series(['01-12-2026', '02-12-2026']))
        self.assertEqual(dates.dt.month.tolist(), [12, 12])
        self.assertEqual(dates.dt.day.tolist(), [1, 2])

    def test_seleccion_buenos_incluye_tucentral_y_excluye_no_aprobados(self):
        stores = pipeline.good_stores()
        self.assertEqual(len(stores), 13)
        self.assertIn('tucentralonline', stores)
        self.assertFalse(set(stores) & {'tantovital', 'farmatencion', 'farma-actual', 'plansuarez'})


if __name__ == '__main__':
    unittest.main()
