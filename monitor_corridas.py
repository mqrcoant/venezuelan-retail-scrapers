"""Registra una instantánea local de las corridas largas; se invoca por Task Scheduler."""

from __future__ import annotations

import csv
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path


ROOT = Path(__file__).resolve().parent
LOGS = ROOT / "logs"
ESTADO = LOGS / "estado_corridas.md"
HISTORIAL = LOGS / "monitor_corridas.csv"
TIENDAS = {
    "Farmatención": {
        "checkpoint": LOGS / "farmatencion_checkpoint.jsonl",
        "log_pattern": "*_farmatencion_scraper-farmatencion-playwright.log",
        "finales": [ROOT / "zz-finales" / "catalogo_completo_farmatencion.xlsx"],
        "unidad": "productos consultados",
        "excluir": b'--- All Others ---',
    },
    "TuCentral": {
        "checkpoint": LOGS / "tucentral_checkpoint.jsonl",
        "log_pattern": "*_tucentralonline*_scraper-centralmad.log",
        "finales": [
            ROOT / "zz-finales" / "tucentralonline" / "inventario_consolidado_tucentral.xlsx",
            ROOT / "zz-finales" / "tucentralonline" / "inventario_por_sede_tucentral.xlsx",
        ],
        "unidad": "páginas guardadas",
    },
    "Locatel": {
        "log_pattern": "*_locatel*_scraping-locatel.log",
        "finales": [ROOT / "zz-finales" / "locatel" / "prods_locatel.xlsx"],
        "unidad": "líneas de avance",
    },
    "SaaS": {
        "checkpoint": LOGS / "saas_checkpoint.jsonl",
        "log_pattern": "*_saas*_scraping-saas.log",
        "finales": [ROOT / "zz-finales" / "saas" / "prods_saas.xlsx"],
        "unidad": "registros de avance",
    },
}


def contar_lineas(path: Path | None, excluir: bytes | None = None) -> int:
    if path is None or not path.exists():
        return 0
    with path.open("rb") as source:
        if excluir:
            return sum(excluir not in line for line in source)
        return sum(chunk.count(b"\n") for chunk in iter(lambda: source.read(1024 * 1024), b""))


def ultimo_mensaje(path: Path | None) -> str:
    if path is None:
        return "Sin log"
    with path.open("r", encoding="utf-8", errors="replace") as source:
        tail = deque((line.strip() for line in source if line.strip()), maxlen=1)
    return tail[0] if tail else "Log vacío"


def revisar(nombre: str, config: dict, ahora: datetime) -> dict:
    checkpoint = config.get("checkpoint")
    logs = list(LOGS.glob(config["log_pattern"]))
    ultimo_log = max(logs, key=lambda path: path.stat().st_mtime) if logs else None
    ultima_actividad = max(
        (path.stat().st_mtime for path in (checkpoint, ultimo_log) if path and path.exists()),
        default=0,
    )
    finales = config["finales"]
    inicio = datetime.strptime(ultimo_log.name[:15], "%Y%m%d_%H%M%S").timestamp() if ultimo_log else float("inf")
    terminada = all(path.exists() and path.stat().st_mtime > inicio for path in finales)
    reciente = ultima_actividad and datetime.fromtimestamp(ultima_actividad, ahora.tzinfo) >= ahora - timedelta(minutes=90)
    mensaje = ultimo_mensaje(ultimo_log)
    error = mensaje.startswith(("RuntimeError:", "TimeoutError:", "Error:"))
    estado = "Final generado" if terminada else "Error detectado" if error else "Avance reciente" if reciente else "Sin avance reciente"
    return {
        "tienda": nombre,
        "estado": estado,
        "cantidad": contar_lineas(checkpoint if checkpoint and checkpoint.exists() else ultimo_log, config.get("excluir")),
        "unidad": config["unidad"],
        "ultima_actividad": datetime.fromtimestamp(ultima_actividad, ahora.tzinfo).strftime("%Y-%m-%d %H:%M:%S") if ultima_actividad else "Sin actividad",
        "ultimo_mensaje": mensaje,
    }


def main() -> None:
    LOGS.mkdir(exist_ok=True)
    ahora = datetime.now().astimezone()
    resultados = [revisar(nombre, config, ahora) for nombre, config in TIENDAS.items()]
    lineas = [
        "# Estado de las corridas",
        "",
        f"Actualizado: {ahora:%Y-%m-%d %H:%M:%S %Z}",
        "",
        "El avance cuenta entradas del checkpoint o líneas de log; no equivale a las filas finales del catálogo.",
        "",
    ]
    for dato in resultados:
        lineas.extend([
            f"## {dato['tienda']}",
            "",
            f"- Estado: {dato['estado']}",
            f"- Avance: {dato['cantidad']:,} {dato['unidad']}",
            f"- Última actividad: {dato['ultima_actividad']}",
            f"- Último mensaje: {dato['ultimo_mensaje']}",
            "",
        ])
    temporal = ESTADO.with_suffix(".tmp")
    temporal.write_text("\n".join(lineas), encoding="utf-8")
    temporal.replace(ESTADO)

    nuevo = not HISTORIAL.exists()
    with HISTORIAL.open("a", newline="", encoding="utf-8") as output:
        writer = csv.writer(output)
        if nuevo:
            writer.writerow(["fecha", "tienda", "estado", "avance", "ultima_actividad"])
        for dato in resultados:
            writer.writerow([ahora.isoformat(timespec="seconds"), dato["tienda"], dato["estado"], dato["cantidad"], dato["ultima_actividad"]])


if __name__ == "__main__":
    main()
