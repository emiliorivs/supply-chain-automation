"""Lectura de los archivos estilo SAP: maestro, MB52, ME2N y MB51.

Los códigos (material, proveedor, documento) se leen como texto para no perder
ceros ni convertirlos en cantidades.
"""

from pathlib import Path

import pandas as pd

from config import ARCHIVO_MAESTRO, ARCHIVO_MB51, ARCHIVO_MB52, ARCHIVO_ME2N


# Reorden
def cargar_maestro(carpeta: Path) -> pd.DataFrame:
    """Lee el maestro de materiales con material y proveedor como texto.

    Args:
        carpeta: Carpeta con maestro_materiales.csv.

    Returns:
        Maestro de materiales.
    """
    return pd.read_csv(
        carpeta / ARCHIVO_MAESTRO, encoding="utf-8-sig", dtype={"Material": str, "Proveedor": str}
    )


def cargar_inventario(carpeta: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Lee el maestro de materiales, el MB52 y el ME2N.

    Los códigos (material, proveedor, documento) se leen como texto para no perder
    ceros ni convertirlos en cantidades.

    Args:
        carpeta: Carpeta con los tres CSV.

    Returns:
        Tupla (maestro, mb52, me2n).
    """
    tipos = {"Material": str, "Proveedor": str, "Documento compras": str}
    maestro = cargar_maestro(carpeta)
    mb52 = pd.read_csv(carpeta / ARCHIVO_MB52, encoding="utf-8-sig", dtype=tipos)
    me2n = pd.read_csv(
        carpeta / ARCHIVO_ME2N,
        encoding="utf-8-sig",
        dtype=tipos,
        parse_dates=["Fecha documento", "Fecha de entrega"],
    )
    return maestro, mb52, me2n


def cargar_entradas(carpeta: Path) -> pd.DataFrame:
    """Lee el historial simulado de entradas de mercancías (MB51).

    Args:
        carpeta: Carpeta con MB51_entradas_mercancia.csv.

    Returns:
        Una fila por entrada, con los códigos como texto y las fechas como fechas.
    """
    fechas = ["Fecha pedido", "Fecha prometida", "Fecha entrada"]
    entradas = pd.read_csv(
        carpeta / ARCHIVO_MB51,
        encoding="utf-8-sig",
        dtype={"Documento material": str, "Pedido": str, "Material": str, "Proveedor": str},
        parse_dates=fechas,
    )
    for columna in fechas:
        entradas[columna] = entradas[columna].dt.date
    return entradas
