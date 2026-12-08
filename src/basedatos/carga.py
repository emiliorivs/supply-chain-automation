"""Carga de datos dentro de la transacción: raw, modelo estrella, historial y vistas."""

from datetime import datetime

import pandas as pd
import pyodbc

from basedatos.conexion import nombre_sql, objeto_sql
from basedatos.estructura import (
    HISTORIAL,
    RAW,
    TIPOS_SQL,
    ddl_historial,
    ddl_raw,
    ddl_tabla,
    ddl_vista,
    diferencias_columnas,
)
from esquema import (
    DIMENSIONES,
    ESQUEMA,
    ESQUEMA_DW,
    ESQUEMA_RAW,
    HECHOS,
    RELACIONES,
    VISTAS_SQL,
)

FILAS_POR_LOTE = 20_000  # limita la memoria del INSERT masivo con tablas anchas


# Carga
def convertir_filas(tabla: pd.DataFrame) -> list[tuple]:
    """Convierte un DataFrame en tuplas de Python (pyodbc no acepta NaN ni tipos numpy).

    Args:
        tabla: Datos a insertar.

    Returns:
        Lista de tuplas, con None donde había valores faltantes.
    """
    limpia = tabla.astype(object).where(tabla.notna(), None)
    return list(limpia.itertuples(index=False, name=None))


def insertar(
    cursor: pyodbc.Cursor, objeto: str, datos: pd.DataFrame, fijas: dict | None = None
) -> None:
    """Inserta un DataFrame de forma masiva, en lotes.

    fast_executemany manda las filas en bloques en vez de una por una: fact_pedidos
    pasa de minutos a segundos.

    Args:
        cursor: Cursor dentro de la transacción.
        objeto: Tabla de destino con su esquema, por ejemplo "[dw].[fact_pedidos]".
        datos: Filas a insertar.
        fijas: Columnas con el mismo valor en todas las filas, por ejemplo la fecha de ejecución.
    """
    fijas = fijas or {}
    columnas = [*fijas, *datos.columns]
    filas = [(*fijas.values(), *fila) for fila in convertir_filas(datos)]
    sql = (
        f"INSERT INTO {objeto} ({', '.join(nombre_sql(c) for c in columnas)}) "
        f"VALUES ({', '.join('?' * len(columnas))})"
    )
    cursor.fast_executemany = True
    for inicio in range(0, len(filas), FILAS_POR_LOTE):
        cursor.executemany(sql, filas[inicio : inicio + FILAS_POR_LOTE])


def cargar_raw(cursor: pyodbc.Cursor, raw: pd.DataFrame) -> None:
    """Recrea raw.dataco; se recrea porque sus tipos salen de los datos.

    Args:
        cursor: Cursor dentro de la transacción.
        raw: DataCo tal como viene.
    """
    cursor.execute(f"DROP TABLE IF EXISTS {objeto_sql(ESQUEMA_RAW, RAW)}")
    cursor.execute(ddl_raw(raw))
    insertar(cursor, objeto_sql(ESQUEMA_RAW, RAW), raw)


def con_dependientes(tablas: set[str]) -> set[str]:
    """Agrega a un grupo de tablas los hechos que apuntan con llave foránea a sus dimensiones.

    Una dimensión no se puede borrar mientras un hecho la referencia, así que recargar
    una dimensión obliga a recargar también esos hechos.

    Args:
        tablas: Tablas de dw a recargar.

    Returns:
        Las mismas tablas más los hechos que dependen de ellas.
    """
    return tablas | {hecho for hecho, _, dimension, _ in RELACIONES if dimension in tablas}


def recrear_modelo(
    cursor: pyodbc.Cursor, tablas: dict[str, pd.DataFrame], solo: set[str] | None = None
) -> None:
    """Borra y vuelve a crear el modelo estrella de dw, o parte de él, con sus datos.

    Se borran los hechos antes que las dimensiones y se cargan las dimensiones antes
    que los hechos, porque las llaves foráneas lo exigen.

    Args:
        cursor: Cursor dentro de la transacción.
        tablas: Diccionario {nombre de tabla: tabla}.
        solo: Tablas a recrear (se agregan los hechos que dependen de ellas); None
            para recrear todas.
    """
    elegidas = set(ESQUEMA) if solo is None else con_dependientes(solo)
    for tabla in [*HECHOS, *DIMENSIONES]:
        if tabla in elegidas:
            cursor.execute(f"DROP TABLE IF EXISTS {objeto_sql(ESQUEMA_DW, tabla)}")
    for tabla in [*DIMENSIONES, *HECHOS]:
        if tabla in elegidas:
            cursor.execute(ddl_tabla(tabla))
            insertar(cursor, objeto_sql(ESQUEMA_DW, tabla), tablas[tabla])


def crear_vistas(cursor: pyodbc.Cursor) -> None:
    """Crea o actualiza las vistas de rpt (las de Power BI y las del agente).

    Args:
        cursor: Cursor dentro de la transacción.
    """
    for tabla in VISTAS_SQL:
        cursor.execute(ddl_vista(tabla))


def agregar_columnas_nuevas_historial(cursor: pyodbc.Cursor) -> list[str]:
    """Agrega al historial las columnas que fact_reorden ganó, en vez de borrarlo.

    Las ejecuciones viejas quedan con NULL en la columna nueva, porque ese dato no
    existía cuando se corrieron. Los INSERT nombran cada columna, así que el orden
    físico no importa.

    Args:
        cursor: Cursor dentro de la transacción.

    Returns:
        Nombres de las columnas agregadas.
    """
    existentes = {
        fila[0]
        for fila in cursor.execute(
            "SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS "
            "WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ?",
            ESQUEMA_DW,
            HISTORIAL,
        )
    }
    nuevas = [columna for columna in ESQUEMA["fact_reorden"] if columna not in existentes]
    for columna in nuevas:
        tipo = TIPOS_SQL[ESQUEMA["fact_reorden"][columna]]
        cursor.execute(
            f"ALTER TABLE {objeto_sql(ESQUEMA_DW, HISTORIAL)} ADD {nombre_sql(columna)} {tipo} NULL"
        )
    return nuevas


def agregar_historial(
    cursor: pyodbc.Cursor, reorden: pd.DataFrame, fecha_ejecucion: datetime
) -> list[str]:
    """Agrega al historial la foto de reorden de esta ejecución.

    Args:
        cursor: Cursor dentro de la transacción.
        reorden: fact_reorden de esta ejecución.
        fecha_ejecucion: Fecha y hora de esta ejecución.

    Returns:
        Columnas que se agregaron al historial, si las hubo.
    """
    cursor.execute(ddl_historial())
    nuevas = agregar_columnas_nuevas_historial(cursor)
    insertar(
        cursor,
        objeto_sql(ESQUEMA_DW, HISTORIAL),
        reorden,
        fijas={"Fecha ejecución": fecha_ejecucion},
    )
    return nuevas


def validar_conteos(cursor: pyodbc.Cursor, objetos: dict[str, pd.DataFrame]) -> None:
    """Comprueba que cada tabla o vista tenga las mismas filas que su origen.

    Args:
        cursor: Cursor dentro de la transacción.
        objetos: Diccionario {tabla o vista con esquema: datos de origen}.

    Raises:
        RuntimeError: Si algún conteo no coincide.
    """
    for objeto, datos in objetos.items():
        en_sql = cursor.execute(f"SELECT COUNT(*) FROM {objeto}").fetchval()
        if en_sql != len(datos):
            raise RuntimeError(f"{objeto}: {en_sql} filas en SQL vs {len(datos)} en el origen")


def validar_columnas(cursor: pyodbc.Cursor) -> None:
    """Comprueba que las tablas de dw y las vistas de rpt tengan las columnas de esquema.py.

    Args:
        cursor: Cursor dentro de la transacción.

    Raises:
        RuntimeError: Si alguna tabla o vista no coincide.
    """
    diferencias = diferencias_columnas(cursor)
    if diferencias:
        detalle = "; ".join(texto for textos in diferencias.values() for texto in textos)
        raise RuntimeError(f"Columnas distintas de esquema.py tras la carga: {detalle}")
