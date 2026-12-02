"""Valida los datos de entrada antes de cualquier cálculo.

Revisa que estén las columnas necesarias, que las fechas sean válidas y estén en el
rango esperado, que no haya cantidades ni precios negativos y que no haya llaves
duplicadas. Junta todos los problemas, los escribe en el log indicando tabla y
columna, y termina con código de salida 1 para que ejecutar_todo.bat se detenga y
Power Automate Desktop detecte el error. Las reglas viven en el paquete validacion.

Se corre en dos momentos, porque las tablas simuladas las genera el propio pipeline:
    python src/validar_datos.py dataco      antes de todo: el CSV de DataCo
    python src/validar_datos.py simulados   después de generarlas: maestro, MB52, ME2N, MB51
"""

import argparse
import logging
import sys
from pathlib import Path

from config import CARPETA_SALIDAS, RUTA_DATACO, configurar_logging
from validacion.fuente_dataco import validar_dataco
from validacion.simulados import validar_simulados

log = logging.getLogger("validar_datos")


def main() -> None:
    """Valida DataCo o las tablas simuladas y sale con código 1 si hay problemas."""
    configurar_logging()
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("datos", choices=["dataco", "simulados"])
    parser.add_argument("--dataco", type=Path, default=RUTA_DATACO)
    parser.add_argument("--carpeta", type=Path, default=CARPETA_SALIDAS)
    args = parser.parse_args()

    if args.datos == "dataco":
        errores = validar_dataco(args.dataco)
    else:
        errores = validar_simulados(args.carpeta)

    if errores:
        for error in errores:
            log.error(error)
        log.error(
            "Validación de %s: %d problemas. Se detiene el proceso.", args.datos, len(errores)
        )
        sys.exit(1)
    log.info("Validación de %s: sin problemas", args.datos)


if __name__ == "__main__":
    main()
