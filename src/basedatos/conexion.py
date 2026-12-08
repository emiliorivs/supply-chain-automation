"""Conexión a SQL Server con autenticación de Windows y nombres delimitados."""

import logging
import re

import pyodbc

log = logging.getLogger("cargar_sql")


DRIVERS_PREFERIDOS = ["ODBC Driver 18 for SQL Server", "ODBC Driver 17 for SQL Server"]


# Nombres y conexión
def nombre_sql(nombre: str) -> str:
    """Pone un nombre entre corchetes; así SQL Server acepta espacios, acentos y paréntesis.

    Args:
        nombre: Nombre de esquema, tabla, columna o restricción.

    Returns:
        Nombre delimitado, por ejemplo "[Días reales]".
    """
    return "[" + nombre.replace("]", "]]") + "]"


def objeto_sql(esquema: str, nombre: str) -> str:
    """Nombre completo de una tabla o vista con su esquema, por ejemplo "[dw].[dim_material]".

    Args:
        esquema: Esquema (raw, dw, rpt o dbo).
        nombre: Nombre de la tabla o vista.

    Returns:
        Nombre calificado y delimitado.
    """
    return f"{nombre_sql(esquema)}.{nombre_sql(nombre)}"


def elegir_driver() -> str:
    """Elige el driver ODBC más reciente instalado.

    Returns:
        Nombre del driver.

    Raises:
        SystemExit: Si no hay ODBC Driver 17 ni 18 for SQL Server.
    """
    instalados = pyodbc.drivers()
    for driver in DRIVERS_PREFERIDOS:
        if driver in instalados:
            return driver
    raise SystemExit(
        "No se encontró el ODBC Driver 17 o 18 for SQL Server. Instálalo y vuelve a correr."
    )


def conectar(servidor: str, base: str, autocommit: bool = False) -> pyodbc.Connection:
    """Abre una conexión con autenticación de Windows, sin usuario ni contraseña.

    El driver 18 cifra la conexión por defecto y la instancia local usa un certificado
    autofirmado, por eso se acepta con TrustServerCertificate.

    Args:
        servidor: Instancia de SQL Server.
        base: Base de datos.
        autocommit: True para órdenes que no admiten transacción (CREATE DATABASE).

    Returns:
        Conexión abierta.

    Raises:
        SystemExit: Si el servidor no responde.
    """
    cadena = (
        f"DRIVER={{{elegir_driver()}}};SERVER={servidor};DATABASE={base};"
        "Trusted_Connection=yes;TrustServerCertificate=yes;"
    )
    try:
        return pyodbc.connect(cadena, autocommit=autocommit, timeout=15)
    except pyodbc.Error as error:
        raise SystemExit(
            f"No se pudo conectar a {servidor}/{base}. ¿Está iniciado el servicio "
            f"SQL Server (SQLEXPRESS)?\nDetalle: {error}"
        ) from error


def cambiar_de_usuario(conexion: pyodbc.Connection, usuario: str) -> None:
    """Pasa la sesión a un usuario de base de datos, sin posibilidad de volver.

    Lo usan el agente (solo lectura de rpt) y la página (solo filas de app) para que sea
    SQL Server el que limite lo que puede hacer cada conexión.

    Args:
        conexion: Conexión recién abierta, que no se volverá a usar con otro usuario.
        usuario: Usuario sin login de la base (una constante, nunca texto del modelo).

    Raises:
        ValueError: Si el nombre no es válido o la sesión no quedó con ese usuario.
        pyodbc.Error: Si SQL Server rechaza el cambio (por ejemplo, el usuario no existe).
    """
    # WITH NO REVERT solo se acepta en una orden directa, no con parámetros (?), por eso
    # el nombre se valida antes de ponerlo en el texto.
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", usuario):
        raise ValueError(f"{usuario!r} no es un nombre de usuario válido")
    conexion.execute(f"EXECUTE AS USER = N'{usuario}' WITH NO REVERT")
    actual = conexion.execute("SELECT USER_NAME()").fetchval()
    if actual != usuario:
        raise ValueError(f"la sesión quedó como {actual}, no como {usuario}")


def crear_base_si_no_existe(servidor: str, base: str) -> None:
    """Crea la base de datos si todavía no existe.

    Args:
        servidor: Instancia de SQL Server.
        base: Base de datos.
    """
    with conectar(servidor, "master", autocommit=True) as conexion:
        if conexion.execute("SELECT DB_ID(?)", base).fetchval() is None:
            conexion.execute(f"CREATE DATABASE {nombre_sql(base)}")
            log.info("Base de datos %s creada", base)
