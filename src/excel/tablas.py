"""Formato de las hojas con tablas: encabezados, formatos de número, anchos y estados."""

import math
from datetime import date

import pandas as pd
from openpyxl.styles import Alignment
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from config import AZUL, BLANCO, FONDO_ESTADO, ROJO, TEXTO
from excel.estilos import FORMATOS, fuente, relleno

# Encabezados sin paréntesis ni abreviaturas, igual que en Power BI.
ENCABEZADOS = {
    "Plazo entrega (días)": "Lead time original en días",
    "Retraso proveedor (días)": "Retraso del proveedor en días",
    "Lead time efectivo (días)": "Lead time efectivo en días",
    "Stock seguridad maestro": "Stock de seguridad original",
    "Stock seguridad": "Stock de seguridad efectivo",
    "Punto de reorden maestro": "Punto de reorden original",
    "Punto de reorden": "Punto de reorden efectivo",
    "Posición inventario": "Posición de inventario",
    "Valor compra": "Valor a comprar en USD",
    "Precio estándar": "Precio estándar en USD",
    "Lead time máx. (días)": "Lead time máximo en días",
    "Shipping Mode": "Modo de envío",
    "Market": "Mercado",
    "Order Region": "Región",
    "Category Name": "Categoría",
    "Días programados prom.": "Días programados promedio",
    "Días reales prom.": "Días reales promedio",
    "Retraso prom. (días)": "Retraso promedio en días",
    "Retraso prom. si tarde": "Retraso promedio si llega tarde en días",
}


COLUMNAS_USD = {"Valor a comprar en USD", "Valor total", "Valor por entregar"}


COLUMNAS_PRECIO = {"Precio estándar en USD", "Precio estimado", "Precio neto"}


COLUMNAS_ESTADO = {"Estado", "Prioridad"}


ANCHO_MAXIMO = 45


ALTO_ENCABEZADO = 32  # dos líneas: los encabezados largos se ajustan en vez de ensanchar


# Tablas
def formato_columna(nombre: str, columna: pd.Series) -> str | None:
    """Elige el formato de número de una columna por su nombre y su tipo.

    Args:
        nombre: Encabezado de la columna, ya sin paréntesis.
        columna: Datos de la columna.

    Returns:
        Formato de número de Excel, o None si es texto.
    """
    if nombre in COLUMNAS_USD:
        return FORMATOS["usd"]
    if nombre in COLUMNAS_PRECIO:
        return FORMATOS["precio"]
    if nombre.startswith("%"):
        return FORMATOS["porcentaje"]
    if pd.api.types.is_datetime64_any_dtype(columna) or isinstance(
        columna.dropna().iloc[0] if columna.notna().any() else None, date
    ):
        return FORMATOS["fecha"]
    if pd.api.types.is_integer_dtype(columna):
        return FORMATOS["entero"]
    if pd.api.types.is_float_dtype(columna):
        return FORMATOS["decimal2"] if "Retraso" in nombre else FORMATOS["decimal"]
    return None


def largo_mostrado(valor: object, formato: str | None) -> int:
    """Calcula cuántos caracteres ocupa un valor ya formateado, para el ancho de columna.

    Args:
        valor: Valor de la celda.
        formato: Formato de número de la columna.

    Returns:
        Número de caracteres.
    """
    if valor is None or (isinstance(valor, float) and math.isnan(valor)):
        return 0
    if formato == FORMATOS["fecha"]:
        return 10
    if formato in (FORMATOS["usd"], FORMATOS["entero"]):
        return len(f"{valor:,.0f}") + (1 if formato == FORMATOS["usd"] else 0)
    if formato in (FORMATOS["precio"], FORMATOS["decimal2"]):
        return len(f"{valor:,.2f}") + 1
    if formato == FORMATOS["porcentaje"]:
        return len(f"{valor:.1%}")
    if formato == FORMATOS["decimal"]:
        return len(f"{valor:,.1f}")
    return len(str(valor))


def ancho_columna(encabezado: str, columna: pd.Series, formato: str | None) -> float:
    """Ancho para que quepan los datos y el encabezado en a lo más dos líneas.

    Args:
        encabezado: Texto del encabezado.
        columna: Datos de la columna.
        formato: Formato de número.

    Returns:
        Ancho de columna de Excel.
    """
    datos = max((largo_mostrado(valor, formato) for valor in columna), default=0)
    palabra_mas_larga = max(len(palabra) for palabra in encabezado.split())
    return min(max(datos, palabra_mas_larga, math.ceil(len(encabezado) / 2)) + 3, ANCHO_MAXIMO)


def formatear_encabezado(hoja: Worksheet) -> None:
    """Encabezado azul del tablero con texto blanco, fijo al desplazarse y con filtros.

    Args:
        hoja: Hoja con la tabla desde A1.
    """
    for celda in hoja[1]:
        celda.font = fuente(10, BLANCO, negrita=True)
        celda.fill = relleno(AZUL)
        celda.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
    hoja.row_dimensions[1].height = ALTO_ENCABEZADO
    hoja.freeze_panes = "A2"
    hoja.auto_filter.ref = hoja.dimensions


def colorear_estados(hoja: Worksheet, numero_columna: int, filas: int) -> None:
    """Fondo de color en la celda de estado: rojo CRÍTICO, amarillo REORDEN, verde OK.

    Args:
        hoja: Hoja de Excel.
        numero_columna: Columna del estado (1 = A).
        filas: Número de filas de datos.
    """
    for fila in range(2, filas + 2):
        celda = hoja.cell(fila, numero_columna)
        if celda.value in FONDO_ESTADO:
            celda.fill = relleno(FONDO_ESTADO[celda.value])
            celda.font = fuente(10, TEXTO, negrita=True)
            celda.alignment = Alignment(horizontal="center")


def formatear_tabla(hoja: Worksheet, tabla: pd.DataFrame) -> None:
    """Aplica encabezado, formatos de número, anchos y colores de estado a una tabla.

    Args:
        hoja: Hoja donde pandas escribió la tabla.
        tabla: Datos escritos en la hoja.
    """
    formatear_encabezado(hoja)
    for numero, nombre in enumerate(tabla.columns, start=1):
        formato = formato_columna(nombre, tabla[nombre])
        letra = get_column_letter(numero)
        hoja.column_dimensions[letra].width = ancho_columna(nombre, tabla[nombre], formato)
        if formato:
            for (celda,) in hoja.iter_rows(min_row=2, min_col=numero, max_col=numero):
                celda.number_format = formato
        if nombre in COLUMNAS_ESTADO:
            colorear_estados(hoja, numero, len(tabla))
        if nombre == "Riesgo de quiebre":
            for (celda,) in hoja.iter_rows(min_row=2, min_col=numero, max_col=numero):
                if celda.value == "SÍ":
                    celda.font = fuente(10, ROJO, negrita=True)
