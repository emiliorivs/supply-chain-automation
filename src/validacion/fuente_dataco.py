"""Reglas de validación del CSV de DataCo."""

from pathlib import Path

import pandas as pd

from analisis.retrasos import COLUMNAS_ENVIOS
from basedatos.estructura import RAW_COLUMNAS_EXCLUIDAS, RAW_LLAVE
from config import (
    DIAS_MAXIMOS_ENVIO_DESPUES_CORTE,
    FECHA_CORTE,
    FECHA_INICIO_DATACO,
    FORMATO_FECHA_DATACO,
)
from dataco import leer_dataco
from preparar_tablas import COLUMNAS_PEDIDOS
from simulacion.maestro import COLUMNAS_DATACO as COLUMNAS_INVENTARIO
from validacion.validador import ValidadorTabla

CORTE = pd.Timestamp(FECHA_CORTE)


FIN_DIA_CORTE = CORTE + pd.Timedelta(days=1) - pd.Timedelta(minutes=1)


# Todas las columnas de DataCo que usa algún script del pipeline.
COLUMNAS_DATACO = sorted(
    {
        *COLUMNAS_INVENTARIO,
        *COLUMNAS_ENVIOS,
        *COLUMNAS_PEDIDOS,
        "Product Image",
        RAW_LLAVE,
        *RAW_COLUMNAS_EXCLUIDAS,
    }
)


TEXTOS_OBLIGATORIOS_DATACO = [
    "Product Name",
    "Category Name",
    "Shipping Mode",
    "Order Region",
    "Market",
    "Order Status",
    "Delivery Status",
]


# DataCo
def validar_dataco(ruta: Path) -> list[str]:
    """Valida el CSV de DataCo.

    Args:
        ruta: Ruta del CSV.

    Returns:
        Lista de problemas; vacía si todo está bien.
    """
    if not ruta.exists():
        return [f"No existe el archivo {ruta}"]
    dataco = leer_dataco(ruta=ruta)
    validador = ValidadorTabla(ruta.name, dataco)
    if not validador.columnas(COLUMNAS_DATACO):
        return validador.errores

    validador.sin_vacios([RAW_LLAVE, "Order Id", "Product Card Id", *TEXTOS_OBLIGATORIOS_DATACO])
    validador.llave_unica([RAW_LLAVE])
    validador.numericas(["Order Item Quantity", "Product Card Id"], estricto=True)
    validador.numericas(
        [
            "Product Price",
            "Order Item Total",
            "Days for shipping (real)",
            "Days for shipment (scheduled)",
        ]
    )
    pedido = validador.fechas(
        "order date (DateOrders)",
        pd.Timestamp(FECHA_INICIO_DATACO),
        FIN_DIA_CORTE,
        FORMATO_FECHA_DATACO,
    )
    envio = validador.fechas(
        "shipping date (DateOrders)",
        pd.Timestamp(FECHA_INICIO_DATACO),
        FIN_DIA_CORTE + pd.Timedelta(days=DIAS_MAXIMOS_ENVIO_DESPUES_CORTE),
        FORMATO_FECHA_DATACO,
    )
    validador.condicion(
        "shipping date (DateOrders)", envio < pedido, "hay envíos con fecha anterior a su pedido"
    )
    return validador.errores
