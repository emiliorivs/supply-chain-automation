"""Lógica del agente: conversación con el modelo, uso de herramientas, límites y log.

No imprime nada ni lee del teclado: la interfaz (el chat de terminal o la página de
Streamlit) solo crea un Agente y llama a preguntar(). La conversación vive en el objeto,
así que las preguntas de seguimiento ("¿y su proveedor?") tienen contexto.

La key de Azure nunca se imprime ni se registra.
"""

import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any

from agente.catalogo import DEFINICIONES, ejecutar_herramienta
from config import (
    INSTRUCCIONES_AGENTE,
    MAX_LLAMADAS_HERRAMIENTAS_AGENTE,
    MAXIMO_TOKENS_RESPUESTA_AGENTE,
    MENSAJE_AGENTE_NO_COMPLETADA,
    REINTENTOS_IA,
    TEMPERATURA_AGENTE,
    TIMEOUT_AGENTE_SEGUNDOS,
    VERSION_API_AZURE_OPENAI,
)
from ia.azure import costo_usd, leer_credenciales, sin_key
from ia.numeros import numeros_inventados

log = logging.getLogger("agente")
# La librería HTTP de openai registra cada petición en INFO; basta con el resumen por
# pregunta (herramientas, tokens y costo).
for _libreria in ("httpx", "httpx2"):
    logging.getLogger(_libreria).setLevel(logging.WARNING)


class AgenteNoDisponibleError(Exception):
    """El agente no se puede iniciar (por ejemplo, faltan credenciales en .env)."""


class LimiteAlcanzadoError(Exception):
    """La pregunta superó el máximo de herramientas o el tiempo permitido."""


@dataclass
class Respuesta:
    """Lo que devuelve el agente por cada pregunta."""

    texto: str
    completa: bool
    herramientas: list[str] = field(default_factory=list)
    tokens_entrada: int = 0
    tokens_salida: int = 0

    @property
    def costo_usd(self) -> float:
        """Costo aproximado de la pregunta con los precios de config.py."""
        return costo_usd(self.tokens_entrada, self.tokens_salida)


class Agente:
    """Asistente del planner con memoria de la conversación."""

    def __init__(self) -> None:
        """Lee las credenciales del .env y prepara el cliente de Azure OpenAI.

        Raises:
            AgenteNoDisponibleError: Si faltan credenciales o la librería openai.
        """
        credenciales = leer_credenciales()
        if credenciales is None:
            raise AgenteNoDisponibleError("faltan credenciales de Azure OpenAI en el archivo .env")
        try:
            from openai import AzureOpenAI
        except ImportError as error:
            raise AgenteNoDisponibleError(
                "falta la librería openai: pip install -r requirements.txt"
            ) from error
        self._key = credenciales.key
        self._modelo = credenciales.deployment
        self._cliente = AzureOpenAI(
            azure_endpoint=credenciales.endpoint,
            api_key=credenciales.key,
            api_version=VERSION_API_AZURE_OPENAI,
            max_retries=REINTENTOS_IA,
        )
        self.historial: list[dict] = [{"role": "system", "content": INSTRUCCIONES_AGENTE}]

    def __repr__(self) -> str:
        """Representación sin la key."""
        return f"Agente(modelo={self._modelo!r}, mensajes={len(self.historial)})"

    def reiniciar(self) -> None:
        """Borra la conversación y deja solo las instrucciones."""
        del self.historial[1:]

    def preguntar(self, pregunta: str) -> Respuesta:
        """Contesta una pregunta usando las herramientas que necesite.

        Nunca lanza excepciones: si algo falla o se pasa de los límites, devuelve el
        mensaje de config.MENSAJE_AGENTE_NO_COMPLETADA.

        Args:
            pregunta: Texto del usuario.

        Returns:
            La respuesta con las herramientas usadas, los tokens y el costo.
        """
        respuesta = Respuesta(texto="", completa=False)
        mensajes = [*self.historial, {"role": "user", "content": pregunta}]
        inicio = time.monotonic()
        try:
            respuesta.texto = self._resolver(mensajes, respuesta, inicio)
            respuesta.completa = True
            # Se guarda todo, incluidas las herramientas, para las preguntas de seguimiento.
            self.historial[:] = [*mensajes, {"role": "assistant", "content": respuesta.texto}]
            self._revisar_numeros(respuesta.texto, mensajes, pregunta)
        except LimiteAlcanzadoError as motivo:
            log.warning("Pregunta sin completar: %s", motivo)
        except Exception as error:  # noqa: BLE001 - la interfaz nunca debe caerse
            log.warning(
                "Pregunta sin completar por un error (%s): %s",
                type(error).__name__,
                sin_key(str(error), self._key),
            )
        if not respuesta.completa:
            respuesta.texto = MENSAJE_AGENTE_NO_COMPLETADA
            # Al historial solo pasa la pregunta y el aviso, sin resultados a medias.
            self.historial.extend(
                [
                    {"role": "user", "content": pregunta},
                    {"role": "assistant", "content": respuesta.texto},
                ]
            )
        _registrar(pregunta, respuesta, time.monotonic() - inicio)
        return respuesta

    def _resolver(self, mensajes: list[dict], respuesta: Respuesta, inicio: float) -> str:
        """Ciclo modelo -> herramientas -> modelo hasta tener una respuesta en texto.

        Args:
            mensajes: Conversación hasta la pregunta; se le agregan las herramientas.
            respuesta: Donde se acumulan herramientas y tokens.
            inicio: Momento en que empezó la pregunta (time.monotonic).

        Returns:
            El texto final del modelo.

        Raises:
            LimiteAlcanzadoError: Si se pasa del tiempo o del máximo de herramientas.
        """
        llamadas = 0
        while True:
            mensaje = self._llamar_modelo(mensajes, respuesta, inicio)
            if not mensaje.tool_calls:
                return (mensaje.content or "").strip()
            llamadas += len(mensaje.tool_calls)
            if llamadas > MAX_LLAMADAS_HERRAMIENTAS_AGENTE:
                raise LimiteAlcanzadoError(
                    f"pidió {llamadas} herramientas (máximo {MAX_LLAMADAS_HERRAMIENTAS_AGENTE})"
                )
            mensajes.append(
                {
                    "role": "assistant",
                    "content": mensaje.content,
                    "tool_calls": [llamada.model_dump() for llamada in mensaje.tool_calls],
                }
            )
            _ejecutar_llamadas(mensaje.tool_calls, mensajes, respuesta, inicio)

    def _llamar_modelo(self, mensajes: list[dict], respuesta: Respuesta, inicio: float) -> Any:
        """Una vuelta al modelo con el tiempo que queda; suma los tokens a la respuesta.

        Args:
            mensajes: Conversación completa hasta ahora.
            respuesta: Donde se acumulan los tokens.
            inicio: Momento en que empezó la pregunta (time.monotonic).

        Returns:
            El mensaje del modelo (texto o llamadas a herramientas).

        Raises:
            LimiteAlcanzadoError: Si ya no queda tiempo.
        """
        restante = TIMEOUT_AGENTE_SEGUNDOS - (time.monotonic() - inicio)
        if restante <= 1:
            raise LimiteAlcanzadoError(f"se pasó de {TIMEOUT_AGENTE_SEGUNDOS} s")
        resultado = self._cliente.chat.completions.create(
            model=self._modelo,
            messages=mensajes,
            tools=DEFINICIONES,
            tool_choice="auto",
            temperature=TEMPERATURA_AGENTE,
            max_tokens=MAXIMO_TOKENS_RESPUESTA_AGENTE,
            timeout=restante,
        )
        if resultado.usage is not None:
            respuesta.tokens_entrada += resultado.usage.prompt_tokens
            respuesta.tokens_salida += resultado.usage.completion_tokens
        return resultado.choices[0].message

    @staticmethod
    def _revisar_numeros(texto: str, mensajes: list[dict], pregunta: str) -> None:
        """Avisa en el log si la respuesta trae números que no dio ninguna herramienta.

        No bloquea la respuesta: sirve para detectar cuándo el modelo calcula o inventa.
        """
        fuentes = "\n".join(
            [pregunta, *(m["content"] for m in mensajes if m["role"] in ("tool", "user"))]
        )
        inventados = numeros_inventados(texto, fuentes)
        if inventados:
            log.warning(
                "La respuesta trae números que no vienen de las herramientas: %s",
                ", ".join(inventados),
            )


def _argumentos_cortos(argumentos_json: str) -> str:
    """Argumentos de una herramienta para el log, en una línea."""
    try:
        valores = json.loads(argumentos_json or "{}")
    except json.JSONDecodeError:
        return argumentos_json
    return ", ".join(f"{clave}={valor!r}" for clave, valor in valores.items())


def _ejecutar_llamadas(
    llamadas: list[Any], mensajes: list[dict], respuesta: Respuesta, inicio: float
) -> None:
    """Corre las herramientas que pidió el modelo y agrega sus resultados a la conversación.

    Args:
        llamadas: Llamadas a herramientas del mensaje del modelo.
        mensajes: Conversación; se le agrega un mensaje "tool" por llamada.
        respuesta: Donde se anotan las herramientas usadas.
        inicio: Momento en que empezó la pregunta (time.monotonic).

    Raises:
        LimiteAlcanzadoError: Si se pasa del tiempo entre una herramienta y otra.
    """
    for llamada in llamadas:
        if time.monotonic() - inicio > TIMEOUT_AGENTE_SEGUNDOS:
            raise LimiteAlcanzadoError(f"se pasó de {TIMEOUT_AGENTE_SEGUNDOS} s")
        nombre, argumentos = llamada.function.name, llamada.function.arguments
        respuesta.herramientas.append(f"{nombre}({_argumentos_cortos(argumentos)})")
        mensajes.append(
            {
                "role": "tool",
                "tool_call_id": llamada.id,
                "content": ejecutar_herramienta(nombre, argumentos),
            }
        )


def _registrar(pregunta: str, respuesta: Respuesta, segundos: float) -> None:
    """Deja en el log el resumen de una pregunta: herramientas, tokens, costo y tiempo.

    Args:
        pregunta: Texto del usuario.
        respuesta: Respuesta ya terminada.
        segundos: Lo que tardó la pregunta.
    """
    log.info(
        "Pregunta: %r | herramientas: %s | %s tokens (%s de entrada, %s de salida) | "
        "costo aprox. %.5f USD | %.1f s",
        pregunta,
        ", ".join(respuesta.herramientas) or "ninguna",
        respuesta.tokens_entrada + respuesta.tokens_salida,
        respuesta.tokens_entrada,
        respuesta.tokens_salida,
        respuesta.costo_usd,
        segundos,
    )
