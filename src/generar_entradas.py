"""Genera un historial simulado de entradas de mercancías estilo SAP MB51.

Por cada pedido de compra ya cerrado del último año guarda la fecha prometida y la
fecha real de llegada. Cada proveedor tiene un nivel de cumplimiento distinto,
definido en config.CUMPLIMIENTO_PROVEEDOR, y la semilla fija hace que siempre salga
igual. Con este historial se mide el cumplimiento de cada proveedor.

Todo es simulado: DataCo no trae compras ni proveedores.

Salida en la carpeta de salidas:
    MB51_entradas_mercancia.csv: una fila por entrada de mercancía (movimiento 101).

Requiere haber corrido antes generar_inventario.py.

Uso:
    python src/generar_entradas.py [--carpeta CARPETA] [--semilla N]
"""

import argparse
import logging
from pathlib import Path

import numpy as np
import pandas as pd

from analisis.lectura import cargar_maestro
from analisis.reglas_reorden import cumplimiento_por_proveedor
from config import (
    ALMACEN_PRINCIPAL,
    ARCHIVO_MB51,
    CARPETA_SALIDAS,
    CENTRO,
    CUMPLIMIENTO_PROVEEDOR,
    DIAS_HISTORIAL_ENTRADAS,
    FECHA_CORTE,
    PRIMER_DOCUMENTO_MATERIAL,
    PRIMER_PEDIDO_HISTORICO,
    SEMILLA,
    configurar_logging,
)

log = logging.getLogger("generar_entradas")

PEDIDOS_POR_MATERIAL = (8, 13)  # rango de pedidos cerrados por material en el año
LOTES_POR_PEDIDO = (1, 3)
DIAS_ANTICIPO_MAXIMO = 2  # una entrega a tiempo puede llegar hasta 2 días antes
DIAS_RETRASO_MAXIMO = 14
# La última entrega prometida queda al menos 15 días antes del corte, así ninguna
# llegada real cae después de la fecha de corte.
DIAS_MARGEN_CORTE = DIAS_RETRASO_MAXIMO + 1
CLASE_MOVIMIENTO_ENTRADA = "101"  # entrada de mercancías por pedido en SAP
# Desplaza la semilla para que las entradas no reutilicen los números aleatorios
# del maestro (semilla) ni del ME2N (semilla + 1).
DESPLAZAMIENTO_SEMILLA = 2


def simular_diferencia(
    probabilidad_a_tiempo: float, retraso_medio: int, rng: np.random.Generator
) -> int:
    """Simula cuántos días después de la fecha prometida llegó una entrega.

    A tiempo: entre 0 y 2 días antes. Tarde: al menos 1 día, con media en el retraso
    medio del proveedor (distribución de Poisson) y un tope de 14 días.

    Args:
        probabilidad_a_tiempo: Probabilidad de que el proveedor entregue a tiempo.
        retraso_medio: Retraso medio en días cuando llega tarde.
        rng: Generador aleatorio.

    Returns:
        Días de diferencia: negativo o cero si llegó a tiempo, positivo si tarde.
    """
    if rng.random() < probabilidad_a_tiempo:
        return -int(rng.integers(0, DIAS_ANTICIPO_MAXIMO + 1))
    return int(min(1 + rng.poisson(retraso_medio - 1), DIAS_RETRASO_MAXIMO))


def simular_entradas_material(material: pd.Series, rng: np.random.Generator) -> list[dict]:
    """Simula los pedidos cerrados de un material y la llegada real de cada uno.

    Args:
        material: Registro del maestro.
        rng: Generador aleatorio.

    Returns:
        Lista de entradas, sin numerar.
    """
    corte = pd.Timestamp(FECHA_CORTE)
    probabilidad_a_tiempo, retraso_medio = CUMPLIMIENTO_PROVEEDOR[material["Proveedor"]]
    lead_time = int(material["Plazo entrega (días)"])
    cantidad_pedidos = int(rng.integers(PEDIDOS_POR_MATERIAL[0], PEDIDOS_POR_MATERIAL[1] + 1))
    entradas = []
    for _ in range(cantidad_pedidos):
        dias_antes_corte = int(rng.integers(DIAS_MARGEN_CORTE, DIAS_HISTORIAL_ENTRADAS + 1))
        fecha_prometida = corte - pd.Timedelta(days=dias_antes_corte)
        diferencia = simular_diferencia(probabilidad_a_tiempo, retraso_medio, rng)
        cantidad = int(
            material["Lote mínimo"] * rng.integers(LOTES_POR_PEDIDO[0], LOTES_POR_PEDIDO[1] + 1)
        )
        entradas.append(
            {
                "Material": material["Material"],
                "Texto breve": material["Texto breve de material"],
                "Centro": CENTRO,
                "Almacén": ALMACEN_PRINCIPAL,
                "Cantidad": cantidad,
                "UMB": material["UMB"],
                "Proveedor": material["Proveedor"],
                "Nombre proveedor": material["Nombre proveedor"],
                "Fecha pedido": (fecha_prometida - pd.Timedelta(days=lead_time)).date(),
                "Fecha prometida": fecha_prometida.date(),
                "Fecha entrada": (fecha_prometida + pd.Timedelta(days=diferencia)).date(),
                "Días de diferencia": diferencia,
                "Días de retraso": max(diferencia, 0),
                "A tiempo": int(diferencia <= 0),
            }
        )
    return entradas


def numerar_entradas(entradas: pd.DataFrame) -> pd.DataFrame:
    """Asigna números de pedido (por fecha de pedido) y de documento material (por llegada).

    Así los números crecen con el tiempo, como en SAP.

    Args:
        entradas: Entradas sin numerar.

    Returns:
        Entradas con "Documento material", "Clase movimiento" y "Pedido", ordenadas por llegada.
    """
    entradas = entradas.sort_values(["Fecha pedido", "Material"], kind="stable").reset_index(
        drop=True
    )
    entradas["Pedido"] = (PRIMER_PEDIDO_HISTORICO + entradas.index).astype(str)
    entradas = entradas.sort_values(["Fecha entrada", "Pedido"], kind="stable").reset_index(
        drop=True
    )
    entradas.insert(
        0, "Documento material", (PRIMER_DOCUMENTO_MATERIAL + entradas.index).astype(str)
    )
    entradas.insert(1, "Clase movimiento", CLASE_MOVIMIENTO_ENTRADA)
    entradas.insert(2, "Pedido", entradas.pop("Pedido"))
    return entradas


def construir_mb51(maestro: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Construye el historial de entradas de mercancías de todos los materiales.

    Args:
        maestro: Maestro de materiales.
        rng: Generador aleatorio.

    Returns:
        Una fila por entrada de mercancía.
    """
    entradas = []
    for _, material in maestro.iterrows():
        entradas += simular_entradas_material(material, rng)
    return numerar_entradas(pd.DataFrame(entradas))


def registrar_cumplimiento(cumplimiento: pd.DataFrame) -> None:
    """Escribe en el log el cumplimiento de cada proveedor.

    Args:
        cumplimiento: Resultado de cumplimiento_por_proveedor.
    """
    for fila in cumplimiento.itertuples(index=False):
        log.info(
            "%-32s %4d entregas  %5.1f%% a tiempo  %.2f días de retraso promedio",
            fila[1],
            fila[2],
            fila[3] * 100,
            fila[4],
        )


def main() -> None:
    """Genera y guarda el historial MB51 y registra el cumplimiento por proveedor."""
    configurar_logging()
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--carpeta", type=Path, default=CARPETA_SALIDAS)
    parser.add_argument("--semilla", type=int, default=SEMILLA)
    args = parser.parse_args()

    maestro = cargar_maestro(args.carpeta)
    faltan = set(maestro["Proveedor"]) - set(CUMPLIMIENTO_PROVEEDOR)
    if faltan:
        raise ValueError(f"Proveedores sin nivel de cumplimiento en config: {sorted(faltan)}")

    rng = np.random.default_rng(args.semilla + DESPLAZAMIENTO_SEMILLA)
    entradas = construir_mb51(maestro, rng)
    entradas.to_csv(args.carpeta / ARCHIVO_MB51, index=False, encoding="utf-8-sig")

    log.info(
        "Entradas MB51: %d entre %s y %s",
        len(entradas),
        entradas["Fecha entrada"].min(),
        entradas["Fecha entrada"].max(),
    )
    registrar_cumplimiento(cumplimiento_por_proveedor(entradas))
    log.info("Archivo guardado en: %s", args.carpeta / ARCHIVO_MB51)


if __name__ == "__main__":
    main()
