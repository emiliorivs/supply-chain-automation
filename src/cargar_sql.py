"""Carga en SQL Server la capa raw, el modelo estrella, el historial y las vistas de reporte.

La base SupplyChain (autenticación de Windows) se organiza en tres esquemas:
    raw: datos tal como llegan. raw.dataco es DataCo completo y sin filtrar, salvo
        correo y contraseña del cliente. Se recarga en cada ejecución.
    dw: el modelo estrella limpio (esquema.ESQUEMA), con llaves primarias y foráneas,
        que se reemplaza en cada ejecución, y dw.historial_reorden, que nunca se borra:
        cada ejecución agrega su foto con la fecha.
    rpt: vistas con las columnas que usa el tablero y nombres claros. Power BI lee de
        aquí y no de las tablas.

La carga es incremental: raw.dataco y el modelo de dw solo se recargan si su origen
cambió (basedatos.huellas). Aun sin cambios, si las columnas de una tabla de dw o de su
vista en rpt no coinciden con esquema.py, esa tabla se recarga. Antes del commit se
comprueban las filas y las columnas de todas las tablas y vistas.

Todo ocurre en una sola transacción: si algo falla, SQL Server deshace los cambios y
queda la carga anterior completa. Las piezas viven en el paquete basedatos:
    basedatos.conexion: conexión    basedatos.estructura: DDL, esquemas y migración
    basedatos.carga: inserciones, historial, vistas y conteos

Requiere pyodbc y el ODBC Driver 17 o 18 for SQL Server.

Uso:
    python src/cargar_sql.py [--servidor SERVIDOR] [--base BASE] [--datos CARPETA] [--dataco CSV]
"""

import argparse
import logging
import sys
import time
from datetime import datetime
from pathlib import Path

import pandas as pd
import pyodbc

from basedatos.carga import (
    agregar_historial,
    cargar_raw,
    con_dependientes,
    crear_vistas,
    recrear_modelo,
    validar_columnas,
    validar_conteos,
)
from basedatos.conexion import conectar, crear_base_si_no_existe, objeto_sql
from basedatos.estructura import (
    HISTORIAL,
    RAW,
    RAW_COLUMNAS_EXCLUIDAS,
    crear_esquemas,
    migrar_desde_dbo,
)
from basedatos.huellas import TABLA_HUELLA_MODELO, PlanCarga, guardar_huella, planear_carga
from config import (
    BASE_DATOS,
    CARPETA_TABLAS,
    RUTA_DATACO,
    SERVIDOR_SQL,
    configurar_logging,
    cronometro,
)
from dataco import leer_dataco
from esquema import ESQUEMA, ESQUEMA_DW, ESQUEMA_RAW, ESQUEMA_RPT, VISTAS_SQL, revisar_llaves

log = logging.getLogger("cargar_sql")


def leer_tabla(carpeta: Path, tabla: str) -> pd.DataFrame:
    """Lee un CSV del modelo respetando el esquema.

    Los textos quedan como texto (el material 40001360 no se vuelve número) y las
    fechas como fechas.

    Args:
        carpeta: Carpeta con los CSV de preparar_tablas.py.
        tabla: Nombre de la tabla.

    Returns:
        Tabla con las columnas del esquema, en su orden.

    Raises:
        SystemExit: Si el CSV no existe.
    """
    columnas = ESQUEMA[tabla]
    fechas = [columna for columna, tipo in columnas.items() if tipo == "fecha"]
    textos = {columna: str for columna, tipo in columnas.items() if tipo == "texto"}
    ruta = carpeta / f"{tabla}.csv"
    if not ruta.exists():
        raise SystemExit(f"No existe {ruta}. Corre preparar_tablas.py primero.")
    datos = pd.read_csv(
        ruta, dtype=textos, parse_dates=fechas, keep_default_na=False, na_values=[""]
    )
    for columna in fechas:
        datos[columna] = datos[columna].dt.date
    return datos[list(columnas)]


def leer_raw(ruta: Path) -> pd.DataFrame:
    """Lee DataCo completo: todas las filas y columnas salvo las excluidas, sin limpiar.

    Args:
        ruta: Ruta del CSV de DataCo.

    Returns:
        DataCo tal como viene.

    Raises:
        SystemExit: Si el CSV no existe.
    """
    if not ruta.exists():
        raise SystemExit(f"No existe {ruta}.")
    return leer_dataco(ruta=ruta).drop(columns=RAW_COLUMNAS_EXCLUIDAS)


def recargar_si_cambio(
    cursor: pyodbc.Cursor, plan: PlanCarga, raw: pd.DataFrame | None, tablas: dict
) -> None:
    """Recarga raw.dataco y el modelo de dw si su origen cambió, y guarda la huella.

    Si el origen del modelo no cambió pero hay tablas desfasadas de esquema.py, solo se
    recargan esas (y los hechos que dependen de ellas).

    Args:
        cursor: Cursor dentro de la transacción.
        plan: Qué recargar y con qué huellas.
        raw: DataCo tal como viene; None si raw.dataco no se recarga.
        tablas: Tablas del modelo estrella.
    """
    if plan.recargar_raw:
        with cronometro(log, "SQL: cargar raw.dataco"):
            cargar_raw(cursor, raw)
            guardar_huella(cursor, ESQUEMA_RAW, RAW, f"{plan.huella_raw}|{len(raw)}")
    else:
        log.info("raw.dataco sin cambios desde la última carga: no se recarga")
    if plan.recargar_modelo:
        with cronometro(log, "SQL: cargar modelo estrella dw"):
            recrear_modelo(cursor, tablas)
            guardar_huella(cursor, ESQUEMA_DW, TABLA_HUELLA_MODELO, plan.huella_modelo)
    elif plan.desfasadas:
        for tabla, diferencias in plan.desfasadas.items():
            log.warning(
                "%s no coincide con esquema.py (%s): se recarga", tabla, " | ".join(diferencias)
            )
        elegidas = con_dependientes(set(plan.desfasadas))
        with cronometro(log, f"SQL: recargar {', '.join(sorted(elegidas))}"):
            recrear_modelo(cursor, tablas, solo=elegidas)
            guardar_huella(cursor, ESQUEMA_DW, TABLA_HUELLA_MODELO, plan.huella_modelo)
    else:
        log.info("Modelo de dw sin cambios desde la última carga: no se recarga")


def objetos_a_validar(
    raw: pd.DataFrame | None, tablas: dict[str, pd.DataFrame]
) -> dict[str, pd.DataFrame]:
    """Tablas y vistas cuyo número de filas debe coincidir con su origen.

    raw.dataco solo se cuenta si se recargó; si no, su conteo ya se comprobó contra la
    huella al planear la carga.

    Args:
        raw: DataCo tal como viene; None si raw.dataco no se recargó.
        tablas: Tablas del modelo estrella.

    Returns:
        Diccionario {tabla o vista con esquema: datos de origen}.
    """
    objetos = {objeto_sql(ESQUEMA_DW, tabla): datos for tabla, datos in tablas.items()}
    if raw is not None:
        objetos[objeto_sql(ESQUEMA_RAW, RAW)] = raw
    objetos |= {
        objeto_sql(ESQUEMA_RPT, vista): tablas[tabla] for tabla, (vista, _) in VISTAS_SQL.items()
    }
    return objetos


def cargar_todo(
    conexion: pyodbc.Connection,
    plan: PlanCarga,
    raw: pd.DataFrame | None,
    tablas: dict[str, pd.DataFrame],
    fecha_ejecucion: datetime,
) -> tuple[list[str], list[str]]:
    """Ejecuta toda la carga en una transacción: o se aplica completa o no se aplica.

    El historial y las vistas se actualizan siempre; los conteos y las columnas se
    validan siempre.

    Args:
        conexion: Conexión con autocommit apagado.
        plan: Qué recargar y con qué huellas.
        raw: DataCo tal como viene; None si raw.dataco no se recarga.
        tablas: Tablas del modelo estrella.
        fecha_ejecucion: Fecha y hora de esta ejecución.

    Returns:
        Tupla (acciones de migración desde dbo, columnas agregadas al historial).

    Raises:
        SystemExit: Si SQL Server rechaza una llave, con el mensaje de qué no cuadra.
    """
    cursor = conexion.cursor()
    try:
        crear_esquemas(cursor)
        migracion = migrar_desde_dbo(cursor)
        recargar_si_cambio(cursor, plan, raw, tablas)
        with cronometro(log, "SQL: historial y vistas"):
            nuevas = agregar_historial(cursor, tablas["fact_reorden"], fecha_ejecucion)
            crear_vistas(cursor)
        with cronometro(log, "SQL: validar conteos, columnas y commit"):
            validar_conteos(cursor, objetos_a_validar(raw, tablas))
            validar_columnas(cursor)
            conexion.commit()
    except pyodbc.IntegrityError as error:
        conexion.rollback()
        raise SystemExit(
            f"SQL Server rechazó la carga porque una llave no cuadra; no se cambió nada.\n"
            f"Detalle: {error.args[-1]}"
        ) from error
    except Exception:
        conexion.rollback()
        raise
    return migracion, nuevas


def registrar_resumen(conexion: pyodbc.Connection, tablas: dict[str, pd.DataFrame]) -> None:
    """Escribe en el log las filas en la base, el historial, las llaves y las vistas.

    Args:
        conexion: Conexión a la base.
        tablas: Tablas del modelo estrella.
    """
    historial = objeto_sql(ESQUEMA_DW, HISTORIAL)
    ejecuciones, filas_historial = conexion.execute(
        f"SELECT COUNT(DISTINCT [Fecha ejecución]), COUNT(*) FROM {historial}"
    ).fetchone()
    filas_raw, columnas_raw = conexion.execute(
        f"SELECT (SELECT COUNT(*) FROM {objeto_sql(ESQUEMA_RAW, RAW)}), "
        "(SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA = ? "
        "AND TABLE_NAME = ?)",
        ESQUEMA_RAW,
        RAW,
    ).fetchone()
    log.info(
        "%-30s %8s filas, %d columnas (sin %s)",
        f"{ESQUEMA_RAW}.{RAW}",
        f"{filas_raw:,}",
        columnas_raw,
        ", ".join(RAW_COLUMNAS_EXCLUIDAS),
    )
    for tabla, datos in tablas.items():
        log.info("%-30s %8s filas", f"{ESQUEMA_DW}.{tabla}", f"{len(datos):,}")
    log.info(
        "%-30s %8s filas agregadas (%d ejecuciones, %s filas en total)",
        f"{ESQUEMA_DW}.{HISTORIAL}",
        f"{len(tablas['fact_reorden']):,}",
        ejecuciones,
        f"{filas_historial:,}",
    )
    llaves_primarias, llaves_foraneas, vistas = conexion.execute(
        "SELECT (SELECT COUNT(*) FROM sys.key_constraints WHERE type = 'PK'), "
        "(SELECT COUNT(*) FROM sys.foreign_keys), "
        "(SELECT COUNT(*) FROM sys.views WHERE SCHEMA_NAME(schema_id) = ?)",
        ESQUEMA_RPT,
    ).fetchone()
    log.info(
        "Llaves primarias: %d | llaves foráneas: %d | vistas en %s: %d",
        llaves_primarias,
        llaves_foraneas,
        ESQUEMA_RPT,
        vistas,
    )


def main() -> None:
    """Carga raw, modelo estrella, historial y vistas en SQL Server."""
    configurar_logging()
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--servidor", default=SERVIDOR_SQL)
    parser.add_argument("--base", default=BASE_DATOS)
    parser.add_argument("--datos", type=Path, default=CARPETA_TABLAS)
    parser.add_argument("--dataco", type=Path, default=RUTA_DATACO)
    parser.add_argument(
        "--recargar-todo",
        action="store_true",
        help="Recarga raw.dataco y el modelo aunque su origen no haya cambiado",
    )
    args = parser.parse_args()

    with cronometro(log, "leer CSV del modelo"):
        tablas = {tabla: leer_tabla(args.datos, tabla) for tabla in ESQUEMA}
    with cronometro(log, "revisar llaves"):
        problemas = revisar_llaves(tablas)
    if problemas:
        for problema in problemas:
            log.error(problema)
        log.error("Las llaves no cuadran: no se cargó nada en SQL Server.")
        sys.exit(1)

    crear_base_si_no_existe(args.servidor, args.base)
    fecha_ejecucion = datetime.now().replace(microsecond=0)
    inicio = time.perf_counter()

    with conectar(args.servidor, args.base) as conexion:
        with cronometro(log, "calcular huellas y planear la carga"):
            plan = planear_carga(conexion.cursor(), args.dataco, args.datos, args.recargar_todo)
        # Leer DataCo completo es lo más lento: solo se hace si raw.dataco se recarga.
        raw = leer_raw(args.dataco) if plan.recargar_raw else None
        migracion, nuevas = cargar_todo(conexion, plan, raw, tablas, fecha_ejecucion)
        registrar_resumen(conexion, tablas)

    for accion in migracion:
        log.warning("Migración desde dbo: %s", accion)
    if nuevas:
        log.warning("Columnas nuevas agregadas al historial: %s", ", ".join(nuevas))
    log.info(
        "Carga en %s/%s terminada en %.1f s (ejecución %s)",
        args.servidor,
        args.base,
        time.perf_counter() - inicio,
        f"{fecha_ejecucion:%Y-%m-%d %H:%M:%S}",
    )


if __name__ == "__main__":
    main()
