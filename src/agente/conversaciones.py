"""Conversaciones guardadas de la página del agente, en el esquema app de SQL Server.

Guarda el historial completo del agente (incluidas las llamadas a herramientas y sus
resultados) para que una conversación se pueda reabrir y seguir con todo su contexto.

Conexión:
- La cadena sale de APP_SQL_CONEXION en el .env. Sin definir, usa el SQL Server local
  con autenticación de Windows. Así, para pasar a Azure SQL solo se cambia el .env.
- Cada sesión cambia al usuario app_conversaciones (sql/app_conversaciones.sql), que
  solo puede leer y escribir filas del esquema app. APP_SQL_USUARIO permite cambiar o
  quitar ese paso.
- Cualquier falla se convierte en HistorialNoDisponibleError: la página sigue
  funcionando sin guardar. El log nunca incluye la cadena de conexión.
"""

import json
import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

import pyodbc

from basedatos.conexion import cambiar_de_usuario, elegir_driver
from config import (
    BASE_DATOS,
    CONVERSACIONES_RECIENTES,
    LARGO_TITULO_CONVERSACION,
    RAIZ,
    SERVIDOR_SQL,
    TIMEOUT_CONEXION_APP_SEGUNDOS,
    USUARIO_SQL_APP,
)

log = logging.getLogger("conversaciones")

# Una conexión que hizo EXECUTE AS ... WITH NO REVERT no se puede reutilizar.
pyodbc.pooling = False


class HistorialNoDisponibleError(Exception):
    """No se pudo leer o guardar en el esquema app."""


@dataclass
class Conversacion:
    """Una conversación de la lista de recientes."""

    id: int
    titulo: str


# Conexión
def cadena_conexion() -> str:
    """Cadena ODBC del .env (APP_SQL_CONEXION) o la del SQL Server local por defecto.

    Returns:
        Cadena de conexión.
    """
    from dotenv import load_dotenv

    load_dotenv(RAIZ / ".env", override=False)
    cadena = os.getenv("APP_SQL_CONEXION", "").strip()
    if cadena:
        return cadena
    return (
        f"DRIVER={{{elegir_driver()}}};SERVER={SERVIDOR_SQL};DATABASE={BASE_DATOS};"
        "Trusted_Connection=yes;TrustServerCertificate=yes;"
    )


def usuario_sesion() -> str:
    """Usuario al que cambia cada sesión. Vacío = conectarse sin cambiar de usuario."""
    valor = os.getenv("APP_SQL_USUARIO")
    return USUARIO_SQL_APP if valor is None else valor.strip()


@contextmanager
def sesion() -> Iterator[pyodbc.Cursor]:
    """Abre una conexión como app_conversaciones, confirma al final y la cierra.

    Yields:
        Cursor listo para usar.

    Raises:
        HistorialNoDisponibleError: Si no se pudo conectar, cambiar de usuario o
            completar la operación. Lo que se haya hecho se deshace.
    """
    try:
        conexion = pyodbc.connect(cadena_conexion(), timeout=TIMEOUT_CONEXION_APP_SEGUNDOS)
    except (pyodbc.Error, SystemExit) as error:  # SystemExit: elegir_driver() sin driver
        log.warning("Historial: no se pudo conectar (%s)", _codigo(error))
        raise HistorialNoDisponibleError("sin conexión") from error
    try:
        conexion.timeout = TIMEOUT_CONEXION_APP_SEGUNDOS * 2
        usuario = usuario_sesion()
        if usuario:
            _cambiar_usuario(conexion, usuario)
        cursor = conexion.cursor()
        yield cursor
        conexion.commit()
    except pyodbc.Error as error:
        conexion.rollback()
        log.warning("Historial: falló la operación (%s)", _codigo(error))
        raise HistorialNoDisponibleError("falló la operación") from error
    finally:
        conexion.close()


def _cambiar_usuario(conexion: pyodbc.Connection, usuario: str) -> None:
    """Pasa la sesión al usuario indicado sin posibilidad de volver.

    Args:
        conexion: Conexión recién abierta.
        usuario: Usuario de APP_SQL_USUARIO (por defecto app_conversaciones).

    Raises:
        HistorialNoDisponibleError: Si el nombre no es válido o la sesión no quedó con él.
        pyodbc.Error: Si SQL Server rechaza el cambio.
    """
    try:
        cambiar_de_usuario(conexion, usuario)
    except ValueError as error:
        raise HistorialNoDisponibleError(str(error)) from error


def _codigo(error: BaseException) -> str:
    """Código del error, sin el mensaje completo (que podría traer datos de conexión)."""
    if isinstance(error, pyodbc.Error) and error.args:
        return f"{type(error).__name__} {error.args[0]}"
    return type(error).__name__


# Mensajes del agente
def es_visible(mensaje: dict) -> bool:
    """Indica si un mensaje del historial del agente se muestra en el chat.

    Se muestran las preguntas y las respuestas finales. Las llamadas a herramientas y
    sus resultados se guardan, pero no se muestran.

    Args:
        mensaje: Mensaje del historial del agente.

    Returns:
        True si es una pregunta o una respuesta con texto.
    """
    if mensaje.get("role") == "user":
        return True
    return (
        mensaje.get("role") == "assistant"
        and bool(mensaje.get("content"))
        and not mensaje.get("tool_calls")
    )


def titulo_de(pregunta: str) -> str:
    """Título de una conversación: su primera pregunta, recortada en una palabra completa.

    Args:
        pregunta: Primera pregunta.

    Returns:
        Título de LARGO_TITULO_CONVERSACION caracteres como máximo.
    """
    texto = " ".join(pregunta.split()).strip("¿?¡! ")
    if len(texto) <= LARGO_TITULO_CONVERSACION:
        return texto
    corte = texto[: LARGO_TITULO_CONVERSACION - 1].rsplit(" ", 1)[0]
    return corte + "…"


# Operaciones
def listar_recientes() -> list[Conversacion]:
    """Conversaciones más recientes primero.

    Returns:
        Hasta CONVERSACIONES_RECIENTES conversaciones.
    """
    with sesion() as cursor:
        filas = cursor.execute(
            "SELECT TOP (?) [id], [titulo] FROM [app].[conversaciones] "
            "ORDER BY [actualizada] DESC, [id] DESC",
            CONVERSACIONES_RECIENTES,
        ).fetchall()
    return [Conversacion(int(fila.id), fila.titulo) for fila in filas]


def crear(titulo: str) -> int:
    """Crea una conversación vacía.

    Args:
        titulo: Título de la conversación.

    Returns:
        Su id.
    """
    with sesion() as cursor:
        return int(
            cursor.execute(
                "INSERT INTO [app].[conversaciones] ([titulo]) OUTPUT INSERTED.[id] VALUES (?)",
                titulo[:120],
            ).fetchval()
        )


def guardar_mensajes(conversacion_id: int, mensajes: list[dict], desde_orden: int) -> None:
    """Agrega mensajes nuevos al final de una conversación y la marca como actualizada.

    Args:
        conversacion_id: Conversación.
        mensajes: Mensajes del historial del agente que todavía no se guardaron.
        desde_orden: Número de orden del primero (los ya guardados empiezan en 0).
    """
    if not mensajes:
        return
    filas = [
        (
            conversacion_id,
            desde_orden + posicion,
            mensaje.get("role", ""),
            mensaje.get("content"),
            json.dumps(mensaje, ensure_ascii=False),
        )
        for posicion, mensaje in enumerate(mensajes)
    ]
    with sesion() as cursor:
        cursor.executemany(
            "INSERT INTO [app].[mensajes] ([conversacion_id], [orden], [rol], [contenido], "
            "[datos]) VALUES (?, ?, ?, ?, ?)",
            filas,
        )
        cursor.execute(
            "UPDATE [app].[conversaciones] SET [actualizada] = SYSUTCDATETIME() WHERE [id] = ?",
            conversacion_id,
        )


def cargar_mensajes(conversacion_id: int) -> list[dict]:
    """Historial completo de una conversación, en orden, listo para el agente.

    Args:
        conversacion_id: Conversación.

    Returns:
        Mensajes como los guarda el agente (sin las instrucciones del sistema).
    """
    with sesion() as cursor:
        filas = cursor.execute(
            "SELECT [datos] FROM [app].[mensajes] WHERE [conversacion_id] = ? ORDER BY [orden]",
            conversacion_id,
        ).fetchall()
    return [json.loads(fila.datos) for fila in filas]


def borrar(conversacion_id: int) -> None:
    """Borra una conversación y sus mensajes (ON DELETE CASCADE).

    Args:
        conversacion_id: Conversación.
    """
    with sesion() as cursor:
        cursor.execute("DELETE FROM [app].[conversaciones] WHERE [id] = ?", conversacion_id)
