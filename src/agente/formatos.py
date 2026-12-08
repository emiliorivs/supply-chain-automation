"""Formatos de los números que devuelven las herramientas, iguales al Excel y al correo.

1,234 · 1,234 USD · 50.9% · 2.3 · 31/01/2018. El modelo copia los textos tal cual, así
no tiene que redondear ni convertir nada.
"""

from datetime import date, datetime
from decimal import Decimal


def entero(valor: object) -> str:
    """Número entero con separador de miles."""
    return f"{float(valor):,.0f}"


def dinero(valor: object) -> str:
    """Monto en USD sin centavos, como en el correo."""
    return f"{float(valor):,.0f} USD"


def porcentaje(valor: object) -> str:
    """Fracción como porcentaje con un decimal."""
    return f"{float(valor):.1%}"


def decimal(valor: object, decimales: int = 1) -> str:
    """Número con los decimales indicados, o "sin dato" si viene vacío."""
    if valor is None:
        return "sin dato"
    return f"{float(valor):,.{decimales}f}"


def fecha(valor: date | datetime) -> str:
    """Fecha como 31/01/2018."""
    return f"{valor:%d/%m/%Y}"


def valor_json(valor: object) -> object:
    """Convierte lo que json no sabe escribir: los Decimal de SQL Server pasan a float.

    Args:
        valor: Un valor que json.dumps no reconoce.

    Returns:
        El valor convertido, o el mismo si no es Decimal.
    """
    return float(valor) if isinstance(valor, Decimal) else valor
