"""Genera el maestro de materiales y el inventario simulados estilo SAP.

Salidas en la carpeta de salidas:
    maestro_materiales.csv: parámetros de planificación por material (proveedor,
        lead time, stock de seguridad, punto de reorden, clase ABC).
    MB52_stock_almacen.csv: foto del inventario por centro y almacén (transacción MB52).
    ME2N_pedidos_abiertos.csv: pedidos de compra abiertos (transacción ME2N).

Lo real sale de DataCo (productos, precios y demanda histórica); lo simulado son
proveedores, lead times, niveles de stock y pedidos abiertos. La semilla fija hace
que cada ejecución genere exactamente los mismos datos. Las piezas viven en el
paquete simulacion: maestro, mb52 y me2n.

Uso:
    python src/generar_inventario.py [--entrada CSV] [--salida CARPETA] [--semilla N]
"""

import argparse
import logging
from pathlib import Path

import numpy as np
import pandas as pd

from config import (
    ARCHIVO_MAESTRO,
    ARCHIVO_MB52,
    ARCHIVO_ME2N,
    CARPETA_SALIDAS,
    RUTA_DATACO,
    SEMILLA,
    configurar_logging,
    cronometro,
)
from simulacion.maestro import cargar_demanda_dataco, construir_maestro
from simulacion.mb52 import construir_mb52
from simulacion.me2n import construir_me2n

log = logging.getLogger("generar_inventario")


def guardar_csv(tabla: pd.DataFrame, ruta: Path) -> None:
    """Guarda en UTF-8 con BOM para que Excel muestre bien los acentos.

    Args:
        tabla: Datos a guardar.
        ruta: Ruta del archivo.
    """
    tabla.to_csv(ruta, index=False, encoding="utf-8-sig")


def registrar_resumen(maestro: pd.DataFrame, mb52: pd.DataFrame, me2n: pd.DataFrame) -> None:
    """Escribe en el log el tamaño y la situación del inventario generado.

    Args:
        maestro: Maestro de materiales.
        mb52: Inventario por almacén.
        me2n: Pedidos de compra abiertos.
    """
    stock_total = (
        mb52.groupby("Material")[["Libre utilización", "En control calidad", "Bloqueado"]]
        .sum()
        .sum(axis=1)
    )
    cruce = maestro.set_index("Material").join(stock_total.rename("stock"))
    log.info("Materiales en maestro: %d", len(maestro))
    log.info("Filas en MB52: %d", len(mb52))
    log.info("Valor inventario libre: %s USD", f"{mb52['Valor libre utiliz.'].sum():,.2f}")
    log.info("Bajo stock de seguridad: %d", (cruce["stock"] < cruce["Stock seguridad"]).sum())
    log.info("Bajo punto de reorden: %d", (cruce["stock"] < cruce["Punto de reorden"]).sum())
    log.info(
        "Pedidos abiertos ME2N: %d documentos, %d posiciones, %d materiales",
        me2n["Documento compras"].nunique(),
        len(me2n),
        me2n["Material"].nunique(),
    )


def main() -> None:
    """Genera y guarda maestro, MB52 y ME2N."""
    configurar_logging()
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--entrada", type=Path, default=RUTA_DATACO)
    parser.add_argument("--salida", type=Path, default=CARPETA_SALIDAS)
    parser.add_argument("--semilla", type=int, default=SEMILLA)
    args = parser.parse_args()

    rng = np.random.default_rng(args.semilla)
    with cronometro(log, "leer pedidos de DataCo"):
        pedidos = cargar_demanda_dataco(args.entrada)
    with cronometro(log, "maestro: demanda, ABC, SS y ROP"):
        maestro = construir_maestro(pedidos, rng)
    with cronometro(log, "simular MB52 y ME2N"):
        mb52 = construir_mb52(maestro, rng)
        me2n = construir_me2n(maestro, mb52, np.random.default_rng(args.semilla + 1))

    huerfanos = (set(mb52["Material"]) | set(me2n["Material"])) - set(maestro["Material"])
    if huerfanos:
        raise ValueError(f"Materiales sin maestro: {sorted(huerfanos)}")

    args.salida.mkdir(parents=True, exist_ok=True)
    with cronometro(log, "escribir CSV"):
        guardar_csv(maestro, args.salida / ARCHIVO_MAESTRO)
        guardar_csv(mb52, args.salida / ARCHIVO_MB52)
        guardar_csv(me2n, args.salida / ARCHIVO_ME2N)

    registrar_resumen(maestro, mb52, me2n)
    log.info("Archivos guardados en: %s", args.salida)


if __name__ == "__main__":
    main()
