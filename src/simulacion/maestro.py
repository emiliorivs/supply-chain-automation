"""Maestro de materiales simulado: demanda real de DataCo, proveedores, ABC, SS y ROP."""

from pathlib import Path

import numpy as np
import pandas as pd

from analisis.reglas_reorden import calcular_stock_seguridad_y_punto_reorden
from config import (
    CENTRO,
    DIAS_LOTE_MINIMO,
    FACTOR_COSTO,
    LIMITE_CLASE_A,
    LIMITE_CLASE_B,
    MONEDA,
    PROVEEDORES,
    UNIDAD_MEDIDA,
)
from dataco import convertir_fecha, excluir_ordenes_invalidas, leer_dataco, numero_material

COLUMNAS_DATACO = [
    "Product Card Id",
    "Product Name",
    "Category Name",
    "Department Name",
    "Product Price",
    "Order Item Quantity",
    "Order Status",
    "order date (DateOrders)",
]


VARIACION_LEAD_TIME = 2  # cada material varía ± 2 días respecto al lead time del proveedor


LEAD_TIME_MINIMO = 2


def cargar_demanda_dataco(ruta: Path) -> pd.DataFrame:
    """Lee las líneas de pedido válidas de DataCo, con la fecha del pedido sin hora.

    Args:
        ruta: Ruta del CSV de DataCo.

    Returns:
        Líneas de pedido sin cancelaciones ni fraude, con la columna "fecha".
    """
    pedidos = excluir_ordenes_invalidas(leer_dataco(COLUMNAS_DATACO, ruta))
    pedidos["fecha"] = convertir_fecha(pedidos["order date (DateOrders)"]).dt.normalize()
    pedidos["Product Name"] = pedidos["Product Name"].str.strip()
    return pedidos


def calcular_demanda(pedidos: pd.DataFrame) -> pd.DataFrame:
    """Calcula el promedio y la desviación estándar de la demanda diaria por producto.

    Los días sin pedidos se rellenan con 0: si se omitieran, la desviación saldría
    subestimada y con ella el stock de seguridad.

    Args:
        pedidos: Líneas de pedido con "fecha", "Product Card Id" y "Order Item Quantity".

    Returns:
        DataFrame indexado por Product Card Id con demanda_diaria_prom y demanda_diaria_desv.
    """
    diaria = (
        pedidos.groupby(["fecha", "Product Card Id"])["Order Item Quantity"]
        .sum()
        .unstack(fill_value=0)
    )
    calendario = pd.date_range(pedidos["fecha"].min(), pedidos["fecha"].max(), freq="D")
    diaria = diaria.reindex(calendario, fill_value=0)
    return pd.DataFrame({"demanda_diaria_prom": diaria.mean(), "demanda_diaria_desv": diaria.std()})


def clasificar_abc(valor_anual: pd.Series) -> pd.Series:
    """Clasifica por valor de consumo: A = 80 % del valor, B = siguiente 15 %, C = resto.

    Args:
        valor_anual: Valor de consumo anual por producto.

    Returns:
        Clase "A", "B" o "C" con el mismo índice que la entrada.
    """
    ordenado = valor_anual.sort_values(ascending=False)
    acumulado = ordenado.cumsum() / ordenado.sum()
    clase = np.where(
        acumulado <= LIMITE_CLASE_A, "A", np.where(acumulado <= LIMITE_CLASE_B, "B", "C")
    )
    return pd.Series(clase, index=ordenado.index).reindex(valor_anual.index)


def asignar_proveedores(productos: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Asigna un proveedor por categoría y un lead time por material.

    Un proveedor por categoría imita cómo se asignan las familias de materiales.

    Args:
        productos: Productos con la columna "categoria".
        rng: Generador aleatorio.

    Returns:
        Copia de productos con proveedor, nombre, país y "Plazo entrega (días)".
    """
    productos = productos.copy()
    categorias = sorted(productos["categoria"].unique())
    indices = rng.integers(0, len(PROVEEDORES), size=len(categorias))
    proveedor_por_categoria = {c: PROVEEDORES[i] for c, i in zip(categorias, indices, strict=True)}
    proveedor = productos["categoria"].map(proveedor_por_categoria)

    for posicion, columna in enumerate(["Proveedor", "Nombre proveedor", "País proveedor"]):
        productos[columna] = proveedor.map(lambda datos, i=posicion: datos[i])
    lead_time_base = proveedor.map(lambda datos: datos[3])
    variacion = rng.integers(-VARIACION_LEAD_TIME, VARIACION_LEAD_TIME + 1, size=len(productos))
    productos["Plazo entrega (días)"] = np.maximum(LEAD_TIME_MINIMO, lead_time_base + variacion)
    return productos


def calcular_parametros_planificacion(productos: pd.DataFrame) -> pd.DataFrame:
    """Calcula costo, clase ABC, stock de seguridad, punto de reorden y lote mínimo.

    El maestro guarda SS y ROP con el lead time nominal del proveedor, como en SAP.
    analizar_reorden.py los recalcula con el lead time efectivo.

    Args:
        productos: Productos con demanda, precio de venta y lead time.

    Returns:
        Copia de productos con los parámetros de planificación.
    """
    productos = productos.copy()
    productos["Precio estándar"] = (productos["precio_venta"] * FACTOR_COSTO).round(2)
    valor_anual = productos["demanda_diaria_prom"] * 365 * productos["Precio estándar"]
    productos["Clase ABC"] = clasificar_abc(valor_anual)

    productos["Stock seguridad"], productos["Punto de reorden"] = (
        calcular_stock_seguridad_y_punto_reorden(
            productos["Clase ABC"],
            productos["demanda_diaria_prom"],
            productos["demanda_diaria_desv"],
            productos["Plazo entrega (días)"],
        )
    )
    productos["Lote mínimo"] = np.maximum(
        np.ceil(productos["demanda_diaria_prom"] * DIAS_LOTE_MINIMO).astype(int), 1
    )
    return productos


def construir_maestro(pedidos: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Construye el maestro de materiales con formato SAP.

    Args:
        pedidos: Líneas de pedido válidas de DataCo.
        rng: Generador aleatorio.

    Returns:
        Un registro por material, con la llave "Product Card Id" hacia DataCo.
    """
    productos = pedidos.groupby("Product Card Id").agg(
        descripcion=("Product Name", "first"),
        categoria=("Category Name", "first"),
        departamento=("Department Name", "first"),
        precio_venta=("Product Price", "first"),
    )
    productos = productos.join(calcular_demanda(pedidos))
    productos["Material"] = numero_material(productos.index.to_series())
    productos = asignar_proveedores(productos, rng)
    productos = calcular_parametros_planificacion(productos).reset_index()

    return pd.DataFrame(
        {
            "Material": productos["Material"],
            "Texto breve de material": productos["descripcion"],
            "Centro": CENTRO,
            "Grupo de artículos": productos["categoria"],
            "Sector": productos["departamento"],
            "UMB": UNIDAD_MEDIDA,
            "Proveedor": productos["Proveedor"],
            "Nombre proveedor": productos["Nombre proveedor"],
            "País proveedor": productos["País proveedor"],
            "Plazo entrega (días)": productos["Plazo entrega (días)"],
            "Clase ABC": productos["Clase ABC"],
            "Demanda diaria prom.": productos["demanda_diaria_prom"].round(3),
            "Demanda diaria desv.": productos["demanda_diaria_desv"].round(3),
            "Stock seguridad": productos["Stock seguridad"],
            "Punto de reorden": productos["Punto de reorden"],
            "Lote mínimo": productos["Lote mínimo"],
            "Precio estándar": productos["Precio estándar"],
            "Moneda": MONEDA,
            "Product Card Id": productos["Product Card Id"],
        }
    )
