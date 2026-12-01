import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

KEY = "AIzaSyAidR6Tt0K60gACR78aWThMQb7L5u6Wpag"
GW = "https://gw-backend-ve.farmatodo.com"
WEB = "https://www.farmatodo.com.ve"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36"
)

# Las 7 subcategorías hoja (>1000 items) que quedaron excluidas en la primera corrida
MISSING_LEAF_IDS = [87, 88, 89, 90, 110, 140, 160]


class FarmatodoDeltaScraper:
    def __init__(self):
        self.s = requests.Session()
        retry = Retry(
            total=4,
            backoff_factor=1.5,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["GET"],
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

        tokens = self._load_json("session_tokens.json", default=None)
        if not tokens:
            raise RuntimeError("Falta session_tokens.json")
        self.id_customer = tokens["idCustomerWebSafe"]
        self.token_id = tokens["tokenIdWebSafe"]
        self.token = tokens["token"]

        self.cities_map: Dict[str, Any] = self._load_json("cities_stores_map.json", default={})
        self.ean_cache: Dict[str, Any] = self._load_json("ean_cache.json", default={})

    @staticmethod
    def _load_json(path: str, default: Any) -> Any:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        return default

    @staticmethod
    def _save_json(path: str, data: Any) -> None:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def fetch_category_city(self, category_id: int, city_id: str, hits: int = 24) -> List[Dict[str, Any]]:
        city_cfg = self.cities_map[city_id]
        store = str(city_cfg["default_store_id"])
        all_items = []
        page = 0

        while True:
            if page * hits >= 1000:
                break

            params = [
                ("token", self.token),
                ("tokenIdWebSafe", self.token_id),
                ("idCustomerWebSafe", self.id_customer),
                ("key", KEY),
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

            resp_json = None
            for attempt in range(1, 6):
                try:
                    r = self.s.get(
                        f"{GW}/ah/api/categoryEndpoint/getProductsFromCategoryAlgolia",
                        params=params,
                        timeout=30,
                    )
                    if r.status_code == 409:
                        raise RuntimeError("Tokens expirados (409). Renueva session_tokens.json desde Chrome.")
                    r.raise_for_status()
                    resp_json = r.json()
                    break
                except RuntimeError:
                    raise
                except Exception as net_err:
                    wait_sec = attempt * 3
                    print(f"    [!] Error en {city_id} cat={category_id} p={page} ({attempt}/5): {type(net_err).__name__}")
                    time.sleep(wait_sec)
                    self.s.close()

            if resp_json is None:
                break

            items = resp_json.get("items", [])
            if not items:
                break

            all_items.extend(items)
            total_pages = int(resp_json.get("pages") or 0)
            page += 1

            if page >= total_pages or len(items) < hits:
                break
            time.sleep(0.15)

        return all_items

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

    def enrich_new_eans(self, product_ids: List[str], max_workers: int = 8) -> None:
        missing = [pid for pid in product_ids if pid not in self.ean_cache]
        print(f"\n[*] Consultando EAN en PDP solo para {len(missing)} productos NUEVOS...")

        if not missing:
            return

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {executor.submit(self.fetch_single_ean, pid): pid for pid in missing}
            for idx, future in enumerate(as_completed(futures), 1):
                pid = futures[future]
                self.ean_cache[pid] = future.result()
                if idx % 50 == 0:
                    self._save_json("ean_cache.json", self.ean_cache)
                    print(f"    -> EANs guardados: {idx}/{len(missing)}")

        self._save_json("ean_cache.json", self.ean_cache)

    def run_delta(
        self,
        base_catalog_file: str = "farmatodo_multicity.json",
        output_file: str = "farmatodo_multicity_full.json",
        target_cities: Optional[List[str]] = None,
    ):
        existing_list = self._load_json(base_catalog_file, default=[])
        products_db: Dict[str, Any] = {str(p["internal_id"]): p for p in existing_list}
        initial_count = len(products_db)
        print(f"[+] Base cargada: {initial_count} productos existentes desde {base_catalog_file}")

        cities = target_cities if target_cities else list(self.cities_map.keys())
        delta_checkpoint_file = "delta_checkpoint_products.json"
        delta_completed_file = "delta_completed_cities.json"

        ckpt_db = self._load_json(delta_checkpoint_file, default={})
        if ckpt_db:
            products_db.update(ckpt_db)
            print(f"[+] Retomando checkpoint delta ({len(products_db)} productos acumulados)")

        completed_cities: List[str] = self._load_json(delta_completed_file, default=[])
        scraped_at = datetime.now(timezone.utc).isoformat()

        for idx, city_id in enumerate(cities, 1):
            if city_id not in self.cities_map or city_id in completed_cities:
                continue

            city_cfg = self.cities_map[city_id]
            new_in_city = 0
            print(f"\n=== ({idx}/{len(cities)}) Delta en {city_id} - {city_cfg['city_name']} ===")

            for cat_id in MISSING_LEAF_IDS:
                items = self.fetch_category_city(cat_id, city_id, hits=24)
                print(f"  [*] {city_id} | Subcat {cat_id}: {len(items)} items")

                for item in items:
                    pid = str(item["id"])
                    if pid not in products_db:
                        new_in_city += 1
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

            completed_cities.append(city_id)
            self._save_json(delta_checkpoint_file, products_db)
            self._save_json(delta_completed_file, completed_cities)
            print(f"[✓] {city_id} lista (+{new_in_city} productos nuevos | Total acumulado: {len(products_db)})")

        self.enrich_new_eans(list(products_db.keys()), max_workers=8)
        for pid, pdata in products_db.items():
            ean_info = self.ean_cache.get(pid, {})
            pdata["ean"] = ean_info.get("barcode")
            pdata["ean_list"] = ean_info.get("barcodeList", [])

        self._save_json(output_file, list(products_db.values()))
        print(f"\n[OK] Catálogo fusionado guardado en {output_file}")
        print(f"     Antes: {initial_count} | Nuevos recuperados: {len(products_db) - initial_count} | Total final: {len(products_db)}")


if __name__ == "__main__":
    scraper = FarmatodoDeltaScraper()
    # Prueba primero con CCS para ver cuántos miles de productos nuevos entran en 1 minuto:
    scraper.run_delta(target_cities=None)