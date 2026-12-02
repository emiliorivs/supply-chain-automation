"""Estilos comunes del Excel: formatos de número, colores, fuente y bordes.

Usa la misma paleta y fuente que el dashboard de Power BI (config.py), para que el
Excel y el tablero se lean igual.
"""

from collections.abc import Callable
from datetime import date, datetime

from openpyxl.styles import Border, Font, PatternFill, Side

from config import BORDE, FUENTE, TEXTO

FORMATOS = {
    "entero": "#,##0",
    "usd": "$#,##0",
    "precio": "$#,##0.00",  # precio unitario: sin centavos, $8.99 se leería $9
    "porcentaje": "0.0%",
    "decimal": "#,##0.0",
    "decimal2": "#,##0.00",
    "fecha": "dd/mm/yyyy",
}


def argb(hexadecimal: str) -> str:
    """Convierte "#RRGGBB" al formato ARGB de openpyxl.

    Args:
        hexadecimal: Color "#RRGGBB".

    Returns:
        Color "FFRRGGBB".
    """
    return "FF" + hexadecimal.lstrip("#").upper()


def relleno(hexadecimal: str) -> PatternFill:
    """Relleno sólido.

    Args:
        hexadecimal: Color "#RRGGBB".

    Returns:
        Relleno de openpyxl.
    """
    return PatternFill("solid", fgColor=argb(hexadecimal))


def fuente(tamano: int = 10, color: str = TEXTO, negrita: bool = False) -> Font:
    """Fuente del reporte (la misma del dashboard).

    Args:
        tamano: Tamaño en puntos.
        color: Color "#RRGGBB".
        negrita: Si va en negritas.

    Returns:
        Fuente de openpyxl.
    """
    return Font(name=FUENTE, size=tamano, color=argb(color), bold=negrita)


LINEA_INFERIOR = Border(bottom=Side(style="thin", color=argb(BORDE)))


def texto_indicador(valor: object, formato: str) -> str:
    """Formatea un indicador para el log, igual que en el Excel.

    Args:
        valor: Valor del indicador.
        formato: Clave de FORMATOS.

    Returns:
        Texto formateado.
    """
    convertidores: dict[str, Callable[[object], str]] = {
        "entero": lambda v: f"{v:,.0f}",
        "usd": lambda v: f"${v:,.0f}",
        "porcentaje": lambda v: f"{v:.1%}",
        "decimal": lambda v: f"{v:,.1f}",
        "decimal2": lambda v: f"{v:,.2f}",
        "fecha": lambda v: f"{v:%d/%m/%Y}" if isinstance(v, date | datetime) else str(v),
    }
    return convertidores.get(formato, str)(valor)
