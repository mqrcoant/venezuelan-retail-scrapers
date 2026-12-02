"""Ejecuta cada tienda desde su carpeta y publica únicamente salidas nuevas.

Uso: python pipeline.py --list | --store kalea | --good | --all
Los CSV de trabajo permanecen junto al scraper; los Excel finales van a zz-finales/.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import shutil
import zipfile
import unicodedata
from datetime import datetime, timezone

import pandas as pd
from local_env import cargar_credenciales_plaza


ROOT = Path(__file__).resolve().parent
FINALES = ROOT / "zz-finales"
LOGS = ROOT / "logs"

# script, CSV generados, subcarpeta de finales. Los scrapers XLSX escriben
# directamente en zz-finales/ y se comprueban con una marca de tiempo.
STORES = {
    "badan": ("badan/scraping-badan.py", ["maestro_badan_optimizado.csv"], ""),
    "bodegaBE": ("bodegaBE/scraper-bodegabe.py", [], ""),
    "celicor": ("celicor-final/scrpr-celicor-cast.py", ["celicor_la_castellana.csv"], ""),
    "emporium": ("emporium-final/scraper-emporium.py", ["catalogo_emporium.csv"], "emporium"),
    "farma-actual": ("farma-actual/scraping-actual.py", ["maestro_tu_farmacia_actual.csv"], "farma-actual"),
    "farmago": ("farmago/scraping-farmago.py", ["maestro_farmago.csv", "pharmago-faltantes.csv"], "farmago"),
    "farmatencion": ("farmatencion/scraper-farmatencion-playwright.py", [], ""),
    "farmatodo": ("farmatodo/scraperfarmatodo.py", [], "farmatodo"),
    "gama": ("gama-final/scr-gama.py", ["catalogo_gama_con_imagenes.csv"], ""),
    "kalea": ("kalea-final/scraper-kalea.py", [], "kalea"),
    "licores-mundiales": ("licores-mundiales/scraper-licmun.py", ["licores_mundiales.csv"], ""),
    "locatel": ("locatel-final/scraping-locatel.py", ["prods_locatel.csv", "locatel-faltantes.csv"], "locatel"),
    "madison": ("madison-final/scrap-madisoncenter.py", ["maestro_madison.csv"], ""),
    "MiBodega": ("MiBodega-final/scraper-mibodega.py", [], ""),
    "plansuarez": ("plansuarez/scrprplansuarez.py", ["catalogo_plansuarez.csv"], "plansuarez"),
    "plaza": ("plaza (falta precio base)/scraping-plazas.py", ["maestro_elplazas.csv"], ""),
    "rio-market": ("rio-market-final/scraper-rio.py", [], ""),
    "saas": ("saas-final/scraping-saas.py", ["prods_saas.csv", "saas-faltantes.csv", "saas-sin-precio.csv"], "saas"),
    "superfreshmarket": ("superfreshmarket-final/scraping-superfreshmkt.py", ["maestro_super_fresh_market.csv"], ""),
    "tucentralonline": ("tucentralonline-semi-final/scraper-centralmad.py", [], "tucentralonline"),
    "tuzonamarket": ("tuzonamarket-final/scraping-tuzonamarket.py", ["productos_tuzonamarket_completo.csv"], ""),
    "viva": ("viva-final/scraper-viva.py", [], ""),
}

OPTIONAL_CSV = {"farmago": {"pharmago-faltantes.csv"},
                "locatel": {"locatel-faltantes.csv"},
                "saas": {"saas-faltantes.csv", "saas-sin-precio.csv"}}
NEEDS_BCV = {"farmago", "locatel", "farma-actual"}
RESUME_ENV = {"saas": "SAAS_RESUME", "emporium": "EMPORIUM_RESUME",
              "superfreshmarket": "SUPERFRESH_RESUME", "tucentralonline": "TUCENTRAL_RESUME",
              "farmatencion": "FARMATENCION_RESUME", "farmatodo": "FARMATODO_RESUME",
              "plansuarez": "PLANSUAREZ_RESUME"}

# Farmatodo conserva el JSON anidado original con precios y stock por ciudad.
JSON_OUTPUTS = {"farmatodo": ["farmatodo_multicity.json"]}

XLSX = {
    "bodegaBE": ["bodegon_beplus_maestro.xlsx"],
    "farmatencion": ["catalogo_completo_farmatencion.xlsx"],
    "kalea": ["kalea_catalogo_completo.xlsx"] + [f"kalea_{sede}_{tipo}.xlsx" for sede in ("caracas", "carabobo") for tipo in ("estandar", "ecom", "faltantes")],
    "MiBodega": ["mibodega_maestro_total.xlsx"],
    "rio-market": ["riomarket_maestro_total.xlsx"],
    "tucentralonline": ["inventario_consolidado_tucentral.xlsx", "inventario_por_sede_tucentral.xlsx"],
    "viva": ["catalogo_viva.xlsx"],
}

SKIP = {"tantovital": "Precios erróneos: datos marcados como no utilizables."}

GOOD_OUTPUTS = {
    "celicor-final": ["celicor_la_castellana.xlsx"],
    "emporium-final": ["emporium/catalogo_emporium.xlsx"],
    "gama-final": ["catalogo_gama_con_imagenes.xlsx"],
    "kalea-final": ["kalea/kalea_catalogo_completo.xlsx"] + [f"kalea/kalea_{sede}_{tipo}.xlsx" for sede in ("caracas", "carabobo") for tipo in ("estandar", "ecom", "faltantes")],
    "locatel-final": ["locatel/prods_locatel.xlsx"],
    "madison-final": ["maestro_madison.xlsx"],
    "MiBodega-final": ["mibodega_maestro_total.xlsx"],
    "rio-market-final": ["riomarket_maestro_total.xlsx"],
    "saas-final": ["saas/prods_saas.xlsx"],
    "superfreshmarket-final": ["maestro_super_fresh_market.xlsx"],
    "tucentralonline-semi-final": ["tucentralonline/inventario_consolidado_tucentral.xlsx", "tucentralonline/inventario_por_sede_tucentral.xlsx"],
    "tuzonamarket-final": ["productos_tuzonamarket_completo.xlsx"],
    "viva-final": ["catalogo_viva.xlsx"],
}


def good_stores() -> list[str]:
    status = (ROOT / "ESTADO_PRECIOS.md").read_text(encoding="utf-8")
    approved = {line.split("|")[1].strip() for line in status.splitlines()
                if line.startswith("|")}
    return [name for name, (script, _, _) in STORES.items()
            if Path(script).parent.name in approved]


def zip_good() -> int:
    status = (ROOT / "ESTADO_PRECIOS.md").read_text(encoding="utf-8")
    good = [line.split("|")[1].strip() for line in status.splitlines()
            if line.startswith("|") and line.split("|")[1].strip() in GOOD_OUTPUTS]
    sources = [FINALES / filename for store in good for filename in GOOD_OUTPUTS[store]]
    if not sources or any(not path.is_file() or path.stat().st_size == 0 for path in sources):
        raise FileNotFoundError("Falta un Excel final de las tiendas con precio bueno")
    target = FINALES / f"catalogos_precio_bueno_{datetime.now():%Y%m%d}.zip"
    temporary = target.with_suffix(".tmp.zip")
    with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
        for path in sources:
            bundle.write(path, path.relative_to(FINALES).as_posix())
    with zipfile.ZipFile(temporary) as bundle:
        if bundle.testzip() is not None or len(bundle.namelist()) != len(sources):
            raise RuntimeError("El ZIP no pasó la verificación")
    temporary.replace(target)
    print(f"ZIP: {target} | {len(good)} tiendas | {len(sources)} Excel", flush=True)
    return 0

DATAPRECIO_STAGES = (
    ("scraping-dataprecio1.py", "catalogo_maestro_dataprecio_*.csv"),
    ("rescate-faltantes.py", "catalogo_rescate_dataprecio_*.csv"),
    ("rescate2.py", "catalogo_rescate_luvebras_p14_*.csv"),
)
DATAPRECIO_STORES = 17


def run_script(script: Path, timeout: int, run_id: str) -> tuple[int, Path]:
    log = LOGS / f"{run_id}_{script.parent.name}_{script.stem}.log"
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
    with log.open("w", encoding="utf-8") as output:
        try:
            result = subprocess.run(
                [sys.executable, str(script)], cwd=script.parent, env=env,
                stdout=output, stderr=subprocess.STDOUT, timeout=timeout,
                check=False,
            )
            return result.returncode, log
        except subprocess.TimeoutExpired:
            output.write(f"\nTiempo límite excedido: {timeout}s\n")
            return 124, log


def parse_extraction_dates(values: pd.Series) -> pd.Series:
    values = values.astype(str).str.strip()
    date_format = '%d-%m-%Y' if values.str.fullmatch(r'\d{2}-\d{2}-\d{4}').all() else 'mixed'
    return pd.to_datetime(values, format=date_format, errors='coerce')


def validate_extraction_dates(frame: pd.DataFrame) -> str:
    for column in frame.columns:
        normalized = ''.join(c for c in unicodedata.normalize('NFD', str(column).lower())
                             if not unicodedata.combining(c))
        if 'fecha' in normalized and 'extrac' in normalized:
            values = frame[column].fillna('').astype(str).str.strip()
            if not values.ne('').all():
                raise ValueError(f"Hay filas sin fecha de extracción en {column}")
            if parse_extraction_dates(values).isna().any():
                raise ValueError(f"Hay fechas de extracción inválidas en {column}")
            return column
    raise ValueError("Falta la columna fecha_extraccion; no se publica el catálogo")


def publish_csv(csv_file: Path, output_dir: Path) -> tuple[Path, int]:
    frame = pd.read_csv(csv_file, dtype=str, encoding="utf-8-sig", low_memory=False)
    if frame.empty:
        raise ValueError(f"CSV vacío: {csv_file}")
    validate_extraction_dates(frame)
    # Conservar identificadores como texto (ceros iniciales); tipar precios cuando
    # toda la columna no vacía representa números.
    for column in frame.columns:
        if "precio" not in column.lower() and "price" not in column.lower():
            continue
        values = frame[column].dropna().astype(str).str.strip()
        values = values[values.ne("")]
        if not values.empty:
            numbers = pd.to_numeric(values.str.replace(",", ".", regex=False), errors="coerce")
            if numbers.notna().all():
                frame[column] = pd.to_numeric(
                    frame[column].str.replace(",", ".", regex=False), errors="coerce"
                )
    output_dir.mkdir(parents=True, exist_ok=True)
    destination = output_dir / f"{csv_file.stem}.xlsx"
    temporary = destination.with_name(destination.stem + ".tmp.xlsx")
    frame.to_excel(temporary, index=False)
    temporary.replace(destination)
    return destination, len(frame)


def run_store(name: str, timeout: int, run_id: str) -> dict:
    script_name, csv_names, subfolder = STORES[name]
    script = ROOT / script_name
    final_dir = FINALES / subfolder if subfolder else FINALES
    started = datetime.now(timezone.utc)
    if name == "farmatodo":
        try:
            tokens = json.loads((script.parent / "session_tokens.json").read_text(encoding="utf-8-sig"))
            if not isinstance(tokens, dict) or not all(tokens.get(key) for key in (
                    "token", "tokenIdWebSafe", "idCustomerWebSafe")):
                raise ValueError("tokens incompletos")
            config_file = script.parent / "api_config.json"
            config = json.loads(config_file.read_text(encoding="utf-8-sig")) if config_file.exists() else {}
            if not os.environ.get("FARMATODO_API_KEY") and not config.get("api_key"):
                raise ValueError("falta api_key")
        except (OSError, ValueError, AttributeError):
            return {"tienda": name, "estado": "pendiente",
                    "detalle": "Faltan credenciales locales válidas de Farmatodo; revisa farmatodo/farmatodo-notes.md"}
    if name in NEEDS_BCV and not os.environ.get("BCV_RATE"):
        return {"tienda": name, "estado": "pendiente", "detalle": "Falta BCV_RATE"}
    if name == "plaza" and not all(os.environ.get(x) for x in ("PLAZA_EMAIL", "PLAZA_PASSWORD")):
        return {"tienda": name, "estado": "pendiente", "detalle": "Faltan PLAZA_EMAIL y PLAZA_PASSWORD"}
    code, log = run_script(script, timeout, run_id)
    record = {"tienda": name, "script": script_name, "codigo": code,
              "log": str(log.relative_to(ROOT)), "archivos": [], "estado": "error"}
    if code != 0:
        return record
    if name == "farma-actual":
        code2, log2 = run_script(ROOT / "farma-actual/columna-precio-base-ref.py", timeout, run_id)
        record["log_posproceso"] = str(log2.relative_to(ROOT))
        if code2 != 0:
            record["detalle"] = "Falló el cálculo de precio base"
            return record
        csv_names = ["maestro_tu_farmacia_actual.csv", "maestro_tu_farmacia_actual_base.csv"]
    outputs = []
    try:
        for filename in JSON_OUTPUTS.get(name, []):
            source = script.parent / filename
            if not source.is_file() or datetime.fromtimestamp(source.stat().st_mtime, timezone.utc) < started:
                raise FileNotFoundError(f"No se generó JSON nuevo: {source}")
            from farmatodo.scraperfarmatodo import validar_catalogo
            cities = json.loads((script.parent / "cities_stores_map.json").read_text(encoding="utf-8-sig"))
            completed = json.loads((script.parent / "completed_cities.json").read_text(encoding="utf-8-sig"))
            if not cities or set(completed) != set(cities):
                raise ValueError("No se completaron todas las ciudades de Farmatodo")
            products = json.loads(source.read_text(encoding="utf-8-sig"))
            stats = validar_catalogo(products, cities)
            final_dir.mkdir(parents=True, exist_ok=True)
            destination = final_dir / filename
            temporary = destination.with_name(destination.stem + ".tmp.json")
            try:
                shutil.copyfile(source, temporary)
                temporary.replace(destination)
            finally:
                temporary.unlink(missing_ok=True)
            outputs.append({"ruta": str(destination.relative_to(ROOT)), **stats})
        for filename in csv_names:
            source = script.parent / filename
            if not source.exists() or datetime.fromtimestamp(source.stat().st_mtime, timezone.utc) < started:
                if filename in OPTIONAL_CSV.get(name, set()):
                    continue
                raise FileNotFoundError(f"No se generó CSV nuevo: {source}")
            if name == "plansuarez":
                from plansuarez.scrprplansuarez import COLUMNAS, validar_productos
                frame = pd.read_csv(source, dtype=str, encoding="utf-8-sig", keep_default_na=False)
                if not set(COLUMNAS).issubset(frame.columns):
                    raise ValueError("El CSV de Plan Suárez no tiene el esquema esperado")
                validar_productos(frame.to_dict("records"))
                if frame["product_id"].duplicated().any():
                    raise ValueError("El CSV de Plan Suárez tiene product_id duplicados")
            dest, rows = publish_csv(source, final_dir)
            outputs.append({"ruta": str(dest.relative_to(ROOT)), "filas": rows})
        if name == "emporium":
            frame = pd.read_csv(script.parent / "catalogo_emporium.csv", dtype=str, encoding="utf-8-sig")
            valid_ean = frame["barcode"].fillna("").str.fullmatch(r"\d{8,14}")
            valid_price = pd.to_numeric(frame["precio_final_ref"], errors="coerce").gt(0)
            review = frame.loc[~valid_ean | ~valid_price].copy()
            if not review.empty:
                review["motivo_revision"] = [
                    ", ".join(reason for reason, bad in (("ean_dudoso", not ean), ("precio_no_positivo", not price)) if bad)
                    for ean, price in zip(valid_ean.loc[review.index], valid_price.loc[review.index])
                ]
                target = final_dir / "revisar_emporium.xlsx"
                temporary = target.with_name(target.stem + ".tmp.xlsx")
                review.to_excel(temporary, index=False)
                temporary.replace(target)
                outputs.append({"ruta": str(target.relative_to(ROOT)), "filas": len(review)})
        for filename in XLSX.get(name, []):
            target = final_dir / filename
            if not target.exists() or datetime.fromtimestamp(target.stat().st_mtime, timezone.utc) < started:
                raise FileNotFoundError(f"No se generó Excel nuevo: {target}")
            frame = pd.read_excel(target, dtype=str)
            if frame.empty:
                raise ValueError(f"Excel sin productos: {target}")
            validate_extraction_dates(frame)
            outputs.append({"ruta": str(target.relative_to(ROOT)), "bytes": target.stat().st_size})
        if not outputs:
            raise FileNotFoundError("El script terminó sin producir archivos finales nuevos")
        record.update(estado="ok", archivos=outputs)
    except Exception as exc:
        record["detalle"] = str(exc)
    return record


def run_dataprecio(timeout: int, run_id: str) -> dict:
    directory = ROOT / "dataprecio-final"
    record = {"tienda": "dataprecio", "estado": "error", "etapas": [], "archivos": []}
    frames = []
    for filename, pattern in DATAPRECIO_STAGES:
        started = datetime.now(timezone.utc)
        code, log = run_script(directory / filename, timeout, run_id)
        stage = {"script": filename, "codigo": code, "log": str(log.relative_to(ROOT))}
        record["etapas"].append(stage)
        if code != 0:
            record["detalle"] = f"Falló {filename}"
            return record
        fresh = [path for path in directory.glob(pattern)
                 if datetime.fromtimestamp(path.stat().st_mtime, timezone.utc) >= started]
        if not fresh:
            record["detalle"] = f"{filename} no produjo CSV nuevo"
            return record
        selected = max(fresh, key=lambda path: path.stat().st_mtime)
        frame = pd.read_csv(selected, dtype=str, encoding="utf-8-sig", low_memory=False)
        if frame.empty:
            record["detalle"] = f"{filename} produjo CSV vacío"
            return record
        frames.append(frame)
        stage["filas"] = len(frame)
    combined = pd.concat(frames, ignore_index=True)
    combined.drop_duplicates(subset=["ID_Dataprecio", "Tienda"], keep="last", inplace=True)
    if combined["Tienda"].nunique() != DATAPRECIO_STORES:
        record["detalle"] = f"Solo hay {combined['Tienda'].nunique()} de {DATAPRECIO_STORES} tiendas; no se publica"
        return record
    source = directory / "prods_dataprecio.csv"
    temporary = directory / "prods_dataprecio.tmp.csv"
    combined.to_csv(temporary, index=False, encoding="utf-8")
    temporary.replace(source)
    started = datetime.now(timezone.utc)
    code, log = run_script(directory / "separador2.py", timeout, run_id)
    record["etapas"].append({"script": "separador2.py", "codigo": code,
                              "log": str(log.relative_to(ROOT))})
    if code != 0:
        record["detalle"] = "Falló el separador"
        return record
    outputs = [path for path in (FINALES / "dataprecio").glob("*.xlsx")
               if datetime.fromtimestamp(path.stat().st_mtime, timezone.utc) >= started]
    if len(outputs) != DATAPRECIO_STORES:
        record["detalle"] = f"El separador creó {len(outputs)} de {DATAPRECIO_STORES} archivos"
        return record
    record.update(estado="ok", archivos=[str(path.relative_to(ROOT)) for path in outputs],
                  filas=len(combined))
    return record


def main() -> int:
    cargar_credenciales_plaza()
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--store", choices=sorted(set(STORES) | set(SKIP) | {"dataprecio"}))
    choice.add_argument("--all", action="store_true")
    choice.add_argument("--good", action="store_true", help="ejecuta solo tiendas con precios aprobados en ESTADO_PRECIOS.md")
    choice.add_argument("--list", action="store_true")
    choice.add_argument("--zip-good", action="store_true", help="comprime los Excel verificados sin volver a scrapear")
    parser.add_argument("--exclude", nargs="*", default=[], choices=sorted(set(STORES) | set(SKIP) | {"dataprecio"}))
    parser.add_argument("--timeout", type=int, default=3600, help="segundos por tienda")
    parser.add_argument("--resume", action="store_true", help="continúa tiendas con checkpoint local")
    args = parser.parse_args()
    if args.zip_good:
        return zip_good()
    if args.list:
        for name in sorted(set(STORES) | set(SKIP) | {"dataprecio"}):
            print(f"{name}: {'EXCLUIDA' if name in SKIP else '3 scrapers + separador' if name == 'dataprecio' else STORES[name][0]}")
        return 0
    FINALES.mkdir(exist_ok=True)
    LOGS.mkdir(exist_ok=True)
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    names = [args.store] if args.store else good_stores() if args.good else list(STORES) + ["dataprecio"]
    names = [name for name in names if name not in args.exclude]
    results = []
    for name in names:
        if name in SKIP:
            record = {"tienda": name, "estado": "excluida", "detalle": SKIP[name]}
        elif name == "dataprecio":
            print("Ejecutando dataprecio...", flush=True)
            record = run_dataprecio(args.timeout, run_id)
        else:
            print(f"Ejecutando {name}...", flush=True)
            if name == "farmatodo":
                os.environ[RESUME_ENV[name]] = "1" if args.resume else "0"
            elif args.resume and name in RESUME_ENV:
                os.environ[RESUME_ENV[name]] = "1"
            record = run_store(name, args.timeout, run_id)
        results.append(record)
        print(json.dumps(record, ensure_ascii=False), flush=True)
        (LOGS / f"{run_id}_resumen.json").write_text(
            json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return 1 if any(item["estado"] in {"error", "pendiente"} for item in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
