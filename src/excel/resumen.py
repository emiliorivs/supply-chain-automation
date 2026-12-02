"""Hoja Resumen del Excel: título con la fecha de corte, tarjetas y tabla de indicadores."""

from datetime import date

import pandas as pd
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from config import AZUL, BLANCO, FONDO, GRIS_TEXTO, TEXTO
from excel.estilos import FORMATOS, LINEA_INFERIOR, argb, fuente, relleno
from excel.tarjetas import definir_tarjetas

TITULO_REPORTE = "Reporte de reorden y retrasos"


FUENTE_DATOS = "Pedidos reales DataCo 2015-2018 · inventario y proveedores simulados"


# Hoja Resumen: tarjetas de 2 columnas de ancho con una columna angosta de separación.
COLUMNA_INICIAL_TARJETAS = 2


ANCHO_COLUMNA_TARJETA = 18  # "Materiales con riesgo de quiebre" cabe en dos columnas


ANCHO_SEPARACION = 2


def preparar_hoja_resumen(hoja: Worksheet, tarjetas: int) -> None:
    """Fija anchos de columna y quita la cuadrícula para que las tarjetas se vean limpias.

    Args:
        hoja: Hoja Resumen.
        tarjetas: Número de tarjetas.
    """
    hoja.sheet_view.showGridLines = False
    hoja.column_dimensions["A"].width = ANCHO_SEPARACION
    for indice in range(tarjetas):
        inicio = COLUMNA_INICIAL_TARJETAS + indice * 3
        for desplazamiento, ancho in enumerate(
            [ANCHO_COLUMNA_TARJETA, ANCHO_COLUMNA_TARJETA, ANCHO_SEPARACION]
        ):
            hoja.column_dimensions[get_column_letter(inicio + desplazamiento)].width = ancho


def escribir_celda_combinada(
    hoja: Worksheet,
    fila: int,
    columna_inicio: int,
    columna_fin: int,
    valor: object,
    estilo: Font,
    alineacion: str = "left",
    formato: str | None = None,
    fondo: str | None = None,
) -> None:
    """Escribe un valor en un rango combinado de una fila.

    Args:
        hoja: Hoja de Excel.
        fila: Fila.
        columna_inicio: Primera columna del rango.
        columna_fin: Última columna del rango.
        valor: Valor a escribir.
        estilo: Fuente.
        alineacion: Alineación horizontal.
        formato: Formato de número.
        fondo: Color de fondo de todo el rango.
    """
    if columna_fin > columna_inicio:
        hoja.merge_cells(
            start_row=fila, start_column=columna_inicio, end_row=fila, end_column=columna_fin
        )
    celda = hoja.cell(fila, columna_inicio, valor)
    celda.font = estilo
    celda.alignment = Alignment(horizontal=alineacion, vertical="center")
    if formato:
        celda.number_format = formato
    if fondo:
        for columna in range(columna_inicio, columna_fin + 1):
            hoja.cell(fila, columna).fill = relleno(fondo)


def escribir_tarjeta(
    hoja: Worksheet,
    columna: int,
    nombre: str,
    valor: float,
    formato: str,
    color: str,
    contexto: str,
) -> None:
    """Escribe una tarjeta: etiqueta, número grande en color y línea de contexto.

    Args:
        hoja: Hoja Resumen.
        columna: Primera columna de la tarjeta.
        nombre: Nombre del indicador.
        valor: Valor del indicador.
        formato: Formato de número.
        color: Color del número.
        contexto: Texto bajo el número.
    """
    fin = columna + 1
    escribir_celda_combinada(hoja, 5, columna, fin, nombre, fuente(10, GRIS_TEXTO), fondo=FONDO)
    escribir_celda_combinada(
        hoja, 6, columna, fin, valor, fuente(22, color, negrita=True), formato=formato, fondo=FONDO
    )
    escribir_celda_combinada(hoja, 7, columna, fin, contexto, fuente(9, color), fondo=FONDO)
    borde_color = Side(style="thick", color=argb(color))
    for fila in (5, 6, 7):
        hoja.cell(fila, columna).border = Border(left=borde_color)


def escribir_detalle(hoja: Worksheet, resumen: pd.DataFrame, fila_inicio: int) -> None:
    """Escribe la tabla con todos los indicadores bajo las tarjetas.

    Args:
        hoja: Hoja Resumen.
        resumen: Indicadores con columnas Indicador, Valor y Formato.
        fila_inicio: Fila del título de la tabla.
    """
    hoja.cell(fila_inicio, COLUMNA_INICIAL_TARJETAS, "Todos los indicadores").font = fuente(
        12, AZUL, negrita=True
    )
    fin_nombre, inicio_valor = COLUMNA_INICIAL_TARJETAS + 5, COLUMNA_INICIAL_TARJETAS + 6
    encabezado = fila_inicio + 1
    for inicio, fin, texto, alineacion in [
        (COLUMNA_INICIAL_TARJETAS, fin_nombre, "Indicador", "left"),
        (inicio_valor, inicio_valor + 1, "Valor", "right"),
    ]:
        escribir_celda_combinada(
            hoja, encabezado, inicio, fin, texto, fuente(10, BLANCO, True), alineacion, fondo=AZUL
        )
    for desplazamiento, fila in enumerate(resumen.itertuples(index=False), start=1):
        numero_fila = encabezado + desplazamiento
        escribir_celda_combinada(
            hoja, numero_fila, COLUMNA_INICIAL_TARJETAS, fin_nombre, fila.Indicador, fuente()
        )
        escribir_celda_combinada(
            hoja,
            numero_fila,
            inicio_valor,
            inicio_valor + 1,
            fila.Valor,
            fuente(10, TEXTO, negrita=True),
            "right",
            FORMATOS[fila.Formato],
        )
        for columna in range(COLUMNA_INICIAL_TARJETAS, inicio_valor + 2):
            hoja.cell(numero_fila, columna).border = LINEA_INFERIOR


def escribir_resumen(hoja: Worksheet, resumen: pd.DataFrame, fecha_corte: date) -> None:
    """Arma la hoja Resumen: título con la fecha de corte, tarjetas y tabla de indicadores.

    Args:
        hoja: Hoja vacía.
        resumen: Indicadores con columnas Indicador, Valor y Formato.
        fecha_corte: Fecha de la foto de inventario.
    """
    tarjetas = definir_tarjetas()
    valores = dict(zip(resumen["Indicador"], resumen["Valor"], strict=True))
    formatos = dict(zip(resumen["Indicador"], resumen["Formato"], strict=True))
    preparar_hoja_resumen(hoja, len(tarjetas))

    hoja.cell(2, COLUMNA_INICIAL_TARJETAS, TITULO_REPORTE).font = fuente(18, AZUL, negrita=True)
    subtitulo = f"Fecha de corte del inventario: {fecha_corte:%d/%m/%Y} · {FUENTE_DATOS}"
    hoja.cell(3, COLUMNA_INICIAL_TARJETAS, subtitulo).font = fuente(10, GRIS_TEXTO)
    hoja.row_dimensions[6].height = 36

    for indice, tarjeta in enumerate(tarjetas):
        nombre = tarjeta["indicador"]
        valor = valores[nombre]
        escribir_tarjeta(
            hoja,
            COLUMNA_INICIAL_TARJETAS + indice * 3,
            nombre,
            valor,
            FORMATOS[formatos[nombre]],
            tarjeta["color"](valor, valores),
            tarjeta["contexto"](valor, valores),
        )
    escribir_detalle(hoja, resumen, fila_inicio=9)
