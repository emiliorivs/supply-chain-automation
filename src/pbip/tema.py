"""Tema propio del reporte: paleta, tipografía, cuadrículas y fondo de página."""

from config import (
    AMARILLO,
    AZUL,
    BLANCO,
    BORDE,
    FONDO,
    FUENTE,
    GRIS,
    GRIS_TEXTO,
    ROJO,
    TEXTO,
    VERDE,
)

ARCHIVO_TEMA = "TemaSupplyChain.json"


# Tema
def color_solido(hexadecimal: str) -> dict:
    """Color sólido en el formato del archivo de tema.

    Args:
        hexadecimal: Color "#RRGGBB".

    Returns:
        Objeto de color del tema.
    """
    return {"solid": {"color": hexadecimal}}


def tema_json() -> dict:
    """Genera el tema propio: sin turquesa, una sola tipografía y cuadrículas suaves.

    Los visuales también llevan su formato explícito, así el diseño se ve igual aunque
    Power BI no cargue el tema.

    Returns:
        Contenido del archivo de tema.
    """
    return {
        "name": "Supply Chain",
        "dataColors": [AZUL, "#4A6FA5", GRIS, "#7B8FA8", "#2C5282", ROJO, AMARILLO, VERDE],
        "background": BLANCO,
        "foreground": TEXTO,
        "tableAccent": AZUL,
        "good": VERDE,
        "neutral": AMARILLO,
        "bad": ROJO,
        "textClasses": {
            "callout": {"fontFace": FUENTE, "fontSize": 22, "color": TEXTO},
            "title": {"fontFace": FUENTE, "fontSize": 11, "color": TEXTO},
            "header": {"fontFace": FUENTE, "fontSize": 11, "color": TEXTO},
            "label": {"fontFace": FUENTE, "fontSize": 9, "color": GRIS_TEXTO},
        },
        "visualStyles": estilos_visuales(),
    }


def estilos_visuales() -> dict:
    """Estilos por defecto de todos los visuales y fondo gris claro de las páginas.

    Returns:
        Sección visualStyles del tema.
    """
    return {
        "*": {
            "*": {
                "title": [
                    {
                        "fontFamily": FUENTE,
                        "fontSize": 11,
                        "bold": True,
                        "fontColor": color_solido(TEXTO),
                    }
                ],
                "valueAxis": [
                    {
                        "gridlineShow": True,
                        "gridlineColor": color_solido(BORDE),
                        "gridlineStyle": "dotted",
                        "gridlineThickness": 1,
                        "fontFamily": FUENTE,
                        "labelColor": color_solido(GRIS_TEXTO),
                    }
                ],
                "categoryAxis": [
                    {
                        "gridlineShow": False,
                        "fontFamily": FUENTE,
                        "labelColor": color_solido(GRIS_TEXTO),
                    }
                ],
                "labels": [{"fontFamily": FUENTE}],
                "legend": [{"fontFamily": FUENTE}],
            }
        },
        "page": {
            "*": {
                "background": [{"color": color_solido(FONDO), "transparency": 0}],
                "outspace": [{"color": color_solido(FONDO)}],
            }
        },
    }
