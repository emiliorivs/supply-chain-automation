"""Genera por código el proyecto de Power BI en formato PBIP.

Salidas en la carpeta powerbi:
    Dashboard_SupplyChain.pbip: archivo de proyecto que se abre en Power BI Desktop.
    Dashboard_SupplyChain.SemanticModel/: modelo semántico en TMDL.
    Dashboard_SupplyChain.Report/: reporte en PBIR (un JSON por página y visual) y tema.

Este script solo arma y escribe el proyecto; las piezas viven en el paquete pbip:
    pbip.medidas, medidas_entregas, medidas_inventario: medidas DAX
    pbip.modelo: tablas, columnas y relaciones en TMDL
    pbip.formato: piezas de formato     pbip.visuales: clase Pagina, KPI y gráficas
    pbip.encabezado: barra superior     pbip.pagina_retrasos, pagina_inventario: páginas
    pbip.tema: tema del reporte         pbip.reporte: archivos PBIR y validación

El modelo lee las vistas de rpt en SQL Server (cargadas por cargar_sql.py). Servidor
y base quedan como parámetros de Power Query (Servidor, BaseDatos).

Uso:
    python src/generar_pbip.py [--destino CARPETA] [--servidor SERVIDOR] [--base BASE]
"""

import argparse
import json
import logging
import shutil
from pathlib import Path

from config import (
    BASE_DATOS,
    CARPETA_POWERBI,
    NOMBRE_PROYECTO_PBIP,
    SERVIDOR_SQL,
    configurar_logging,
    cronometro,
)
from pbip.modelo import archivos_modelo, parametros_conexion
from pbip.pagina_inventario import pagina_inventario
from pbip.pagina_retrasos import pagina_retrasos
from pbip.reporte import archivos_reporte, validar_referencias
from pbip.tema import ARCHIVO_TEMA, tema_json
from pbip.visuales import Pagina

log = logging.getLogger("generar_pbip")


# Escritura
def escribir(ruta: Path, contenido: str | dict) -> None:
    """Escribe en UTF-8 sin BOM y con saltos CRLF, como los guarda Power BI Desktop.

    Args:
        ruta: Ruta del archivo.
        contenido: Texto, o diccionario que se escribe como JSON.
    """
    ruta.parent.mkdir(parents=True, exist_ok=True)
    if not isinstance(contenido, str):
        contenido = json.dumps(contenido, ensure_ascii=False, indent=2) + "\n"
    with open(ruta, "w", encoding="utf-8", newline="\r\n") as archivo:
        archivo.write(contenido)


def escribir_modelo(carpeta: Path, servidor: str, base: str) -> None:
    """Escribe el modelo semántico.

    Args:
        carpeta: Carpeta .SemanticModel.
        servidor: Instancia de SQL Server.
        base: Base de datos.
    """
    escribir(
        carpeta / "definition.pbism",
        {
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/"
            "semanticModel/definitionProperties/1.0.0/schema.json",
            "version": "4.0",
            "settings": {},
        },
    )
    for ruta, contenido in archivos_modelo().items():
        escribir(carpeta / "definition" / ruta, contenido)
    escribir(carpeta / "definition" / "expressions.tmdl", parametros_conexion(servidor, base))


def escribir_reporte(carpeta: Path, paginas: list[Pagina]) -> None:
    """Escribe el reporte y su tema.

    Args:
        carpeta: Carpeta .Report.
        paginas: Páginas del reporte.
    """
    escribir(
        carpeta / "definition.pbir",
        {
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/"
            "report/definitionProperties/2.0.0/schema.json",
            "version": "4.0",
            "datasetReference": {"byPath": {"path": f"../{NOMBRE_PROYECTO_PBIP}.SemanticModel"}},
        },
    )
    for ruta, contenido in archivos_reporte(paginas).items():
        escribir(carpeta / "definition" / ruta, contenido)
    escribir(carpeta / "StaticResources" / "RegisteredResources" / ARCHIVO_TEMA, tema_json())


def escribir_proyecto(destino: Path) -> None:
    """Escribe el archivo .pbip.

    La caché local de Power BI Desktop (.pbi/) la excluye el .gitignore de la raíz.

    Args:
        destino: Carpeta powerbi.
    """
    escribir(
        destino / f"{NOMBRE_PROYECTO_PBIP}.pbip",
        {
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/pbip/"
            "pbipProperties/1.0.0/schema.json",
            "version": "1.0",
            "artifacts": [{"report": {"path": f"{NOMBRE_PROYECTO_PBIP}.Report"}}],
            "settings": {"enableAutoRecovery": True},
        },
    )


def main() -> None:
    """Genera el proyecto PBIP completo."""
    configurar_logging()
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--destino", type=Path, default=CARPETA_POWERBI)
    parser.add_argument("--servidor", default=SERVIDOR_SQL)
    parser.add_argument("--base", default=BASE_DATOS)
    args = parser.parse_args()

    with cronometro(log, "construir páginas y validar referencias"):
        paginas = [pagina_retrasos(), pagina_inventario()]
        # Antes de borrar nada: si una referencia no existe, el proyecto anterior queda
        # intacto.
        validar_referencias(paginas)

    destino = args.destino.resolve()
    modelo = destino / f"{NOMBRE_PROYECTO_PBIP}.SemanticModel"
    reporte = destino / f"{NOMBRE_PROYECTO_PBIP}.Report"
    # Las carpetas definition/ son 100 % generadas: se borran para no dejar visuales o
    # tablas viejas. La caché local de Desktop (.pbi/) se conserva.
    for carpeta in (modelo / "definition", reporte / "definition"):
        shutil.rmtree(carpeta, ignore_errors=True)

    with cronometro(log, "escribir archivos PBIP"):
        escribir_modelo(modelo, args.servidor, args.base)
        escribir_reporte(reporte, paginas)
        escribir_proyecto(destino)

    log.info("Proyecto generado: %s", destino / f"{NOMBRE_PROYECTO_PBIP}.pbip")
    log.info("Los datos se leen de SQL Server: %s / base %s", args.servidor, args.base)


if __name__ == "__main__":
    main()
