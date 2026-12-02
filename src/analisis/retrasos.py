"""Análisis de retrasos de entrega con los pedidos reales de DataCo."""

from pathlib import Path

import pandas as pd

from config import ESTADO_ENVIO_CANCELADO, MINIMO_LINEAS_CATEGORIA
from dataco import leer_dataco

COLUMNAS_ENVIOS = [
    "Order Id",
    "Shipping Mode",
    "Order Region",
    "Market",
    "Category Name",
    "Days for shipping (real)",
    "Days for shipment (scheduled)",
    "Delivery Status",
    "Order Status",
]


# Retrasos de entrega (datos reales de DataCo)
def cargar_envios(ruta: Path) -> pd.DataFrame:
    """Lee los envíos de DataCo y calcula el retraso de cada línea.

    Args:
        ruta: Ruta del CSV de DataCo.

    Returns:
        Líneas de pedido sin envíos cancelados, con "Retraso (días)" y "Tarde".
    """
    envios = leer_dataco(COLUMNAS_ENVIOS, ruta)
    envios = envios[envios["Delivery Status"] != ESTADO_ENVIO_CANCELADO].copy()
    envios["Category Name"] = envios["Category Name"].str.strip()
    envios["Retraso (días)"] = (
        envios["Days for shipping (real)"] - envios["Days for shipment (scheduled)"]
    )
    envios["Tarde"] = envios["Retraso (días)"] > 0
    return envios


def metricas_retraso(envios: pd.DataFrame, por: list[str], unidad: str) -> pd.DataFrame:
    """Calcula los indicadores de entrega agrupados por las columnas indicadas.

    Args:
        envios: Envíos con "Tarde" y "Retraso (días)".
        por: Columnas de agrupación.
        unidad: Nombre de la columna de conteo ("Órdenes" o "Líneas").

    Returns:
        Indicadores por grupo, ordenados por % de entregas tarde descendente.
    """
    grupos = envios.groupby(por)
    metricas = pd.DataFrame(
        {
            unidad: grupos.size(),
            # Fracción (0.573): el Excel la muestra como 57.3 % con formato de porcentaje.
            "% entregas tarde": grupos["Tarde"].mean().round(3),
            "Días programados prom.": grupos["Days for shipment (scheduled)"].mean().round(2),
            "Días reales prom.": grupos["Days for shipping (real)"].mean().round(2),
            "Retraso prom. (días)": grupos["Retraso (días)"].mean().round(2),
            # Solo las que llegaron tarde: mide qué tan grave es el retraso.
            "Retraso prom. si tarde": (
                envios[envios["Tarde"]].groupby(por)["Retraso (días)"].mean().round(2)
            ),
        }
    )
    return metricas.sort_values("% entregas tarde", ascending=False).reset_index()


def analizar_retrasos(envios: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Calcula los análisis de retraso por modo, región, categoría y región × modo.

    Modo y región son atributos de la orden (todas sus líneas comparten envío), así
    que se cuentan una vez por orden para no sobreponderar órdenes grandes. La
    categoría es atributo de la línea, porque una orden puede mezclar categorías.

    Args:
        envios: Envíos con "Tarde" y "Retraso (días)".

    Returns:
        Diccionario {nombre de hoja: tabla}.
    """
    ordenes = envios.drop_duplicates("Order Id")
    categorias = metricas_retraso(envios, ["Category Name"], "Líneas")
    categorias = categorias[categorias["Líneas"] >= MINIMO_LINEAS_CATEGORIA]
    region_por_modo = (
        ordenes.pivot_table(
            index="Order Region", columns="Shipping Mode", values="Tarde", aggfunc="mean"
        )
        .round(3)
        .add_prefix("% tarde ")
    )
    return {
        "Retraso por modo": metricas_retraso(ordenes, ["Shipping Mode"], "Órdenes"),
        "Retraso por región": metricas_retraso(ordenes, ["Market", "Order Region"], "Órdenes"),
        "Retraso por categoría": categorias,
        "Región por modo": region_por_modo.reset_index(),
    }
