"""Huellas de carga: detectan si el origen de una tabla cambió desde la última carga.

Recargar raw.dataco (180,519 filas) y el modelo de dw es lo más lento del pipeline. Si
el origen y la definición de las tablas no cambiaron, la base ya tiene exactamente esos
datos y se puede saltar la recarga sin cambiar ningún resultado.

La huella es un SHA-256 del contenido de los archivos de origen más el código o DDL
que define cada tabla, así un cambio en los datos o en la estructura obliga a recargar.
Se guarda como propiedad extendida de la tabla: si alguien borra o recrea la tabla, la
propiedad desaparece con ella y la siguiente ejecución recarga todo.

La huella no basta si otro proceso (por ejemplo una copia vieja del proyecto) cambió
las tablas o vistas sin tocar la propiedad. Por eso, además, se comparan las columnas
de cada tabla de dw y cada vista de rpt con esquema.py, y las que no coinciden se
recargan aunque sus datos no hayan cambiado.
"""

import hashlib
import inspect
from dataclasses import dataclass, field
from pathlib import Path

import pyodbc

from basedatos import carga, estructura
from basedatos.conexion import objeto_sql
from esquema import ESQUEMA, ESQUEMA_DW, ESQUEMA_RAW

PROPIEDAD_HUELLA = "huella_carga"
TABLA_HUELLA_MODELO = "fact_pedidos"  # la huella del modelo completo vive en esta tabla
TAMANO_BLOQUE = 1 << 20


@dataclass
class PlanCarga:
    """Qué hay que recargar en esta ejecución y con qué huellas."""

    recargar_raw: bool
    recargar_modelo: bool
    huella_raw: str
    huella_modelo: str
    # Tablas de dw cuyas columnas (o las de su vista) no coinciden con esquema.py:
    # {tabla: qué no coincide}. Se recargan aunque la huella diga que no cambiaron.
    desfasadas: dict[str, list[str]] = field(default_factory=dict)


def huella(archivos: list[Path], definiciones: list[str]) -> str:
    """Calcula un SHA-256 del contenido de los archivos y de los textos que definen las tablas.

    Args:
        archivos: Archivos de origen.
        definiciones: Código o DDL que, si cambia, obliga a recargar.

    Returns:
        Huella en hexadecimal.
    """
    sha = hashlib.sha256()
    for ruta in archivos:
        sha.update(ruta.name.encode("utf-8"))
        with open(ruta, "rb") as archivo:
            for bloque in iter(lambda: archivo.read(TAMANO_BLOQUE), b""):
                sha.update(bloque)
    for texto in definiciones:
        sha.update(texto.encode("utf-8"))
    return sha.hexdigest()


def huella_raw(ruta_dataco: Path) -> str:
    """Huella de raw.dataco: el CSV de DataCo y el código que arma y carga la tabla.

    Args:
        ruta_dataco: Ruta del CSV de DataCo.

    Returns:
        Huella en hexadecimal.
    """
    definiciones = [
        inspect.getsource(funcion)
        for funcion in (estructura.ddl_raw, estructura.tipo_sql_raw, carga.convertir_filas)
    ]
    definiciones.append(",".join(estructura.RAW_COLUMNAS_EXCLUIDAS))
    return huella([ruta_dataco], definiciones)


def huella_modelo(carpeta_tablas: Path) -> str:
    """Huella del modelo de dw: los CSV del modelo y el DDL de cada tabla.

    Args:
        carpeta_tablas: Carpeta con los CSV de preparar_tablas.py.

    Returns:
        Huella en hexadecimal.
    """
    archivos = [carpeta_tablas / f"{tabla}.csv" for tabla in ESQUEMA]
    definiciones = [estructura.ddl_tabla(tabla) for tabla in ESQUEMA]
    definiciones.append(inspect.getsource(carga.convertir_filas))
    return huella(archivos, definiciones)


def leer_huella(cursor: pyodbc.Cursor, esquema: str, tabla: str) -> str | None:
    """Lee la huella guardada en una tabla.

    Args:
        cursor: Cursor abierto.
        esquema: Esquema de la tabla.
        tabla: Nombre de la tabla.

    Returns:
        La huella, o None si la tabla no existe o no tiene huella.
    """
    fila = cursor.execute(
        "SELECT CAST(value AS NVARCHAR(400)) FROM sys.extended_properties "
        "WHERE class = 1 AND minor_id = 0 AND major_id = OBJECT_ID(?, N'U') AND name = ?",
        f"{esquema}.{tabla}",
        PROPIEDAD_HUELLA,
    ).fetchone()
    return fila[0] if fila else None


def guardar_huella(cursor: pyodbc.Cursor, esquema: str, tabla: str, valor: str) -> None:
    """Guarda o actualiza la huella de una tabla como propiedad extendida.

    Args:
        cursor: Cursor dentro de la transacción.
        esquema: Esquema de la tabla.
        tabla: Nombre de la tabla.
        valor: Huella a guardar.
    """
    procedimiento = (
        "sys.sp_updateextendedproperty"
        if leer_huella(cursor, esquema, tabla) is not None
        else "sys.sp_addextendedproperty"
    )
    cursor.execute(
        f"EXEC {procedimiento} @name = ?, @value = ?, @level0type = N'SCHEMA', "
        "@level0name = ?, @level1type = N'TABLE', @level1name = ?",
        PROPIEDAD_HUELLA,
        valor,
        esquema,
        tabla,
    )


def raw_vigente(cursor: pyodbc.Cursor, huella_actual: str) -> bool:
    """Indica si raw.dataco ya tiene los datos de este CSV, con todas sus filas.

    La huella guardada incluye el número de filas: si alguien borró filas a mano, no
    coincide con la tabla y se recarga.

    Args:
        cursor: Cursor abierto.
        huella_actual: Huella del CSV actual.

    Returns:
        True si no hace falta recargar raw.dataco.
    """
    guardada = leer_huella(cursor, ESQUEMA_RAW, estructura.RAW)
    if guardada is None or "|" not in guardada:
        return False
    huella_guardada, filas = guardada.split("|")
    if huella_guardada != huella_actual:
        return False
    en_sql = cursor.execute(
        f"SELECT COUNT(*) FROM {objeto_sql(ESQUEMA_RAW, estructura.RAW)}"
    ).fetchval()
    return en_sql == int(filas)


def modelo_vigente(cursor: pyodbc.Cursor, huella_actual: str) -> bool:
    """Indica si las tablas de dw ya tienen los datos de estos CSV.

    Args:
        cursor: Cursor abierto.
        huella_actual: Huella de los CSV y del DDL actuales.

    Returns:
        True si no hace falta recargar el modelo.
    """
    if any(not estructura.existe_tabla(cursor, ESQUEMA_DW, tabla) for tabla in ESQUEMA):
        return False
    return leer_huella(cursor, ESQUEMA_DW, TABLA_HUELLA_MODELO) == huella_actual


def planear_carga(
    cursor: pyodbc.Cursor, ruta_dataco: Path, carpeta_tablas: Path, recargar_todo: bool
) -> PlanCarga:
    """Decide qué recargar comparando las huellas actuales con las guardadas.

    Args:
        cursor: Cursor abierto.
        ruta_dataco: Ruta del CSV de DataCo.
        carpeta_tablas: Carpeta con los CSV del modelo.
        recargar_todo: True para recargar todo sin comparar huellas.

    Returns:
        Plan de carga.
    """
    actual_raw = huella_raw(ruta_dataco)
    actual_modelo = huella_modelo(carpeta_tablas)
    recargar_modelo = recargar_todo or not modelo_vigente(cursor, actual_modelo)
    return PlanCarga(
        recargar_raw=recargar_todo or not raw_vigente(cursor, actual_raw),
        recargar_modelo=recargar_modelo,
        huella_raw=actual_raw,
        huella_modelo=actual_modelo,
        # Si el modelo completo se recarga, no hace falta ver tabla por tabla.
        desfasadas={} if recargar_modelo else estructura.diferencias_columnas(cursor),
    )
