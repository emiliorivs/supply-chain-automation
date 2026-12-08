"""Configuración común de pytest: el código del proyecto vive en src/."""

import sys
from pathlib import Path

CARPETA_PRUEBAS = Path(__file__).resolve().parent
for carpeta in (CARPETA_PRUEBAS.parent / "src", CARPETA_PRUEBAS):
    if str(carpeta) not in sys.path:
        sys.path.insert(0, str(carpeta))
