"""Análisis de la semana escrito por un modelo de Azure OpenAI (Azure AI Foundry).

Python manda al modelo solo resultados ya calculados (ia.datos). El modelo no calcula
nada: solo interpreta y redacta.

Antes de usar el texto se valida que cada número que menciona exista en los datos que se
le mandaron (ia.numeros). Si falta el .env, falla la conexión o la validación no pasa,
se devuelve None y el correo se arma igual que siempre. Este módulo nunca detiene el
pipeline.

La key de Azure nunca se imprime ni se escribe en el log.
"""

import json
import logging
import os

import pandas as pd

from config import (
    ANALISIS_IA_ACTIVO,
    INSTRUCCIONES_IA,
    MAXIMO_TOKENS_RESPUESTA_IA,
    REINTENTOS_IA,
    TEMPERATURA_IA,
    TIMEOUT_IA_SEGUNDOS,
    VERSION_API_AZURE_OPENAI,
)
from ia.azure import Credenciales, costo_usd, leer_credenciales, sin_key
from ia.datos import preparar_datos
from ia.numeros import numeros_inventados

log = logging.getLogger("ia.analisis")
# httpx registra cada petición en INFO; basta con el resumen de tokens y costo.
logging.getLogger("httpx").setLevel(logging.WARNING)

# Forma obligatoria de la respuesta (structured outputs): de 4 a 6 renglones, una
# oración cada uno.
ESQUEMA_RESPUESTA = {
    "name": "analisis_semanal",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "renglones": {
                "type": "array",
                "description": "De 4 a 6 renglones. Cada elemento es UNA sola oración.",
                "minItems": 4,
                "maxItems": 6,
                "items": {"type": "string", "description": "Una sola oración corta."},
            }
        },
        "required": ["renglones"],
        "additionalProperties": False,
    },
}


def pedir_analisis(datos_json: str, credenciales: Credenciales) -> str:
    """Manda los datos al modelo y devuelve su texto. Registra tokens y costo.

    Args:
        datos_json: Datos ya calculados, en JSON.
        credenciales: Conexión a Azure OpenAI.

    Returns:
        Texto del modelo, un renglón por oración.
    """
    from openai import AzureOpenAI

    cliente = AzureOpenAI(
        azure_endpoint=credenciales.endpoint,
        api_key=credenciales.key,
        api_version=os.getenv("AZURE_OPENAI_API_VERSION") or VERSION_API_AZURE_OPENAI,
        timeout=TIMEOUT_IA_SEGUNDOS,
        max_retries=REINTENTOS_IA,
    )
    respuesta = cliente.chat.completions.create(
        model=credenciales.deployment,
        temperature=TEMPERATURA_IA,
        max_tokens=MAXIMO_TOKENS_RESPUESTA_IA,
        # JSON con una lista de 4 a 6 renglones, forzada por esquema: así el formato no
        # depende de que el modelo separe bien las oraciones.
        response_format={"type": "json_schema", "json_schema": ESQUEMA_RESPUESTA},
        messages=[
            {"role": "system", "content": INSTRUCCIONES_IA},
            {"role": "user", "content": f"Datos de la semana:\n{datos_json}"},
        ],
    )
    uso = respuesta.usage
    if uso is not None:
        log.info(
            "Análisis IA: %s tokens (%s de entrada, %s de salida), costo aprox. %.5f USD",
            uso.total_tokens,
            uso.prompt_tokens,
            uso.completion_tokens,
            costo_usd(uso.prompt_tokens, uso.completion_tokens),
        )
    return unir_renglones(respuesta.choices[0].message.content or "")


def unir_renglones(contenido: str) -> str:
    """Convierte la respuesta JSON del modelo en texto, un renglón por oración.

    Args:
        contenido: Respuesta del modelo, de la forma {"renglones": ["...", "..."]}.

    Returns:
        Renglones unidos con salto de línea, sin vacíos.

    Raises:
        ValueError: Si la respuesta no tiene esa forma.
    """
    renglones = json.loads(contenido).get("renglones")
    if not isinstance(renglones, list) or not all(isinstance(r, str) for r in renglones):
        raise ValueError("la respuesta no trae una lista 'renglones' de textos")
    return "\n".join(" ".join(r.split()) for r in renglones if r.strip())


def validar_analisis(analisis: str, datos_json: str) -> bool:
    """Revisa que el análisis use solo números de los datos y respete el formato.

    Args:
        analisis: Texto del modelo.
        datos_json: Los datos exactamente como se mandaron.

    Returns:
        True si se puede usar. Cada motivo de rechazo queda como WARNING en el log.
    """
    if not analisis:
        log.warning("Análisis IA descartado: el modelo devolvió un texto vacío.")
        return False
    inventados = numeros_inventados(analisis, datos_json)
    if inventados:
        log.warning(
            "Análisis IA descartado: menciona números que no están en los datos: %s",
            ", ".join(inventados),
        )
        log.warning("Texto descartado:\n%s", analisis)
        return False
    if ";" in analisis:
        log.warning("Análisis IA descartado: usa punto y coma.\n%s", analisis)
        return False
    renglones = len(analisis.splitlines())
    if not 4 <= renglones <= 6:
        # No se descarta: el contenido es válido, solo se sale del largo pedido.
        log.warning("Análisis IA con %s renglones (se pidieron de 4 a 6).", renglones)
    return True


def generar_analisis(
    resumen: pd.DataFrame,
    reorden: pd.DataFrame,
    solicitudes: pd.DataFrame,
    cumplimiento: pd.DataFrame,
) -> str | None:
    """Pide y valida el análisis de la semana. Nunca lanza excepciones.

    Args:
        resumen: Indicadores del reporte.
        reorden: Propuesta de compra.
        solicitudes: Solicitudes de pedido.
        cumplimiento: Cumplimiento por proveedor.

    Returns:
        El análisis validado, o None si no se pudo generar o no pasó la validación.
    """
    if not ANALISIS_IA_ACTIVO:
        log.info("Análisis IA desactivado en config.py (ANALISIS_IA_ACTIVO).")
        return None
    key = ""
    try:
        credenciales = leer_credenciales()
        if credenciales is None:
            return None
        key = credenciales.key
        datos_json = json.dumps(
            preparar_datos(resumen, reorden, solicitudes, cumplimiento),
            ensure_ascii=False,
            indent=1,
        )
        analisis = pedir_analisis(datos_json, credenciales)
    except Exception as error:  # noqa: BLE001 - la IA nunca debe detener el pipeline
        log.warning(
            "Análisis IA omitido por un error (%s): %s",
            type(error).__name__,
            sin_key(str(error), key),
        )
        return None
    return analisis if validar_analisis(analisis, datos_json) else None
