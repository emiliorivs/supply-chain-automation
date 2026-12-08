"""Log del agente en un archivo diario de logs/, para no ensuciar el chat ni la pantalla.

Lo usan el chat de terminal y la página (logs/agente_AAAA-MM-DD.log) y las pruebas del
agente (logs/pruebas_agente_AAAA-MM-DD.log). Ahí quedan las herramientas, los tokens y
el costo de cada pregunta. La key de Azure nunca se registra.
"""

import logging
from datetime import date

from config import FORMATO_LOG, RAIZ

# Registros que van al archivo: el agente (y sus herramientas), la IA y el historial.
REGISTROS = ("agente", "ia", "conversaciones")


def configurar_registro(prefijo: str) -> None:
    """Manda los registros del agente a logs/{prefijo}_AAAA-MM-DD.log.

    Se puede llamar varias veces (Streamlit vuelve a correr el script en cada clic): el
    archivo se agrega una sola vez a cada registro.

    Args:
        prefijo: Inicio del nombre del archivo, por ejemplo "agente".
    """
    carpeta = RAIZ / "logs"
    carpeta.mkdir(exist_ok=True)
    archivo = carpeta / f"{prefijo}_{date.today():%Y-%m-%d}.log"
    manejador = logging.FileHandler(archivo, encoding="utf-8")
    manejador.setFormatter(logging.Formatter(FORMATO_LOG, datefmt="%Y-%m-%d %H:%M:%S"))
    for nombre in REGISTROS:
        registro = logging.getLogger(nombre)
        registro.setLevel(logging.INFO)
        registro.propagate = False
        ya_tiene = any(
            getattr(h, "baseFilename", None) == manejador.baseFilename for h in registro.handlers
        )
        if not ya_tiene:
            registro.addHandler(manejador)
    if all(manejador not in logging.getLogger(n).handlers for n in REGISTROS):
        manejador.close()
