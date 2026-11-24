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


if __name__ == '__main__':
    unittest.main()
