"""Pedidos de compra abiertos simulados con el formato de la transacción SAP ME2N."""

import numpy as np
import pandas as pd

from analisis.reglas_reorden import clasificar_estado, stock_por_material
from config import (
    ALMACEN_PRINCIPAL,
    CENTRO,
    FECHA_CORTE,
    MONEDA,
    PRIMER_DOCUMENTO_COMPRA,
    PROBABILIDAD_PEDIDO_ABIERTO,
)

# Forma de los pedidos abiertos simulados.
PROBABILIDAD_DOS_POSICIONES = 0.15


PROBABILIDAD_ENTREGA_PARCIAL = 0.20


FRACCION_ENTREGA_PARCIAL = 0.5


LOTES_POR_PEDIDO = (1, 3)


def posiciones_pedido(material: str, datos: pd.Series, rng: np.random.Generator) -> list[dict]:
    """Genera una o dos posiciones de pedido abierto para un material.

    La fecha del pedido cae dentro del último lead time, así que la entrega
    prometida siempre queda después de la fecha de corte.

    Args:
        material: Número de material.
        datos: Registro del maestro de ese material.
        rng: Generador aleatorio.

    Returns:
        Lista de posiciones con las columnas de la transacción ME2N.
    """
    corte = pd.Timestamp(FECHA_CORTE)
    cantidad_posiciones = 2 if rng.random() < PROBABILIDAD_DOS_POSICIONES else 1
    posiciones = []
    for _ in range(cantidad_posiciones):
        lead_time = int(datos["Plazo entrega (días)"])
        cantidad = int(
            datos["Lote mínimo"] * rng.integers(LOTES_POR_PEDIDO[0], LOTES_POR_PEDIDO[1] + 1)
        )
        entregada = (
            int(cantidad * FRACCION_ENTREGA_PARCIAL)
            if rng.random() < PROBABILIDAD_ENTREGA_PARCIAL
            else 0
        )
        fecha_documento = corte - pd.Timedelta(days=int(rng.integers(0, lead_time)))
        por_entregar = cantidad - entregada
        posiciones.append(
            {
                "Fecha documento": fecha_documento.date(),
                "Proveedor": datos["Proveedor"],
                "Nombre proveedor": datos["Nombre proveedor"],
                "Material": material,
                "Texto breve": datos["Texto breve de material"],
                "Centro": CENTRO,
                "Almacén": ALMACEN_PRINCIPAL,
                "Cantidad de pedido": cantidad,
                "Cantidad entregada": entregada,
                "Por entregar": por_entregar,
                "Unidad medida pedido": datos["UMB"],
                "Precio neto": datos["Precio estándar"],
                "Moneda": MONEDA,
                "Valor por entregar": round(por_entregar * datos["Precio estándar"], 2),
                "Fecha de entrega": (fecha_documento + pd.Timedelta(days=lead_time)).date(),
            }
        )
    return posiciones


def numerar_documentos(posiciones: pd.DataFrame) -> pd.DataFrame:
    """Agrupa posiciones en documentos de compra: uno por proveedor y fecha.

    Args:
        posiciones: Posiciones de pedido sin número de documento.

    Returns:
        Posiciones con "Documento compras" (45...) y "Posición" (10, 20, 30...).
    """
    posiciones = posiciones.sort_values(["Proveedor", "Fecha documento", "Material"])
    documento = posiciones.groupby(["Proveedor", "Fecha documento"], sort=False).ngroup()
    posiciones.insert(0, "Documento compras", (PRIMER_DOCUMENTO_COMPRA + documento).astype(str))
    numero_posicion = (posiciones.groupby("Documento compras").cumcount() + 1) * 10
    posiciones.insert(1, "Posición", numero_posicion)
    return posiciones.reset_index(drop=True)


def construir_me2n(
    maestro: pd.DataFrame, mb52: pd.DataFrame, rng: np.random.Generator
) -> pd.DataFrame:
    """Construye los pedidos de compra abiertos (formato ME2N).

    Los materiales bajos tienen más probabilidad de tener un pedido abierto,
    porque el comprador ya reaccionó a muchos de ellos.

    Args:
        maestro: Maestro de materiales.
        mb52: Inventario por almacén.
        rng: Generador aleatorio propio, para que agregar pedidos no altere el
            maestro ni el MB52.

    Returns:
        Una fila por posición de pedido abierta.
    """
    por_material = maestro.set_index("Material")
    disponible = (
        stock_por_material(mb52)
        .set_index("Material")["Stock disponible"]
        .reindex(por_material.index, fill_value=0)
    )
    estados = clasificar_estado(
        disponible,
        disponible,
        por_material["Stock seguridad"],
        por_material["Punto de reorden"],
    )
    posiciones = []
    for (material, datos), estado in zip(por_material.iterrows(), estados, strict=True):
        if rng.random() < PROBABILIDAD_PEDIDO_ABIERTO[estado]:
            posiciones += posiciones_pedido(material, datos, rng)
    return numerar_documentos(pd.DataFrame(posiciones))
