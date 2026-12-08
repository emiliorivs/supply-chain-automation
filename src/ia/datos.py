"""Datos que se mandan al modelo para el análisis de la semana.

Solo resultados ya calculados por el pipeline, con los números como texto y el mismo
formato que el Excel y el correo, para que el modelo los copie tal cual y la validación
los pueda encontrar. Inventario y proveedores (tema A) van separados de las entregas a
clientes (tema B) para que el modelo no los relacione.
"""

import math

import pandas as pd

from config import MATERIALES_EN_ANALISIS_IA, META_CUMPLIMIENTO
from excel.estilos import texto_indicador

KPIS_CLIENTES = (
    "Órdenes DataCo analizadas sin canceladas",
    "% de órdenes entregadas tarde",
    "Retraso promedio de órdenes tarde en días",
)


def _entero(valor: float) -> str:
    """Entero con separador de miles, como en el Excel."""
    return f"{valor:,.0f}"


def _dias(valor: float) -> str:
    """Días con un decimal, o "sin demanda" si no se pueden calcular."""
    if pd.isna(valor) or math.isinf(valor):
        return "sin demanda"
    return f"{valor:,.1f}"


def separar_kpis(resumen: pd.DataFrame) -> tuple[dict, dict]:
    """Separa los KPIs del resumen en inventario y proveedores, y entregas a clientes.

    Args:
        resumen: Indicadores del reporte (Indicador, Valor, Formato).

    Returns:
        (KPIs de inventario, KPIs de clientes), ya formateados.

    Raises:
        ValueError: Si falta un KPI de clientes (por ejemplo, porque se renombró): mejor
            no mandar nada que mandarlo en el tema equivocado.
    """
    kpis = {
        indicador: texto_indicador(valor, formato)
        for indicador, valor, formato in resumen.itertuples(index=False)
    }
    clientes = {k: v for k, v in kpis.items() if k in KPIS_CLIENTES}
    inventario = {k: v for k, v in kpis.items() if k not in KPIS_CLIENTES}
    if len(clientes) != len(KPIS_CLIENTES):
        raise ValueError("no se encontraron todos los KPIs de clientes en el resumen")
    return inventario, clientes


def materiales_en_alerta(reorden: pd.DataFrame) -> dict:
    """Materiales críticos o con riesgo de quiebre, los más prioritarios primero.

    Args:
        reorden: Propuesta de compra, en orden de prioridad.

    Returns:
        Cuántos se muestran, cuántos hay en total y su detalle.
    """
    en_alerta = reorden[(reorden["Estado"] == "CRÍTICO") | (reorden["Riesgo de quiebre"] == "SÍ")]
    materiales = [
        {
            "Material": str(fila["Material"]),
            "Descripción": fila["Texto breve de material"],
            "Estado": fila["Estado"],
            "Riesgo de quiebre": fila["Riesgo de quiebre"],
            "Clase ABC": fila["Clase ABC"],
            "Stock disponible": _entero(fila["Stock disponible"]),
            "En tránsito": _entero(fila["En tránsito"]),
            "Días de cobertura": _dias(fila["Días de cobertura"]),
            "Días hasta llegada": _dias(fila["Días hasta llegada"]),
            "Cantidad sugerida": _entero(fila["Cantidad sugerida"]),
            "Proveedor": fila["Nombre proveedor"],
        }
        for _, fila in en_alerta.head(MATERIALES_EN_ANALISIS_IA).iterrows()
    ]
    return {
        "Mostrados": _entero(len(materiales)),
        "Total en alerta": _entero(len(en_alerta)),
        "Detalle": materiales,
    }


def solicitudes_por_proveedor(solicitudes: pd.DataFrame) -> list[dict]:
    """Solicitudes de pedido y su valor por proveedor, del mayor al menor valor.

    Args:
        solicitudes: Solicitudes de pedido.

    Returns:
        Una fila por proveedor.
    """
    por_proveedor = (
        solicitudes.groupby("Nombre proveedor")
        .agg(Solicitudes=("Solicitud de pedido", "count"), Valor=("Valor total", "sum"))
        .sort_values("Valor", ascending=False)
        .reset_index()
    )
    return [
        {
            "Proveedor": fila["Nombre proveedor"],
            "Solicitudes": _entero(fila["Solicitudes"]),
            "Valor USD": _entero(fila["Valor"]),
        }
        for _, fila in por_proveedor.iterrows()
    ]


def cumplimiento_proveedores(cumplimiento: pd.DataFrame) -> list[dict]:
    """Cumplimiento de cada proveedor hacia la planta, del mejor al peor.

    Args:
        cumplimiento: Cumplimiento por proveedor.

    Returns:
        Una fila por proveedor, con si cumple la meta.
    """
    return [
        {
            "Proveedor": fila["Nombre proveedor"],
            "Entregas": _entero(fila["Entregas"]),
            "% a tiempo": f"{fila['% a tiempo']:.1%}",
            "Retraso promedio en días": f"{fila['Retraso promedio en días']:.1f}",
            "Cumple la meta": "SÍ" if fila["% a tiempo"] >= META_CUMPLIMIENTO[0] else "NO",
        }
        for _, fila in cumplimiento.iterrows()
    ]


def preparar_datos(
    resumen: pd.DataFrame,
    reorden: pd.DataFrame,
    solicitudes: pd.DataFrame,
    cumplimiento: pd.DataFrame,
) -> dict:
    """Arma los datos que se mandan al modelo, en dos temas que no se mezclan.

    Args:
        resumen: Indicadores del reporte (Indicador, Valor, Formato).
        reorden: Propuesta de compra, en orden de prioridad.
        solicitudes: Solicitudes de pedido.
        cumplimiento: Cumplimiento por proveedor, del mejor al peor.

    Returns:
        Diccionario listo para convertir a JSON.
    """
    kpis_inventario, kpis_clientes = separar_kpis(resumen)
    return {
        "TEMA A - INVENTARIO Y PROVEEDORES (SAP: MB52, ME2N, MB51)": {
            "Descripción": (
                "Stock de la planta, compras y entregas de proveedores hacia la planta. "
                "El riesgo de quiebre depende solo de estos datos."
            ),
            "KPIs de inventario y compras": kpis_inventario,
            "Materiales críticos o con riesgo de quiebre (los más prioritarios primero)": (
                materiales_en_alerta(reorden)
            ),
            "Solicitudes de pedido por proveedor": solicitudes_por_proveedor(solicitudes),
            "Cumplimiento de proveedores hacia la planta (del mejor al peor)": {
                "Meta de entregas a tiempo": META_CUMPLIMIENTO[1],
                "Detalle": cumplimiento_proveedores(cumplimiento),
            },
        },
        "TEMA B - ENTREGAS A CLIENTES (DataCo)": {
            "Descripción": (
                "Retrasos de envíos de la empresa hacia sus clientes. No tiene relación "
                "con el inventario, los materiales ni los proveedores del tema A."
            ),
            "KPIs de entregas a clientes": kpis_clientes,
        },
    }
