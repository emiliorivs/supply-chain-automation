"""Encabezado de cada página: barra azul con título, pestañas, filtros y fecha de actualización."""

from config import AZUL, BLANCO, FUENTE
from pbip.formato import (
    NO,
    SI,
    Campo,
    color,
    formato_titulo,
    literal_texto,
    medida,
    numero,
    propiedades,
    sin_relleno,
    sin_tarjeta,
    tarjeta_blanca,
)
from pbip.visuales import ALTO_BARRA, ANCHO_PAGINA, MARGEN, PAGINAS, Pagina

TEXTO_BARRA = "#CBD5E1"  # texto secundario sobre la barra azul


def agregar_encabezado(
    pagina: Pagina, subtitulo: str, filtros: list[tuple[str, Campo, str]]
) -> None:
    """Agrega la barra azul con título, pestañas, filtros y fecha de actualización.

    Args:
        pagina: Página donde se agrega.
        subtitulo: Texto bajo el título.
        filtros: Lista de (nombre del visual, columna, etiqueta).
    """
    agregar_barra(pagina)
    agregar_titulo(pagina, subtitulo)
    agregar_pestanas(pagina)
    agregar_filtros(pagina, filtros)
    agregar_fecha_actualizacion(pagina)


def agregar_barra(pagina: Pagina) -> None:
    """Rectángulo azul de fondo del encabezado.

    Args:
        pagina: Página donde se agrega.
    """
    relleno = {"show": SI, "fillColor": color(AZUL), "transparency": numero(0)}
    pagina.agregar(
        "barra_encabezado",
        "shape",
        (0, 0, ANCHO_PAGINA, ALTO_BARRA),
        objetos={
            "shape": propiedades(tileShape=literal_texto("rectangle")),
            "fill": [
                {"properties": dict(relleno)},
                {"properties": dict(relleno), "selector": {"id": "default"}},
            ],
            "outline": propiedades(show=NO),
        },
        contenedor=sin_tarjeta(),
    )


def agregar_titulo(pagina: Pagina, subtitulo: str) -> None:
    """Título de la página en blanco y subtítulo en gris claro.

    Args:
        pagina: Página donde se agrega.
        subtitulo: Texto bajo el título.
    """
    estilo_titulo = {
        "fontFamily": FUENTE,
        "fontWeight": "bold",
        "fontSize": "18pt",
        "color": BLANCO,
    }
    estilo_subtitulo = {"fontFamily": FUENTE, "fontSize": "9pt", "color": TEXTO_BARRA}
    parrafos = [
        {"textRuns": [{"value": pagina.titulo, "textStyle": estilo_titulo}]},
        {"textRuns": [{"value": subtitulo, "textStyle": estilo_subtitulo}]},
    ]
    pagina.agregar(
        "titulo_pagina",
        "textbox",
        (MARGEN, 6, 400, 64),
        objetos={"general": [{"properties": {"paragraphs": parrafos}}]},
        contenedor=sin_tarjeta(),
    )


def estilo_pestana(etiqueta: str, activa: bool) -> dict:
    """Formato de una pestaña: la de la página actual va en blanco, las demás en azul.

    Args:
        etiqueta: Texto de la pestaña.
        activa: Si es la pestaña de la página actual.

    Returns:
        Objetos de formato del botón.
    """
    return {
        "text": [
            {"properties": {"show": SI}},
            {
                "properties": {
                    "text": literal_texto(etiqueta),
                    "fontFamily": literal_texto(FUENTE),
                    "fontSize": numero(10),
                    "bold": SI,
                    "fontColor": color(AZUL if activa else BLANCO),
                },
                "selector": {"id": "default"},
            },
        ],
        "fill": [
            {"properties": {"show": SI}},
            {
                "properties": {
                    "fillColor": color(BLANCO if activa else AZUL),
                    "transparency": numero(0),
                },
                "selector": {"id": "default"},
            },
        ],
        "outline": [
            {"properties": {"show": SI}},
            {
                "properties": {
                    "lineColor": color(BLANCO),
                    "weight": numero(1),
                    "transparency": numero(0 if activa else 50),
                },
                "selector": {"id": "default"},
            },
        ],
        "icon": propiedades(show=NO),
    }


def agregar_pestanas(pagina: Pagina) -> None:
    """Botones de navegación entre páginas, con aspecto de pestañas.

    Args:
        pagina: Página donde se agregan.
    """
    for indice, (destino, _, etiqueta) in enumerate(PAGINAS):
        navegacion = propiedades(
            show=SI,
            type=literal_texto("PageNavigation"),
            navigationSection=literal_texto(destino),
        )
        pagina.agregar(
            f"pestana_{destino}",
            "actionButton",
            (430 + indice * 133, 21, 125, 34),
            objetos=estilo_pestana(etiqueta, destino == pagina.nombre),
            contenedor={**sin_tarjeta(), "visualLink": navegacion},
        )


def agregar_filtros(pagina: Pagina, filtros: list[tuple[str, Campo, str]]) -> None:
    """Segmentaciones con un solo título: el del contenedor; el propio se oculta.

    Args:
        pagina: Página donde se agregan.
        filtros: Lista de (nombre del visual, columna, etiqueta).
    """
    for indice, (nombre, campo, etiqueta) in enumerate(filtros):
        pagina.agregar(
            nombre,
            "slicer",
            (705 + indice * 135, 10, 125, 56),
            {"Values": [campo]},
            objetos={
                "data": propiedades(mode=literal_texto("Dropdown")),
                "header": propiedades(show=NO),
            },
            contenedor={
                **tarjeta_blanca(radio=6, sombra=False),
                **formato_titulo(etiqueta, AZUL, 9),
                "visualHeader": propiedades(show=NO),
            },
        )


def agregar_fecha_actualizacion(pagina: Pagina) -> None:
    """Tarjeta con la fecha y hora del último refresco de los datos.

    Args:
        pagina: Página donde se agrega.
    """
    pagina.agregar(
        "ultima_actualizacion",
        "card",
        (980, 6, 284, 64),
        {"Values": [medida("info_actualizacion", "Última actualización")]},
        objetos={
            "labels": propiedades(
                fontSize=numero(11), color=color(BLANCO), fontFamily=literal_texto(FUENTE)
            ),
            "categoryLabels": propiedades(
                show=SI,
                fontSize=numero(8),
                color=color(TEXTO_BARRA),
                fontFamily=literal_texto(FUENTE),
            ),
        },
        contenedor={**sin_tarjeta(), **sin_relleno()},
    )
