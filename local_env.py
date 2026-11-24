"""Carga las credenciales locales de Plaza sin publicarlas en Git."""

import os
from pathlib import Path


def cargar_credenciales_plaza() -> None:
    archivo = Path(__file__).resolve().parent / '.env'
    if not archivo.is_file():
        return
    for linea in archivo.read_text(encoding='utf-8-sig').splitlines():
        linea = linea.strip()
        if not linea or linea.startswith('#') or '=' not in linea:
            continue
        clave, valor = (parte.strip() for parte in linea.split('=', 1))
        if clave not in ('PLAZA_EMAIL', 'PLAZA_PASSWORD', 'PLAZA_CDP_URL'):
            continue
        if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in ('"', "'"):
            valor = valor[1:-1]
        if valor and not os.environ.get(clave):
            os.environ[clave] = valor
