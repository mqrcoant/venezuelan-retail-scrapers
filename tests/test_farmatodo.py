import copy
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import requests
import pipeline
from farmatodo import scraperfarmatodo as scraper


CITIES = {"CCS": {"city_name": "Caracas", "default_store_id": 1},
          "VAL": {"city_name": "Valencia", "default_store_id": 2}}


def producto():
    return {"internal_id": "001", "name": "Producto", "ean": "0012345678905",
            "ean_list": ["0012345678905"], "regional_availability": {
                city: {"city_name": config["city_name"], "default_store_id": config["default_store_id"],
                       "available": True, "full_price": 12.5, "offer_price": None,
                       "final_price": 12.5, "total_stock_zone": 4,
                       "scraped_at": "2026-11-28T12:00:00+00:00"}
                for city, config in CITIES.items()}}


def instancia():
    instance = scraper.FarmatodoScraper.__new__(scraper.FarmatodoScraper)
    instance.cities_map = copy.deepcopy(CITIES)
    instance.s = Mock()
    instance.api_key = "test-api"
    instance.token = instance.token_id = instance.id_customer = "test-session"
    instance.ean_cache = {"001": {"barcode": "0012345678905", "barcodeList": ["0012345678905"]}}
    return instance


class FarmatodoScraperTests(unittest.TestCase):
    def test_reutiliza_categorias_sin_consultar_api(self):
        instance = instancia()
        with tempfile.TemporaryDirectory() as directory, patch.object(scraper, "ROOT", Path(directory)):
            instance._save_json("categories_tree.json", [{"category_id": 1, "is_safe_for_algolia": True}])
            self.assertEqual(instance.discover_leaf_categories()[0]["category_id"], 1)
            instance.s.get.assert_not_called()

    @patch.object(scraper.time, "sleep")
    def test_red_agotada_no_se_convierte_en_categoria_completa(self, _sleep):
        instance = instancia()
        instance.s.get.side_effect = requests.ConnectionError("test")
        with self.assertRaisesRegex(RuntimeError, "5 fallos"):
            instance.fetch_category_city(1, "CCS")
        self.assertEqual(instance.s.get.call_count, 5)

    def test_token_expirado_falla_sin_reintentos_de_red(self):
        instance = instancia()
        instance.s.get.return_value.status_code = 401
        with self.assertRaisesRegex(RuntimeError, "session_tokens"):
            instance.fetch_category_city(1, "CCS")
        self.assertEqual(instance.s.get.call_count, 1)

    @patch.object(scraper.time, "sleep")
    def test_recupera_paginas_aunque_la_primera_tenga_menos_hits(self, _sleep):
        instance = instancia()
        first = Mock(status_code=200)
        first.json.return_value = {"items": [{"id": "1"}], "totalProducts": 2, "pages": 2}
        second = Mock(status_code=200)
        second.json.return_value = {"items": [{"id": "2"}], "totalProducts": 2, "pages": 2}
        instance.s.get.side_effect = [first, second]
        self.assertEqual(len(instance.fetch_category_city(1, "CCS")), 2)

    def test_no_acepta_categoria_truncada_por_limite_de_algolia(self):
        instance = instancia()
        response = Mock(status_code=200)
        response.json.return_value = {"items": [{"id": "1"}], "totalProducts": 1100, "pages": 46}
        instance.s.get.return_value = response
        with self.assertRaisesRegex(RuntimeError, "límite"):
            instance.fetch_category_city(1, "CCS")

    def test_categoria_vacia_explicitamente_es_valida(self):
        instance = instancia()
        response = Mock(status_code=200)
        response.json.return_value = {"items": [], "totalProducts": 0, "pages": 1}
        instance.s.get.return_value = response
        self.assertEqual(instance.fetch_category_city(1, "CCS"), [])

    def test_respuesta_sin_esquema_no_equivale_a_categoria_vacia(self):
        instance = instancia()
        response = Mock(status_code=200)
        response.json.return_value = {}
        instance.s.get.return_value = response
        with self.assertRaisesRegex(RuntimeError, "verificables"):
            instance.fetch_category_city(1, "CCS")

    def test_escritura_interrumpida_conserva_cache_anterior(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(scraper, "ROOT", Path(directory)):
            target = Path(directory) / "ean_cache.json"
            target.write_text('{"anterior": true}', encoding="utf-8")
            with patch.object(scraper.json, "dump", side_effect=RuntimeError("interrumpido")):
                with self.assertRaises(RuntimeError):
                    scraper.FarmatodoScraper._save_json("ean_cache.json", {})
            self.assertEqual(json.loads(target.read_text()), {"anterior": True})
            self.assertFalse(target.with_name(target.name + ".tmp").exists())

    def test_ciudad_fallida_no_se_marca_completa_y_puede_reanudarse(self):
        instance = instancia()
        item = {"id": "001", "mediaDescription": "Producto", "fullPrice": 12.5,
                "availableOnline": True, "outofstore": False}
        instance.fetch_category_city = Mock(side_effect=[[item], RuntimeError("red")])
        instance.enrich_eans_concurrent = Mock()
        with tempfile.TemporaryDirectory() as directory, patch.object(scraper, "ROOT", Path(directory)):
            target = Path(directory) / "farmatodo_multicity.json"
            target.write_text("anterior", encoding="utf-8")
            instance._save_json("ean_cache.json", instance.ean_cache)
            with self.assertRaises(RuntimeError):
                instance.run([1], resume=False)
            self.assertEqual(instance._load_json("completed_cities.json", []), ["CCS"])
            self.assertEqual(target.read_text(), "anterior")
            self.assertEqual(instance._load_json("ean_cache.json", {}), instance.ean_cache)
            instance.fetch_category_city = Mock(return_value=[item])
            instance.run([1], resume=True)
            instance.fetch_category_city.assert_called_once_with(1, "VAL", hits=24)
            output = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(scraper.validar_catalogo(output, CITIES)["ciudades"], 2)
            self.assertEqual(output[0]["ean"], "0012345678905")

    def test_resume_rechaza_cambio_de_categorias_sin_borrar_progreso(self):
        instance = instancia()
        with tempfile.TemporaryDirectory() as directory, patch.object(scraper, "ROOT", Path(directory)):
            instance._save_json("checkpoint_scope.json", {"category_ids": [1], "cities": sorted(CITIES)})
            with self.assertRaisesRegex(ValueError, "otras categorías"):
                instance.run([2], resume=True)
            self.assertEqual(instance._load_json("checkpoint_scope.json", {})["category_ids"], [1])


class FarmatodoPipelineTests(unittest.TestCase):
    def ejecutar(self, mode):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = root / "farmatodo"
            store.mkdir()
            (store / "session_tokens.json").write_text(json.dumps(dict.fromkeys(
                ["token", "tokenIdWebSafe", "idCustomerWebSafe"], "test-session")), encoding="utf-8")
            (store / "api_config.json").write_text('{"api_key": "test-api"}', encoding="utf-8")
            (store / "cities_stores_map.json").write_text(json.dumps(CITIES), encoding="utf-8")
            destination = root / "zz-finales/farmatodo/farmatodo_multicity.json"
            destination.parent.mkdir(parents=True)
            destination.write_text("anterior", encoding="utf-8")
            if mode == "sin_tokens":
                (store / "session_tokens.json").unlink()

            def run_script(*_args):
                data = [producto()]
                if mode == "sin_ciudad":
                    del data[0]["regional_availability"]["VAL"]
                if mode == "sin_precio":
                    data[0]["regional_availability"]["CCS"]["final_price"] = None
                if mode == "duplicado":
                    data *= 2
                source = store / "farmatodo_multicity.json"
                source.write_text(json.dumps(data), encoding="utf-8")
                timestamp = time.time() + (-60 if mode == "antiguo" else 5)
                os.utime(source, (timestamp, timestamp))
                (store / "completed_cities.json").write_text(json.dumps(
                    ["CCS"] if mode == "checkpoint_incompleto" else list(CITIES)), encoding="utf-8")
                return (1 if mode == "fallo" else 0), root / "logs/test.log"

            with patch.object(pipeline, "ROOT", root), patch.object(pipeline, "FINALES", root / "zz-finales"), \
                    patch.object(pipeline, "run_script", side_effect=run_script) as run:
                result = pipeline.run_store("farmatodo", 60, "test")
            if mode == "sin_tokens":
                self.assertEqual(result["estado"], "pendiente")
                run.assert_not_called()
            elif mode == "ok":
                self.assertEqual(result["estado"], "ok", result)
                self.assertEqual(result["archivos"][0]["ciudades"], 2)
                self.assertEqual(result["archivos"][0]["registros_regionales"], 2)
                self.assertEqual(json.loads(destination.read_text())[0]["ean"], "0012345678905")
                return
            else:
                self.assertEqual(result["estado"], "error", result)
            self.assertEqual(destination.read_text(), "anterior")

    def test_publica_json_nativo_preservando_ciudades_y_ean(self):
        self.ejecutar("ok")

    def test_no_ejecuta_sin_tokens(self):
        self.ejecutar("sin_tokens")

    def test_salida_antigua_no_se_publica(self):
        self.ejecutar("antiguo")

    def test_ciudad_ausente_no_se_publica(self):
        self.ejecutar("sin_ciudad")

    def test_precio_ausente_no_se_publica(self):
        self.ejecutar("sin_precio")

    def test_duplicados_no_se_publican(self):
        self.ejecutar("duplicado")

    def test_checkpoint_incompleto_no_se_publica(self):
        self.ejecutar("checkpoint_incompleto")

    def test_scraper_fallido_no_reemplaza_catalogo(self):
        self.ejecutar("fallo")

    def test_cli_solo_reanuda_si_se_solicita(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for resume in (False, True):
                argv = ["pipeline.py", "--store", "farmatodo"] + (["--resume"] if resume else [])
                seen = []
                def run(*_args):
                    seen.append(os.environ["FARMATODO_RESUME"])
                    return {"tienda": "farmatodo", "estado": "pendiente"}
                with patch("sys.argv", argv), patch.dict(os.environ, {"FARMATODO_RESUME": "1"}), \
                        patch.object(pipeline, "LOGS", root / "logs"), \
                        patch.object(pipeline, "FINALES", root / "zz-finales"), \
                        patch.object(pipeline, "run_store", side_effect=run):
                    self.assertEqual(pipeline.main(), 1)
                self.assertEqual(seen, ["1" if resume else "0"])


if __name__ == "__main__":
    unittest.main()
