"""Acceso de solo lectura del agente a las vistas rpt de SQL Server.

Seguridad:
- El modelo nunca escribe SQL. Solo elige una herramienta y le pasa argumentos, que
  llegan a SQL Server como parámetros (?), nunca pegados al texto de la consulta.
- Toda consulta es un SELECT armado con fragmentos fijos (agente.consultas). Antes de
  ejecutarla se revisa que no tenga órdenes de escritura.
- Cada conexión cambia al usuario agente_lectura (sql/agente_lectura.sql), que solo
  tiene SELECT sobre el esquema rpt, con EXECUTE AS ... WITH NO REVERT. Así es SQL
  Server el que impide escribir o leer fuera de rpt, y la sesión no puede volver a
  los permisos de Windows con que se conectó.
- Cada consulta corre en una transacción que siempre se deshace (rollback) y la
  conexión se cierra al terminar.
"""

import re

import pyodbc

from basedatos.conexion import cambiar_de_usuario, conectar
from config import BASE_DATOS, SERVIDOR_SQL, TIMEOUT_CONSULTA_SQL_SEGUNDOS, USUARIO_SQL_AGENTE

# Sin pool de conexiones: una conexión que hizo EXECUTE AS ... WITH NO REVERT no se puede
# reutilizar, así que cada consulta abre la suya y la cierra.
pyodbc.pooling = False

# Comparación sin distinguir mayúsculas ni acentos: "plasticos" encuentra "Plásticos".
SIN_ACENTOS = "COLLATE Latin1_General_CI_AI"
PALABRAS_PROHIBIDAS = re.compile(
    r"\b(INSERT|UPDATE|DELETE|MERGE|DROP|ALTER|CREATE|TRUNCATE|EXEC|EXECUTE|GRANT|"
    r"REVOKE|DENY|BACKUP|RESTORE|SHUTDOWN|INTO|OPENROWSET|OPENQUERY|BULK)\b",
    re.IGNORECASE,
)


class ConsultaFallidaError(Exception):
    """La consulta no se pudo hacer (base apagada, timeout, argumento inválido...)."""


def revisar_solo_lectura(sql: str) -> None:
    """Confirma que una consulta sea un único SELECT sin órdenes de escritura.

    Args:
        sql: Texto de la consulta.

    Raises:
        ConsultaFallidaError: Si no empieza con SELECT o WITH, trae ";" o una orden prohibida.
    """
    texto = sql.strip()
    if not re.match(r"^(SELECT|WITH)\b", texto, re.IGNORECASE):
        raise ConsultaFallidaError("solo se permiten consultas SELECT")
    if ";" in texto or PALABRAS_PROHIBIDAS.search(texto):
        raise ConsultaFallidaError("la consulta contiene una orden no permitida")


def cambiar_a_usuario_lectura(conexion: pyodbc.Connection) -> None:
    """Pasa la sesión al usuario de solo lectura, sin posibilidad de volver.

    Args:
        conexion: Conexión recién abierta.

    Raises:
        ConsultaFallidaError: Si el usuario no existe o la sesión no quedó con él. En ese
            caso no se consulta nada (falla cerrado).
    """
    try:
        cambiar_de_usuario(conexion, USUARIO_SQL_AGENTE)
    except ValueError as error:
        raise ConsultaFallidaError(str(error)) from error
    except pyodbc.Error as error:
        raise ConsultaFallidaError(
            f"no se pudo usar el usuario {USUARIO_SQL_AGENTE} ({error.args[0]}). Si no "
            "existe, corre sql/agente_lectura.sql"
        ) from error


def consultar(sql: str, parametros: tuple = ()) -> list[dict]:
    """Ejecuta un SELECT fijo con parámetros y devuelve las filas como diccionarios.

    Args:
        sql: Consulta armada solo con texto fijo del paquete agente.
        parametros: Valores de los "?", en orden.

    Returns:
        Una lista con un diccionario por fila.

    Raises:
        ConsultaFallidaError: Si la consulta no es de solo lectura o SQL Server falla.
    """
    revisar_solo_lectura(sql)
    try:
        conexion = conectar(SERVIDOR_SQL, BASE_DATOS)
    except SystemExit as error:  # conectar() termina el script; aquí solo es un error
        raise ConsultaFallidaError("no se pudo conectar a SQL Server") from error
    try:
        conexion.timeout = TIMEOUT_CONSULTA_SQL_SEGUNDOS
        cambiar_a_usuario_lectura(conexion)
        cursor = conexion.execute(sql, *parametros)
        columnas = [descripcion[0] for descripcion in cursor.description]
        return [dict(zip(columnas, fila, strict=True)) for fila in cursor.fetchall()]
    except pyodbc.Error as error:
        raise ConsultaFallidaError(f"SQL Server devolvió un error: {error.args[0]}") from error
    finally:
        # Nunca se confirma nada: aunque una consulta escribiera, se deshace.
        conexion.rollback()
        conexion.close()


def patron_like(texto: str) -> str:
    """Convierte texto del usuario en un patrón LIKE "contiene", escapando comodines.

    Args:
        texto: Palabra a buscar.

    Returns:
        Patrón como "%polo%", con %, _ y [ tratados como texto.
    """
    escapado = texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return "%" + escapado.replace("[", "\\[") + "%"
