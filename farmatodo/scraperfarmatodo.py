import json
import argparse
import math
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

ROOT = Path(__file__).resolve().parent
TX = "https://api-transactional.farmatodo.com"
GW = "https://gw-backend-ve.farmatodo.com"
WEB = "https://www.farmatodo.com.ve"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36"
)


def validar_catalogo(productos, ciudades):
    """Comprueba identidad, precios y cobertura regional antes de publicar."""
    if not isinstance(productos, list) or not productos or not ciudades:
        raise ValueError("Farmatodo no produjo un catálogo y ciudades verificables")
    esperadas = set(ciudades)
    encontradas = set()
    identificadores = set()
    regiones = 0
    for producto in productos:
        pid = producto.get("internal_id")
        if not isinstance(pid, str) or not pid or pid in identificadores or not producto.get("name"):
            raise ValueError("Farmatodo tiene productos sin identidad, sin nombre o duplicados")
        identificadores.add(pid)
        disponibilidad = producto.get("regional_availability")
        if not isinstance(disponibilidad, dict) or not disponibilidad:
            raise ValueError(f"Producto {pid} sin disponibilidad regional verificable")
        for ciudad, registro in disponibilidad.items():
            if ciudad not in esperadas:
                raise ValueError(f"Ciudad inesperada en el catálogo: {ciudad}")
            for campo in ("full_price", "final_price"):
                precio = registro.get(campo)
                if isinstance(precio, bool) or not isinstance(precio, (int, float)) or not math.isfinite(precio) or precio < 0:
                    raise ValueError(f"Precio inválido: {pid}, {ciudad}, {campo}")
            if not isinstance(registro.get("available"), bool) or not registro.get("scraped_at"):
                raise ValueError(f"Falta disponibilidad o fecha: {pid}, {ciudad}")
            if str(registro.get("default_store_id")) != str(ciudades[ciudad]["default_store_id"]):
                raise ValueError(f"Sede incorrecta: {pid}, {ciudad}")
            encontradas.add(ciudad)
            regiones += 1
    if encontradas != esperadas:
        raise ValueError(f"Cobertura incompleta: {len(encontradas)} de {len(esperadas)} ciudades")
    return {"filas": len(productos), "ciudades": len(encontradas), "registros_regionales": regiones}


class FarmatodoScraper:
    def __init__(self, cities_cache_file: str = "cities_stores_map.json", ean_cache_file: str = "ean_cache.json"):
        self.cities_cache_file = cities_cache_file
        self.ean_cache_file = ean_cache_file

        self.s = requests.Session()
        retry = Retry(
            total=4,
            backoff_factor=1.5,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["GET", "POST"],
        )
        adapter = HTTPAdapter(max_retries=retry, pool_connections=20, pool_maxsize=20)
        self.s.mount("https://", adapter)
        self.s.headers.update({
            "country": "VEN",
            "source": "RESPONSIVE",
            "Content-Type": "application/json",
            "Accept": "application/json, text/plain, */*",
            "Origin": WEB,
            "User-Agent": UA,
        })

        self.ean_cache: Dict[str, Any] = self._load_json(self.ean_cache_file, default={})
        self.api_key = (os.environ.get("FARMATODO_API_KEY")
                        or self._load_json("api_config.json", default={}).get("api_key"))
        if not self.api_key:
            raise RuntimeError("Falta FARMATODO_API_KEY o api_config.json con api_key")

        # Carga los tokens desde session_tokens.json (en lugar de llamar a create_session)
        tokens = self._load_json("session_tokens.json", default=None)
        if not isinstance(tokens, dict) or not all(tokens.get(key) for key in (
                "token", "tokenIdWebSafe", "idCustomerWebSafe")):
            raise RuntimeError("Falta session_tokens.json con token, tokenIdWebSafe e idCustomerWebSafe")
        self.id_customer = tokens["idCustomerWebSafe"]
        self.token_id = tokens["tokenIdWebSafe"]
        self.token = tokens["token"]
        self.jwt = tokens.get("accessToken", "")

        self.cities_map: Dict[str, Any] = self.load_or_build_cities()

    @staticmethod
    def _load_json(path: str, default: Any) -> Any:
        path = ROOT / path
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8-sig") as f:
                return json.load(f)
        return default

    @staticmethod
    def _save_json(path: str, data: Any) -> None:
        path = ROOT / path
        temporary = path.with_name(path.name + ".tmp")
        try:
            with temporary.open("w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)

    # 1) Creación automática de sesión anónima
    def create_session(self) -> None:
        r = self.s.post(
            f"{TX}/crm/w/VE/v1/customers",
            params={"anonymous": "true", "keyClient": "12345", "latitude": 10.5013, "longitude": -66.8454},
            headers={"device-id": "ANONIMO"},
            json={"dataManagement": True, "termsAndConditions": True},
            timeout=20,
        )
        r.raise_for_status()
        d = r.json()["data"]
        ds, jwt = d["tokensDatastore"], d["tokensJwt"]
        self.id_customer = ds["idCustomerWebSafe"]
        self.token_id = ds["tokenIdWebSafe"]
        self.token = ds["token"]
        self.jwt = jwt["accessToken"]
        print("[+] Sesión anónima creada")

    def _bearer(self) -> Dict[str, str]:
        return {"Authorization": f"Bearer {self.jwt}"}

    # 2) Mapa de las 56 ciudades con fallback si alguna da 409 en /nearby
    def load_or_build_cities(self) -> Dict[str, Any]:
        cached = self._load_json(self.cities_cache_file, default=None)
        if cached:
            return cached

        r = self.s.get(
            f"{TX}/catalog/r/VE/v1/cities/active/geo-zone/",
            params={"deliveryType": "EXPRESS", "key": self.api_key},
            headers=self._bearer(),
            timeout=20,
        )
        r.raise_for_status()
        cities_map = {}

        for c in r.json().get("data", []):
            if not c.get("active"):
                continue
            cid = c["cityId"]
            default_store = c.get("defaultStoreId")
            nearby_ids = []

            r_near = self.s.get(
                f"{TX}/route/r/VE/v1/stores/nearby",
                params={"cityId": cid},
                headers=self._bearer(),
                timeout=15,
            )
            if r_near.status_code == 200:
                nearby_ids = [s["id"] for s in r_near.json().get("nearbyStores", []) if "id" in s]

            if default_store and default_store not in nearby_ids:
                nearby_ids.insert(0, default_store)

            if nearby_ids:
                cities_map[cid] = {
                    "city_id": cid,
                    "city_name": c["cityName"],
                    "default_store_id": default_store or nearby_ids[0],
                    "nearby_stores": nearby_ids,
                }
            time.sleep(0.1)

        if not cities_map:
            raise RuntimeError("Farmatodo no entregó ciudades activas; se conserva el caché anterior")
        self._save_json(self.cities_cache_file, cities_map)
        return cities_map

    def discover_leaf_categories(self, max_id: int = 350, city_id: str = "CCS") -> List[Dict[str, Any]]:
        """
        Escanea los IDs secuenciales de categoría pidiendo hits=1 (solo metadatos).
        Guarda en categories_tree.json las categorías válidas y filtra las que tienen < 1000 items.
        """
        cached = self._load_json("categories_tree.json", default=None)
        if cached:
            return cached
        store = str(self.cities_map[city_id]["default_store_id"])
        valid_categories = []

        for cat_id in range(1, max_id + 1):
            params = {
                "token": self.token,
                "tokenIdWebSafe": self.token_id,
                "idCustomerWebSafe": self.id_customer,
                "key": self.api_key,
                "idStoreGroup": store,
                "storeId": store,
                "city": city_id,
                "categoryId": cat_id,
                "deliveryType": "EXPRESS",
                "source": "WEB",
                "hitsPerPage": 1,
                "page": 0,
            }
            r = self.s.get(
                f"{GW}/ah/api/categoryEndpoint/getProductsFromCategoryAlgolia",
                params=params,
                timeout=15,
            )
            if r.status_code in (401, 409):
                raise RuntimeError("Renueva session_tokens.json desde Chrome (HTTP 401/409)")
            if r.status_code != 404:
                r.raise_for_status()
            if r.status_code == 200:
                data = r.json()
                total = int(data.get("totalProducts", 0))
                items = data.get("items", [])
                if total > 0 and items:
                    sample = items[0]
                    cat_info = {
                        "category_id": cat_id,
                        "total_products": total,
                        "department": sample.get("departments", [None])[0],
                        "category_name": sample.get("categorie"),
                        "subcategory_name": sample.get("subCategory"),
                        "is_safe_for_algolia": total < 1000,
                    }
                    valid_categories.append(cat_info)
                    print(f"[+] ID {cat_id}: {total} items | {cat_info['department']} > {cat_info['category_name']} > {cat_info['subcategory_name']}")
            time.sleep(0.08)

        if not valid_categories:
            raise RuntimeError("Farmatodo no entregó categorías válidas; no se reemplaza el caché")
        self._save_json("categories_tree.json", valid_categories)
        return valid_categories

    # 3) Catálogo paginado por categoría y ciudad
    # 3) Catálogo paginado por categoría y ciudad con reintentos de stream/red
    def fetch_category_city(self, category_id: int, city_id: str, hits: int = 24) -> List[Dict[str, Any]]:
        city_cfg = self.cities_map[city_id]
        store = str(city_cfg["default_store_id"])
        all_items = []
        page = 0

        while True:
            if page * hits >= 1000:
                raise RuntimeError(f"Categoría incompleta por límite de 1000 productos: {city_id}, {category_id}")

            params = [
                ("token", self.token),
                ("tokenIdWebSafe", self.token_id),
                ("idCustomerWebSafe", self.id_customer),
                ("key", self.api_key),
                ("idStoreGroup", store),
                ("storeId", store),
                ("city", city_id),
                ("categoryId", category_id),
                ("deliveryType", "EXPRESS"),
                ("source", "WEB"),
                ("hitsPerPage", hits),
                ("page", page),
            ]
            for s_id in city_cfg.get("nearby_stores", [store]):
                params.append(("nearbyStores", str(s_id)))

            # Reintento explícito ante cortes de socket (WinError 10054 / ChunkedEncodingError)
            resp_json = None
            for attempt in range(1, 6):
                try:
                    r = self.s.get(
                        f"{GW}/ah/api/categoryEndpoint/getProductsFromCategoryAlgolia",
                        params=params,
                        timeout=30,
                    )
                    if r.status_code in (401, 409):
                        raise RuntimeError("Renueva session_tokens.json desde Chrome (HTTP 401/409)")

                    r.raise_for_status()
                    resp_json = r.json()
                    break
                except (requests.exceptions.ChunkedEncodingError,
                        requests.exceptions.ConnectionError,
                        requests.exceptions.RetryError,
                        requests.exceptions.HTTPError,
                        requests.exceptions.Timeout) as net_err:
                    wait_sec = attempt * 3
                    print(f"[!] Corte de red en {city_id} cat={category_id} page={page} (intento {attempt}/5): {type(net_err).__name__}. Esperando {wait_sec}s...")
                    time.sleep(wait_sec)
                    # Forzar cierre de sockets viejos del pool
                    self.s.close()

            if resp_json is None:
                raise RuntimeError(f"Categoría incompleta tras 5 fallos de red: {city_id}, {category_id}")

            if not isinstance(resp_json, dict) or not isinstance(resp_json.get("items"), list):
                raise RuntimeError(f"Respuesta sin productos verificables: {city_id}, {category_id}")
            items = resp_json["items"]
            total = int(resp_json.get("totalProducts") or 0)
            total_pages = int(resp_json.get("pages") or 0)
            if total > 1000:
                raise RuntimeError(f"Categoría supera el límite de 1000 productos: {city_id}, {category_id}")
            if not items:
                if page == 0 and "totalProducts" in resp_json and total == 0:
                    break
                raise RuntimeError(f"Página vacía antes de completar categoría: {city_id}, {category_id}")

            all_items.extend(items)
            if total_pages < 1:
                raise RuntimeError(f"Falta paginación verificable: {city_id}, {category_id}")
            page += 1

            if page >= total_pages:
                if total and len(all_items) != total:
                    raise RuntimeError(f"Cobertura de categoría incompleta: {city_id}, {category_id}")
                break
            time.sleep(0.18)

        return all_items

    # 4) Extracción de EAN desde app-root-state -> pdp-index-<id>
    def fetch_single_ean(self, product_id: str) -> Dict[str, Any]:
        try:
            r = self.s.get(
                f"{WEB}/producto/{product_id}",
                headers={"Accept": "text/html,application/xhtml+xml"},
                timeout=25,
            )
            if r.status_code != 200:
                return {"barcode": None, "barcodeList": []}

            m = re.search(r'<script id="app-root-state" type="application/json">(.*?)</script>', r.text, re.S)
            if not m:
                return {"barcode": None, "barcodeList": []}

            raw = m.group(1)
            for a, b in (("&q;", '"'), ("&s;", "'"), ("&l;", "<"), ("&g;", ">"), ("&a;", "&")):
                raw = raw.replace(a, b)

            st = json.loads(raw)
            pdp_key = next((k for k in st if k.startswith("pdp-index-")), None)
            if not pdp_key:
                return {"barcode": None, "barcodeList": []}

            rec = st[pdp_key]
            return {
                "barcode": rec.get("barcode"),
                "barcodeList": rec.get("barcodeList", []),
            }
        except Exception:
            return {"barcode": None, "barcodeList": []}

    def enrich_eans_concurrent(self, product_ids: List[str], max_workers: int = 8) -> None:
        missing = [pid for pid in product_ids if pid not in self.ean_cache]
        print(f"[*] Consultando EAN en PDP para {len(missing)} productos nuevos...")

        if not missing:
            return

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {executor.submit(self.fetch_single_ean, pid): pid for pid in missing}
            for idx, future in enumerate(as_completed(futures), 1):
                pid = futures[future]
                self.ean_cache[pid] = future.result()
                if idx % 50 == 0:
                    self._save_json(self.ean_cache_file, self.ean_cache)

        self._save_json(self.ean_cache_file, self.ean_cache)

    # 5) Orquestador multi-ciudad
    # 5) Orquestador multi-ciudad con checkpoints (reanudable)
    def run(
        self,
        category_ids: List[int],
        target_cities: Optional[List[str]] = None,
        output_file: str = "farmatodo_multicity.json",
        resume: bool = True,
    ):
        cities = target_cities if target_cities else list(self.cities_map.keys())
        if not category_ids or not cities or any(city not in self.cities_map for city in cities):
            raise ValueError("Farmatodo necesita categorías y ciudades válidas")
        checkpoint_db_file = "checkpoint_products.json"
        completed_cities_file = "completed_cities.json"
        scope_file = "checkpoint_scope.json"
        scope = {"category_ids": sorted(set(category_ids)), "cities": sorted(set(cities))}
        previous_scope = self._load_json(scope_file, default=None) if resume else None
        if previous_scope is not None and previous_scope != scope:
            raise ValueError("El checkpoint corresponde a otras categorías o ciudades; inicia una corrida nueva")

        products_db: Dict[str, Any] = self._load_json(checkpoint_db_file, default={}) if resume else {}
        completed_cities: List[str] = self._load_json(completed_cities_file, default=[]) if resume else []
        if not isinstance(products_db, dict) or not isinstance(completed_cities, list):
            raise ValueError("Checkpoint de Farmatodo inválido")
        if not set(completed_cities).issubset(cities) or (completed_cities and not products_db):
            raise ValueError("El checkpoint de ciudades no corresponde al de productos")
        if not resume:
            # Reiniciar solo el progreso; los maestros, EAN y la salida anterior se conservan.
            self._save_json(checkpoint_db_file, {})
            self._save_json(completed_cities_file, [])
        self._save_json(scope_file, scope)
        scraped_at = datetime.now(timezone.utc).isoformat()

        for idx, city_id in enumerate(cities, 1):
            if city_id in completed_cities:
                print(f"[>] ({idx}/{len(cities)}) {city_id} ya completada en checkpoint, saltando...")
                continue

            city_cfg = self.cities_map[city_id]
            print(f"\n=== ({idx}/{len(cities)}) Procesando {city_id} - {city_cfg['city_name']} ===")

            for cat_id in category_ids:
                items = self.fetch_category_city(cat_id, city_id, hits=24)
                print(f"  [*] {city_id} | Cat {cat_id}: {len(items)} productos")

                for item in items:
                    pid = str(item["id"])
                    if pid not in products_db:
                        products_db[pid] = {
                            "internal_id": pid,
                            "ean": None,
                            "ean_list": [],
                            "name": item.get("mediaDescription", "").strip(),
                            "description": item.get("largeDescription", "").strip(),
                            "brand": item.get("marca") or item.get("brand"),
                            "sanitary_registry": item.get("brand") if item.get("marca") else None,
                            "supplier": item.get("supplier"),
                            "taxonomy": {
                                "departments": item.get("departments", []),
                                "category_id": item.get("idClassification"),
                                "category_name": item.get("categorie"),
                                "subcategory_name": item.get("subCategory"),
                            },
                            "requires_prescription": str(item.get("requirePrescription")).lower() == "true",
                            "pum": {
                                "measure": item.get("measurePum"),
                                "label": item.get("labelPum"),
                            },
                            "images": [item.get("mediaImageUrl")] + item.get("listUrlImages", []),
                            "regional_availability": {},
                        }

                    full_price = float(item.get("fullPrice") or 0.0)
                    offer_price = float(item.get("offerPrice") or 0.0)
                    final_price = offer_price if 0 < offer_price < full_price else full_price

                    products_db[pid]["regional_availability"][city_id] = {
                        "city_name": city_cfg["city_name"],
                        "available": bool(item.get("availableOnline")) and not bool(item.get("outofstore")),
                        "default_store_id": city_cfg["default_store_id"],
                        "full_price": full_price,
                        "offer_price": offer_price if offer_price > 0 else None,
                        "final_price": final_price,
                        "total_stock_zone": item.get("totalStock", 0),
                        "global_stock_country": item.get("globalStock", 0),
                        "scraped_at": scraped_at,
                    }

            # Guardar progreso al finalizar cada ciudad
            completed_cities.append(city_id)
            self._save_json(checkpoint_db_file, products_db)
            self._save_json(completed_cities_file, completed_cities)
            print(f"[OK] Checkpoint guardado tras {city_id} ({len(products_db)} productos acumulados)")

        if set(completed_cities) != set(cities):
            raise ValueError("No se completaron todas las ciudades de Farmatodo")
        validar_catalogo(list(products_db.values()), {city: self.cities_map[city] for city in cities})
        # Enriquecer con EAN desde caché / PDP
        self.enrich_eans_concurrent(list(products_db.keys()), max_workers=8)
        for pid, pdata in products_db.items():
            ean_info = self.ean_cache.get(pid, {})
            pdata["ean"] = ean_info.get("barcode")
            pdata["ean_list"] = ean_info.get("barcodeList", [])

        self._save_json(output_file, list(products_db.values()))
        print(f"\n[OK] Guardados {len(products_db)} productos únicos en {output_file}")


def main():
    parser = argparse.ArgumentParser(description="Catálogo de Farmatodo por ciudad")
    parser.add_argument("--fresh", action="store_true", help="reinicia progreso conservando cachés maestros y EAN")
    args = parser.parse_args()
    scraper = FarmatodoScraper()

    # 1. Lee categories_tree.json desde disco (solo escanea si el archivo no existe)
    all_cats = scraper.discover_leaf_categories(max_id=400)

    # 2. Filtra solo las subcategorías que tienen menos de 1,000 productos (para no chocar con el límite de Algolia)
    safe_category_ids = [c["category_id"] for c in all_cats if c["is_safe_for_algolia"]]
    print(f"[*] Total de subcategorías seguras a scrapear: {len(safe_category_ids)}")

    # 3. Corre el scraper en todas las categorías y en las 56 ciudades (target_cities=None)
    resume = not args.fresh and os.environ.get("FARMATODO_RESUME", "1") == "1"
    try:
        scraper.run(category_ids=safe_category_ids, target_cities=None, resume=resume)
    finally:
        scraper.s.close()


if __name__ == "__main__":
    main()
