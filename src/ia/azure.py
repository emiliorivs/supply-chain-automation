"""Conexión a Azure OpenAI: credenciales del .env y costo de cada llamada.

Lo usan el análisis del correo (ia.analisis) y el agente del planner (agente.agente).
La key nunca se imprime ni se escribe en el log.
"""

import logging
import os
from dataclasses import dataclass

from config import PRECIO_IA_ENTRADA_USD_POR_MILLON, PRECIO_IA_SALIDA_USD_POR_MILLON, RAIZ

log = logging.getLogger("ia.analisis")

VARIABLES_ENV = ("AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_KEY", "AZURE_OPENAI_DEPLOYMENT")


@dataclass
class Credenciales:
    """Datos de conexión leídos del .env. La key nunca se muestra."""

    endpoint: str
    key: str
    deployment: str

    def __repr__(self) -> str:
        """Representación sin la key, por si alguien la imprime."""
        return f"Credenciales(endpoint={self.endpoint!r}, deployment={self.deployment!r})"


def leer_credenciales() -> Credenciales | None:
    """Lee las credenciales del .env de la raíz (o del entorno, si ya están definidas).

    Returns:
        Las credenciales, o None si falta alguna.
    """
    from dotenv import load_dotenv

    load_dotenv(RAIZ / ".env", override=False)
    valores = {nombre: os.getenv(nombre, "").strip() for nombre in VARIABLES_ENV}
    faltantes = [nombre for nombre, valor in valores.items() if not valor]
    if faltantes:
        log.warning("Análisis IA omitido: faltan variables en .env: %s", ", ".join(faltantes))
        return None
    return Credenciales(*valores.values())


def sin_key(texto: str, key: str) -> str:
    """Borra la key de un mensaje de error, por si el SDK la incluyera.

    Args:
        texto: Mensaje que se va a registrar.
        key: Key de Azure (vacía si todavía no se leyó).

    Returns:
        El mensaje con la key reemplazada por ***.
    """
    return texto.replace(key, "***") if key else texto


def costo_usd(tokens_entrada: int, tokens_salida: int) -> float:
    """Costo aproximado de una llamada con los precios de config.py.

    Args:
        tokens_entrada: Tokens enviados al modelo.
        tokens_salida: Tokens que escribió el modelo.

    Returns:
        Costo en USD.
    """
    return (
        tokens_entrada * PRECIO_IA_ENTRADA_USD_POR_MILLON
        + tokens_salida * PRECIO_IA_SALIDA_USD_POR_MILLON
    ) / 1_000_000
