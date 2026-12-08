"""Estructura de la base: DDL de tablas y vistas, esquemas raw/dw/rpt y migración desde dbo."""

import pandas as pd
import pyodbc

from basedatos.conexion import nombre_sql, objeto_sql
from esquema import (
    DIMENSIONES,
    ESQUEMA,
    ESQUEMA_DW,
    ESQUEMA_RAW,
    ESQUEMA_RPT,
    HECHOS,
    LLAVES,
    RELACIONES,
    VISTAS_SQL,
    nombre_en_vista,
)

TIPOS_SQL = {
    "texto": "NVARCHAR(200)",
    "id": "INT",
    "entero": "INT",
    "decimal": "DECIMAL(18, 4)",  # exacto: no acumula errores de redondeo al sumar dinero
    "fecha": "DATE",
}


HISTORIAL = "historial_reorden"


RAW = "dataco"


# Nombre que tenía la tabla raw cuando todo vivía en dbo.
RAW_ANTERIOR = "raw_dataco"


# Datos personales que no se usan en ningún análisis: no tienen por qué vivir en la base.
RAW_COLUMNAS_EXCLUIDAS = ["Customer Email", "Customer Password"]


RAW_LLAVE = "Order Item Id"


# DDL
def ddl_tabla(tabla: str) -> str:
    """Genera el CREATE TABLE de una tabla de dw, con llave primaria y foráneas.

    Args:
        tabla: Nombre de la tabla del esquema.

    Returns:
        Sentencia CREATE TABLE.
    """
    llave = LLAVES[tabla]
    lineas = [
        f"    {nombre_sql(columna)} {TIPOS_SQL[tipo]} {'NOT NULL' if columna in llave else 'NULL'}"
        for columna, tipo in ESQUEMA[tabla].items()
    ]
    lineas.append(
        f"    CONSTRAINT {nombre_sql('PK_' + tabla)} PRIMARY KEY "
        f"({', '.join(nombre_sql(columna) for columna in llave)})"
    )
    for hecho, columna, dimension, columna_dimension in RELACIONES:
        if hecho == tabla:
            lineas.append(
                f"    CONSTRAINT {nombre_sql(f'FK_{hecho}_{dimension}')} FOREIGN KEY "
                f"({nombre_sql(columna)}) REFERENCES {objeto_sql(ESQUEMA_DW, dimension)} "
                f"({nombre_sql(columna_dimension)})"
            )
    return f"CREATE TABLE {objeto_sql(ESQUEMA_DW, tabla)} (\n" + ",\n".join(lineas) + "\n)"


def tipo_sql_raw(columna: pd.Series) -> str:
    """Deduce el tipo SQL de una columna de DataCo a partir de sus datos.

    Enteros -> INT, decimales -> FLOAT (igual que el CSV, sin redondear) y texto ->
    NVARCHAR con el largo máximo real redondeado hacia arriba a múltiplos de 50. Las
    fechas quedan como texto, tal como vienen.

    Args:
        columna: Columna de DataCo.

    Returns:
        Tipo SQL Server.
    """
    if pd.api.types.is_integer_dtype(columna):
        return "INT" if columna.abs().max() < 2**31 else "BIGINT"
    if pd.api.types.is_float_dtype(columna) and columna.notna().any():
        return "FLOAT"
    # Texto, o columna vacía (Product Description viene sin datos).
    largo = int(columna.dropna().astype(str).str.len().max()) if columna.notna().any() else 1
    return f"NVARCHAR({max(50, -(-largo // 50) * 50)})"


def ddl_raw(raw: pd.DataFrame) -> str:
    """Genera el CREATE TABLE de raw.dataco con tipos deducidos de los datos.

    Args:
        raw: DataCo tal como viene.

    Returns:
        Sentencia CREATE TABLE.
    """
    lineas = [
        f"    {nombre_sql(columna)} {tipo_sql_raw(raw[columna])} "
        f"{'NOT NULL' if columna == RAW_LLAVE else 'NULL'}"
        for columna in raw.columns
    ]
    lineas.append(
        f"    CONSTRAINT {nombre_sql(f'PK_{ESQUEMA_RAW}_{RAW}')} PRIMARY KEY "
        f"({nombre_sql(RAW_LLAVE)})"
    )
    return f"CREATE TABLE {objeto_sql(ESQUEMA_RAW, RAW)} (\n" + ",\n".join(lineas) + "\n)"


def ddl_historial() -> str:
    """Genera el CREATE TABLE del historial, solo si todavía no existe.

    Sin llaves foráneas a propósito: las dimensiones se recrean en cada ejecución y
    el historial debe conservar materiales que algún día salgan del maestro.

    Returns:
        Bloque T-SQL que crea la tabla y su índice por fecha si no existen.
    """
    columnas = ",\n".join(
        f"    {nombre_sql(columna)} {TIPOS_SQL[tipo]} NULL"
        for columna, tipo in ESQUEMA["fact_reorden"].items()
    )
    historial = objeto_sql(ESQUEMA_DW, HISTORIAL)
    return (
        f"IF OBJECT_ID(N'{ESQUEMA_DW}.{HISTORIAL}', N'U') IS NULL\nBEGIN\n"
        f"CREATE TABLE {historial} (\n"
        f"    [ID] INT IDENTITY(1, 1) NOT NULL CONSTRAINT {nombre_sql('PK_' + HISTORIAL)} "
        "PRIMARY KEY,\n"
        f"    [Fecha ejecución] DATETIME2(0) NOT NULL,\n"
        f"{columnas}\n);\n"
        f"CREATE INDEX [IX_{HISTORIAL}_fecha] ON {historial} ([Fecha ejecución]);\n"
        "END"
    )


def ddl_vista(tabla: str) -> str:
    """Genera la vista de rpt de una tabla de dw: solo las columnas del tablero.

    Args:
        tabla: Tabla de dw que tiene vista.

    Returns:
        Sentencia CREATE OR ALTER VIEW.
    """
    vista, columnas = VISTAS_SQL[tabla]
    seleccion = ",\n".join(
        f"    {nombre_sql(columna)} AS {nombre_sql(nombre_en_vista(columna))}"
        for columna in columnas
    )
    return (
        f"CREATE OR ALTER VIEW {objeto_sql(ESQUEMA_RPT, vista)} AS\nSELECT\n{seleccion}\n"
        f"FROM {objeto_sql(ESQUEMA_DW, tabla)}"
    )


# Estructura de la base
def crear_esquemas(cursor: pyodbc.Cursor) -> None:
    """Crea los esquemas raw, dw y rpt si no existen.

    CREATE SCHEMA tiene que ser la única orden de su lote, por eso va dentro de EXEC.

    Args:
        cursor: Cursor dentro de la transacción.
    """
    for esquema in (ESQUEMA_RAW, ESQUEMA_DW, ESQUEMA_RPT):
        cursor.execute(
            f"IF SCHEMA_ID(N'{esquema}') IS NULL EXEC(N'CREATE SCHEMA {nombre_sql(esquema)}')"
        )


def existe_tabla(cursor: pyodbc.Cursor, esquema: str, tabla: str) -> bool:
    """Indica si existe una tabla.

    Args:
        cursor: Cursor abierto.
        esquema: Esquema de la tabla.
        tabla: Nombre de la tabla.

    Returns:
        True si existe.
    """
    return cursor.execute("SELECT OBJECT_ID(?, N'U')", f"{esquema}.{tabla}").fetchval() is not None


def columnas_en_sql(cursor: pyodbc.Cursor, esquema: str, objeto: str) -> list[str]:
    """Columnas de una tabla o vista tal como están en SQL Server, en su orden.

    Args:
        cursor: Cursor abierto.
        esquema: Esquema del objeto.
        objeto: Nombre de la tabla o vista.

    Returns:
        Nombres de las columnas; vacía si el objeto no existe.
    """
    return [
        fila[0]
        for fila in cursor.execute(
            "SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS "
            "WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ? ORDER BY ORDINAL_POSITION",
            esquema,
            objeto,
        )
    ]


def describir_diferencia(en_sql: list[str], esperadas: list[str]) -> str:
    """Explica en qué difieren las columnas de SQL Server de las de esquema.py.

    Args:
        en_sql: Columnas en SQL Server.
        esperadas: Columnas según esquema.py.

    Returns:
        Texto con las columnas que faltan, sobran o están en otro orden.
    """
    if not en_sql:
        return "no existe"
    partes = []
    faltan = [columna for columna in esperadas if columna not in en_sql]
    sobran = [columna for columna in en_sql if columna not in esperadas]
    if faltan:
        partes.append(f"faltan {faltan}")
    if sobran:
        partes.append(f"sobran {sobran}")
    return "; ".join(partes) or "columnas en otro orden"


def diferencias_columnas(cursor: pyodbc.Cursor) -> dict[str, list[str]]:
    """Compara las columnas de cada tabla de dw y cada vista de rpt con esquema.py.

    Una vista desfasada se atribuye a su tabla de dw, porque se arregla recargándola
    (y recreando la vista). El historial no se revisa: nunca se borra y sus columnas
    nuevas se agregan solas.

    Args:
        cursor: Cursor abierto.

    Returns:
        Diccionario {tabla de dw: descripciones de lo que no coincide}; vacío si todo
        coincide.
    """
    diferencias: dict[str, list[str]] = {}
    esperados = [(ESQUEMA_DW, tabla, tabla, list(ESQUEMA[tabla])) for tabla in ESQUEMA]
    esperados += [
        (ESQUEMA_RPT, vista, tabla, [nombre_en_vista(columna) for columna in columnas])
        for tabla, (vista, columnas) in VISTAS_SQL.items()
    ]
    for esquema, objeto, tabla, esperadas in esperados:
        en_sql = columnas_en_sql(cursor, esquema, objeto)
        if en_sql != esperadas:
            diferencias.setdefault(tabla, []).append(
                f"{esquema}.{objeto}: {describir_diferencia(en_sql, esperadas)}"
            )
    return diferencias


def migrar_desde_dbo(cursor: pyodbc.Cursor) -> list[str]:
    """Pasa las tablas que antes vivían en dbo a los esquemas nuevos.

    El historial se mueve con ALTER SCHEMA ... TRANSFER, que conserva filas, IDs e
    índice. Las demás tablas de dbo se borran, porque se vuelven a cargar en raw y dw.

    Args:
        cursor: Cursor dentro de la transacción.

    Returns:
        Descripción de lo que se movió o borró; vacía si dbo ya estaba limpio.

    Raises:
        RuntimeError: Si hay historial en dbo y en dw a la vez; no se borra nada a ciegas.
    """
    acciones = []
    if existe_tabla(cursor, "dbo", HISTORIAL):
        if existe_tabla(cursor, ESQUEMA_DW, HISTORIAL):
            raise RuntimeError(
                f"Existe {HISTORIAL} en dbo y en {ESQUEMA_DW}. Revisa cuál conservar antes de "
                "volver a correr; no se borró nada."
            )
        filas = cursor.execute(f"SELECT COUNT(*) FROM {objeto_sql('dbo', HISTORIAL)}").fetchval()
        cursor.execute(
            f"ALTER SCHEMA {nombre_sql(ESQUEMA_DW)} TRANSFER {objeto_sql('dbo', HISTORIAL)}"
        )
        acciones.append(f"{HISTORIAL} movido de dbo a {ESQUEMA_DW} con sus {filas:,} filas")
    for tabla in [*HECHOS, *DIMENSIONES, RAW_ANTERIOR]:
        if existe_tabla(cursor, "dbo", tabla):
            cursor.execute(f"DROP TABLE {objeto_sql('dbo', tabla)}")
            acciones.append(f"dbo.{tabla} borrada")
    return acciones
