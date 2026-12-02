"""Guarda el reporte de Excel: hoja Resumen primero y una hoja con formato por tabla."""

from datetime import date
from pathlib import Path

import pandas as pd

from excel.resumen import escribir_resumen
from excel.tablas import ENCABEZADOS, formatear_tabla


def guardar_reporte(
    hojas: dict[str, pd.DataFrame], resumen: pd.DataFrame, fecha_corte: date, ruta: Path
) -> None:
    """Guarda el reporte: Resumen con tarjetas como primera hoja y una hoja por tabla.

    Args:
        hojas: Diccionario {nombre de hoja: tabla}, sin el resumen.
        resumen: Indicadores con columnas Indicador, Valor y Formato.
        fecha_corte: Fecha de la foto de inventario.
        ruta: Ruta del archivo Excel.
    """
    with pd.ExcelWriter(ruta, engine="openpyxl") as escritor:
        escribir_resumen(escritor.book.create_sheet("Resumen", 0), resumen, fecha_corte)
        for nombre, tabla in hojas.items():
            tabla = tabla.rename(columns=ENCABEZADOS)
            tabla.to_excel(escritor, sheet_name=nombre, index=False)
            formatear_tabla(escritor.sheets[nombre], tabla)
