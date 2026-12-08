"""Cuerpo del correo semanal en texto simple, con los mismos números del reporte de Excel.

No recalcula nada: recibe las mismas tablas con que se escribe el Excel (el resumen de
indicadores y el cumplimiento por proveedor). Power Automate Desktop lee el archivo y
lo usa como cuerpo del correo.
"""

from pathlib import Path

import pandas as pd

from config import META_CUMPLIMIENTO

PROVEEDORES_EN_CORREO = 2


def lista(renglones: list[str]) -> list[str]:
    """Antepone una viñeta de texto simple a cada renglón.

    Args:
        renglones: Renglones de la lista.

    Returns:
        Renglones con viñeta.
    """
    return [f"- {renglon}" for renglon in renglones]


def construir_cuerpo_correo(
    resumen: pd.DataFrame, cumplimiento: pd.DataFrame, analisis: str | None = None
) -> str:
    """Arma el cuerpo del correo semanal.

    Args:
        resumen: Indicadores del reporte (columnas Indicador y Valor).
        cumplimiento: Cumplimiento por proveedor, ordenado del mejor al peor.
        analisis: Análisis de la semana escrito por IA y ya validado. Si es None, el
            correo sale sin esa sección, exactamente como antes.

    Returns:
        Texto del correo, sin formato HTML.
    """
    valores = dict(zip(resumen["Indicador"], resumen["Valor"], strict=True))
    fecha_corte = valores["Fecha de corte del inventario"]
    renglones = [
        "Hola, equipo:",
        "",
        f"Reporte semanal de inventario al {fecha_corte:%d/%m/%Y}.",
        "",
        *seccion_analisis(analisis),
        "Compras",
        *lista(
            [
                f"Valor a comprar: {valores['Valor a comprar en USD']:,.0f} USD en "
                f"{valores['Solicitudes de pedido pendientes de aprobar']} solicitudes de "
                "pedido pendientes de aprobar."
            ]
        ),
        "",
        "Inventario",
        *lista(
            [
                f"Materiales críticos: {valores['Materiales críticos']}",
                f"Materiales en reorden: {valores['Materiales en reorden']}",
                f"Materiales con riesgo de quiebre: {valores['Materiales con riesgo de quiebre']}",
            ]
        ),
        "",
        *seccion_proveedores(cumplimiento),
        "",
        "Adjunto el tablero en PDF y el Excel con las solicitudes de pedido.",
        "",
        "Saludos.",
    ]
    return "\n".join(renglones) + "\n"


def seccion_analisis(analisis: str | None) -> list[str]:
    """Título y texto del análisis de la semana, o nada si no hay análisis.

    Args:
        analisis: Análisis escrito por IA y ya validado, o None.

    Returns:
        Renglones de la sección seguidos de un renglón en blanco; vacía sin análisis.
    """
    if not analisis:
        return []
    return ["Análisis de la semana", *analisis.splitlines(), ""]


def seccion_proveedores(cumplimiento: pd.DataFrame) -> list[str]:
    """Título y lista de los proveedores con peor % de entregas a tiempo.

    Args:
        cumplimiento: Cumplimiento por proveedor, ordenado del mejor al peor.

    Returns:
        Renglones de la sección, del peor al segundo peor.
    """
    peores = cumplimiento.tail(PROVEEDORES_EN_CORREO).iloc[::-1]
    return [
        f"Proveedores con peor cumplimiento, meta {META_CUMPLIMIENTO[1]} a tiempo",
        *lista(
            [
                f"{fila['Nombre proveedor']}: {fila['% a tiempo']:.1%} de entregas a tiempo"
                for _, fila in peores.iterrows()
            ]
        ),
    ]


def guardar_cuerpo_correo(texto: str, ruta: Path) -> None:
    """Guarda el cuerpo del correo en UTF-8 con saltos de línea de Windows.

    Args:
        texto: Texto del correo.
        ruta: Ruta del archivo .txt.
    """
    with open(ruta, "w", encoding="utf-8", newline="\r\n") as archivo:
        archivo.write(texto)
