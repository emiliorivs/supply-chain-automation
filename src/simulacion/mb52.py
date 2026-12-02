"""Inventario simulado por centro y almacén con el formato de la transacción SAP MB52."""

import numpy as np
import pandas as pd

from config import (
    ALMACEN_PRINCIPAL,
    ALMACEN_SECUNDARIO,
    CENTRO,
    FECHA_CORTE,
    MEZCLA_ESCENARIOS,
    MONEDA,
)

# Reparto del stock simulado en almacenes y en estados de calidad.
PROBABILIDAD_ALMACEN_SECUNDARIO = 0.30


FRACCION_ALMACEN_PRINCIPAL = 0.7


PROBABILIDAD_CALIDAD, FRACCION_CALIDAD = 0.15, 0.05


PROBABILIDAD_BLOQUEADO, FRACCION_BLOQUEADO = 0.08, 0.03


def generar_stock_total(maestro: pd.DataFrame, rng: np.random.Generator) -> np.ndarray:
    """Genera el stock total por material con una mezcla controlada de escenarios.

    crítico: bajo el stock de seguridad · reorden: entre SS y ROP ·
    normal: entre ROP y ROP + 2 lotes · exceso: muy por encima de lo necesario.

    Args:
        maestro: Maestro de materiales.
        rng: Generador aleatorio.

    Returns:
        Arreglo de enteros con el stock total de cada material.
    """
    cantidad = len(maestro)
    stock_seguridad = maestro["Stock seguridad"].to_numpy()
    punto_reorden = maestro["Punto de reorden"].to_numpy()
    lote = maestro["Lote mínimo"].to_numpy()

    escenario = rng.choice(
        list(MEZCLA_ESCENARIOS), size=cantidad, p=list(MEZCLA_ESCENARIOS.values())
    )
    posicion_en_rango = rng.random(cantidad)
    stock = np.select(
        [escenario == "critico", escenario == "reorden", escenario == "normal"],
        [
            posicion_en_rango * stock_seguridad,
            stock_seguridad + posicion_en_rango * (punto_reorden - stock_seguridad),
            punto_reorden + posicion_en_rango * 2 * lote,
        ],
        default=punto_reorden + 2 * lote + posicion_en_rango * 6 * lote,
    )
    return np.floor(stock).astype(int)


def repartir_en_almacenes(total: int, rng: np.random.Generator) -> dict[str, int]:
    """Reparte el stock de un material entre el almacén principal y el secundario.

    Args:
        total: Stock total del material.
        rng: Generador aleatorio.

    Returns:
        Cantidad por almacén.
    """
    if rng.random() < PROBABILIDAD_ALMACEN_SECUNDARIO and total > 1:
        principal = int(total * FRACCION_ALMACEN_PRINCIPAL)
        return {ALMACEN_PRINCIPAL: principal, ALMACEN_SECUNDARIO: total - principal}
    return {ALMACEN_PRINCIPAL: int(total)}


def fila_mb52(material: pd.Series, almacen: str, cantidad: int, rng: np.random.Generator) -> dict:
    """Arma un renglón MB52: una parte pequeña del stock puede estar en calidad o bloqueada.

    Args:
        material: Registro del maestro.
        almacen: Código del almacén.
        cantidad: Stock del material en ese almacén.
        rng: Generador aleatorio.

    Returns:
        Renglón con las columnas de la transacción MB52.
    """
    calidad = int(cantidad * FRACCION_CALIDAD) if rng.random() < PROBABILIDAD_CALIDAD else 0
    bloqueado = int(cantidad * FRACCION_BLOQUEADO) if rng.random() < PROBABILIDAD_BLOQUEADO else 0
    libre = cantidad - calidad - bloqueado
    precio = material["Precio estándar"]
    return {
        "Material": material["Material"],
        "Texto breve de material": material["Texto breve de material"],
        "Centro": CENTRO,
        "Almacén": almacen,
        "Unidad medida base": material["UMB"],
        "Libre utilización": libre,
        "Valor libre utiliz.": round(libre * precio, 2),
        "En control calidad": calidad,
        "Valor en control calidad": round(calidad * precio, 2),
        "Bloqueado": bloqueado,
        "Valor stock bloqueado": round(bloqueado * precio, 2),
        "Moneda": MONEDA,
        "Fecha de reporte": FECHA_CORTE,
    }


def construir_mb52(maestro: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Construye la foto de inventario por centro y almacén (formato MB52).

    Args:
        maestro: Maestro de materiales.
        rng: Generador aleatorio.

    Returns:
        Un renglón por material y almacén.
    """
    totales = generar_stock_total(maestro, rng)
    filas = []
    for indice, material in maestro.iterrows():
        for almacen, cantidad in repartir_en_almacenes(totales[indice], rng).items():
            filas.append(fila_mb52(material, almacen, cantidad, rng))
    return pd.DataFrame(filas)
