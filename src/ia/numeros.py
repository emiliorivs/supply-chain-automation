"""Números dentro de un texto: para comprobar que el modelo no inventa cifras.

Lo usan la validación del análisis del correo, el aviso del agente en el log y las
pruebas del agente. "188,789", "188789" y "188,789.0" cuentan como el mismo número.
"""

import re
from decimal import Decimal, InvalidOperation

# Un número suelto: 22, 188,789, 50.9, 31/01/2018 (da 31, 01 y 2018). No toma dígitos
# pegados a letras, como los de MB52 o ME2N.
PATRON_NUMERO = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)*(?![\w])")
MILES_CON_COMA = re.compile(r"^\d{1,3}(?:,\d{3})+(?:\.\d+)?$")


def normalizar(texto: str) -> Decimal | None:
    """Convierte un número escrito (188,789 · 50.9 · 01) a Decimal comparable.

    Args:
        texto: Un número tal como aparece en el texto.

    Returns:
        El número normalizado, o None si no se puede leer.
    """
    # 188,789 es separador de miles; 1,5 sería una coma decimal.
    texto = texto.replace(",", "") if MILES_CON_COMA.match(texto) else texto.replace(",", ".")
    try:
        return Decimal(texto).normalize()
    except InvalidOperation:
        return None


def numeros_en(texto: str) -> set[Decimal]:
    """Todos los números de un texto, normalizados.

    Args:
        texto: Texto libre o JSON.

    Returns:
        Conjunto de números.
    """
    numeros = (normalizar(token) for token in PATRON_NUMERO.findall(texto))
    return {numero for numero in numeros if numero is not None}


def numeros_inventados(texto: str, fuentes: str) -> list[str]:
    """Números de un texto que no aparecen en sus fuentes.

    Args:
        texto: Texto escrito por el modelo.
        fuentes: Los datos que recibió el modelo, exactamente como se mandaron.

    Returns:
        Los números tal como los escribió el modelo; vacía si todos existen.
    """
    permitidos = numeros_en(fuentes)
    return [token for token in PATRON_NUMERO.findall(texto) if normalizar(token) not in permitidos]
