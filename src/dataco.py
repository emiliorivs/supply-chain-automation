"""Lectura y reglas comunes de la fuente DataCo Smart Supply Chain.

Concentra lo que antes se repetía en varios scripts: la codificación del CSV, el
formato de sus fechas, qué pedidos se excluyen y cómo se arma el número de material.
"""

import json
import logging
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from config import (
    BASE_NUMERO_MATERIAL,
    CACHE_DATACO,
    CODIFICACION_DATACO,
    ESTADOS_ORDEN_EXCLUIDOS,
    FIRMA_CACHE_DATACO,
    FORMATO_FECHA_DATACO,
    RUTA_DATACO,
    cronometro,
)

log = logging.getLogger("dataco")


def leer_dataco(columnas: list[str] | None = None, ruta: Path = RUTA_DATACO) -> pd.DataFrame:
    """Lee DataCo tal como viene, desde la caché Parquet si el CSV no cambió.

    Varios scripts leen DataCo; leer el CSV de 90 MB cada vez cuesta segundos y la
    copia en Parquet da exactamente los mismos valores y tipos en una fracción del
    tiempo. Solo se usa la caché con el CSV oficial: otros archivos (por ejemplo, datos
    de prueba) se leen directo.

    Args:
        columnas: Columnas a leer; None lee todas.
        ruta: Ruta del CSV.

    Returns:
        DataFrame con una fila por línea de pedido, con las columnas en el orden del CSV.
    """
    descripcion = "todas las columnas" if columnas is None else f"{len(columnas)} columnas"
    if Path(ruta).resolve() != RUTA_DATACO.resolve():
        with cronometro(log, f"leer DataCo desde CSV ({descripcion})"):
            return pd.read_csv(ruta, encoding=CODIFICACION_DATACO, usecols=columnas)
    if not cache_vigente():
        with cronometro(log, "crear caché Parquet de DataCo"):
            crear_cache()
    with cronometro(log, f"leer DataCo desde caché ({descripcion})"):
        return leer_cache(columnas)


def firma_csv() -> dict[str, int]:
    """Tamaño y fecha de modificación del CSV: si cambian, la caché ya no sirve.

    Returns:
        Firma del archivo.
    """
    estado = RUTA_DATACO.stat()
    return {"bytes": estado.st_size, "modificado_ns": estado.st_mtime_ns}


def cache_vigente() -> bool:
    """Indica si la caché Parquet existe y corresponde al CSV actual.

    Returns:
        True si se puede usar la caché.
    """
    if not (CACHE_DATACO.exists() and FIRMA_CACHE_DATACO.exists()):
        return False
    return json.loads(FIRMA_CACHE_DATACO.read_text(encoding="utf-8")) == firma_csv()


def crear_cache() -> None:
    """Lee el CSV completo una vez y lo guarda en Parquet junto con su firma.

    Se escribe a un archivo temporal y se renombra al final: si el proceso se corta,
    nunca queda una caché a medias que parezca válida.
    """
    CACHE_DATACO.parent.mkdir(parents=True, exist_ok=True)
    datos = pd.read_csv(RUTA_DATACO, encoding=CODIFICACION_DATACO)
    temporal = CACHE_DATACO.with_suffix(".tmp")
    datos.to_parquet(temporal, index=False)
    temporal.replace(CACHE_DATACO)
    FIRMA_CACHE_DATACO.write_text(json.dumps(firma_csv()), encoding="utf-8")


def leer_cache(columnas: list[str] | None) -> pd.DataFrame:
    """Lee columnas de la caché en el mismo orden en que las devolvería read_csv.

    Args:
        columnas: Columnas a leer; None lee todas.

    Returns:
        DataFrame igual al que daría pd.read_csv con usecols.
    """
    if columnas is None:
        return pd.read_parquet(CACHE_DATACO)
    orden_archivo = pq.ParquetFile(CACHE_DATACO).schema_arrow.names
    faltan = sorted(set(columnas) - set(orden_archivo))
    if faltan:
        raise ValueError(f"Columnas que no existen en DataCo: {faltan}")
    return pd.read_parquet(CACHE_DATACO, columns=[c for c in orden_archivo if c in columnas])


def excluir_ordenes_invalidas(pedidos: pd.DataFrame, columna: str = "Order Status") -> pd.DataFrame:
    """Quita las órdenes canceladas o sospechosas de fraude.

    Args:
        pedidos: Líneas de pedido de DataCo.
        columna: Nombre de la columna con el estado de la orden.

    Returns:
        Copia de las líneas válidas.
    """
    return pedidos[~pedidos[columna].isin(ESTADOS_ORDEN_EXCLUIDOS)].copy()


def convertir_fecha(columna: pd.Series) -> pd.Series:
    """Convierte una columna de fecha de DataCo ("1/31/2018 22:56") a datetime.

    Args:
        columna: Texto con fecha y hora en el formato de DataCo.

    Returns:
        Serie de tipo datetime.
    """
    return pd.to_datetime(columna, format=FORMATO_FECHA_DATACO)


def numero_material(product_card_id: pd.Series) -> pd.Series:
    """Número de material SAP de 8 dígitos: 40000000 + Product Card Id.

    Args:
        product_card_id: ID de producto de DataCo.

    Returns:
        Número de material como texto (es un código, no una cantidad).
    """
    return (BASE_NUMERO_MATERIAL + product_card_id).astype(str)
