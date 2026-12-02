"""Propuesta de compra, resumen por proveedor y solicitudes de pedido estilo ME51N."""

from datetime import date

import pandas as pd

from analisis.reglas_reorden import evaluar_materiales
from config import ESTADO_SOLICITUD, PRIMERA_SOLICITUD_PEDIDO

COLUMNAS_REORDEN = [
    "Estado",
    "Material",
    "Texto breve de material",
    "Clase ABC",
    "Stock disponible",
    "En tránsito",
    "Próxima entrega",
    "Posición inventario",
    "Bloqueado",
    "Plazo entrega (días)",
    "Retraso proveedor (días)",
    "Lead time efectivo (días)",
    "Stock seguridad maestro",
    "Stock seguridad",
    "Punto de reorden maestro",
    "Punto de reorden",
    "Días de cobertura",
    "Días hasta llegada",
    "Riesgo de quiebre",
    "Cantidad sugerida",
    "UMB",
    "Lote mínimo",
    "Precio estándar",
    "Valor compra",
    "Moneda",
    "Proveedor",
    "Nombre proveedor",
    "País proveedor",
    "Fecha llegada estimada",
]


def calcular_reorden(
    maestro: pd.DataFrame, mb52: pd.DataFrame, me2n: pd.DataFrame, entradas: pd.DataFrame
) -> pd.DataFrame:
    """Arma la propuesta de compra: solo materiales CRÍTICO o REORDEN, priorizados.

    Prioridad: críticos primero, luego los que se acaban antes y, a igualdad, los de
    mayor valor.

    Args:
        maestro: Maestro de materiales.
        mb52: Inventario por almacén.
        me2n: Pedidos de compra abiertos.
        entradas: Historial de entradas (MB51).

    Returns:
        Propuesta de compra con las columnas del reporte.
    """
    reorden = evaluar_materiales(maestro, mb52, me2n, entradas)
    reorden = reorden[reorden["Estado"] != "OK"].copy()
    reorden["_prioridad"] = (reorden["Estado"] == "REORDEN").astype(int)
    reorden = reorden.sort_values(
        ["_prioridad", "Días de cobertura", "Valor compra"], ascending=[True, True, False]
    )
    return reorden[COLUMNAS_REORDEN].reset_index(drop=True)


def resumen_por_proveedor(reorden: pd.DataFrame) -> pd.DataFrame:
    """Agrupa la propuesta por proveedor, porque se emite una orden de compra por proveedor.

    Args:
        reorden: Propuesta de compra.

    Returns:
        Un renglón por proveedor, ordenado por valor de compra descendente.
    """
    return (
        reorden.groupby(["Proveedor", "Nombre proveedor", "País proveedor"])
        .agg(
            Materiales=("Material", "count"),
            Críticos=("Estado", lambda estado: (estado == "CRÍTICO").sum()),
            Piezas=("Cantidad sugerida", "sum"),
            **{
                "Valor compra": ("Valor compra", "sum"),
                "Lead time máx. (días)": ("Plazo entrega (días)", "max"),
            },
        )
        .sort_values("Valor compra", ascending=False)
        .reset_index()
    )


def generar_solicitudes(reorden: pd.DataFrame, fecha_solicitud: date) -> pd.DataFrame:
    """Convierte la propuesta de compra en solicitudes de pedido estilo SAP ME51N.

    Cada material con cantidad sugerida mayor que 0 es una solicitud, con número
    consecutivo y en el mismo orden de prioridad que la propuesta. Los críticos ya
    cubiertos por un pedido en tránsito no generan solicitud.

    Args:
        reorden: Propuesta de compra.
        fecha_solicitud: Fecha de creación; la fecha necesaria es esta más el lead time.

    Returns:
        Una fila por solicitud, en estado "Pendiente de aprobar".
    """
    a_pedir = reorden[reorden["Cantidad sugerida"] > 0].reset_index(drop=True)
    numeros = PRIMERA_SOLICITUD_PEDIDO + a_pedir.index
    fecha_necesaria = pd.Timestamp(fecha_solicitud) + pd.to_timedelta(
        a_pedir["Plazo entrega (días)"], unit="D"
    )
    return pd.DataFrame(
        {
            "Solicitud de pedido": numeros.astype(str),
            "Fecha solicitud": fecha_solicitud,
            "Prioridad": a_pedir["Estado"],
            "Material": a_pedir["Material"],
            "Descripción": a_pedir["Texto breve de material"],
            "Cantidad": a_pedir["Cantidad sugerida"],
            "Unidad": a_pedir["UMB"],
            "Proveedor": a_pedir["Proveedor"],
            "Nombre proveedor": a_pedir["Nombre proveedor"],
            "Fecha necesaria": fecha_necesaria.dt.date,
            "Precio estimado": a_pedir["Precio estándar"],
            "Valor total": (a_pedir["Cantidad sugerida"] * a_pedir["Precio estándar"]).round(2),
            "Moneda": a_pedir["Moneda"],
            "Estado solicitud": ESTADO_SOLICITUD,
        }
    )


def validar_solicitudes(solicitudes: pd.DataFrame, reorden: pd.DataFrame) -> None:
    """Comprueba que las solicitudes cuadren con la propuesta: materiales, piezas y USD.

    Args:
        solicitudes: Solicitudes de pedido.
        reorden: Propuesta de compra.

    Raises:
        ValueError: Si algún total no coincide.
    """
    a_pedir = reorden[reorden["Cantidad sugerida"] > 0]
    totales = {
        "materiales": (len(solicitudes), len(a_pedir)),
        "piezas": (solicitudes["Cantidad"].sum(), reorden["Cantidad sugerida"].sum()),
        "USD": (
            round(solicitudes["Valor total"].sum(), 2),
            round(reorden["Valor compra"].sum(), 2),
        ),
    }
    for concepto, (en_solicitudes, en_propuesta) in totales.items():
        if en_solicitudes != en_propuesta:
            raise ValueError(
                f"Las solicitudes no cuadran en {concepto}: {en_solicitudes} vs {en_propuesta}"
            )
