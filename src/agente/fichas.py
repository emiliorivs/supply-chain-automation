"""Cómo se presentan al modelo las filas de SQL: fichas, totales, plazos y llegadas.

Solo dan formato y agrupan lo que ya calculó el pipeline; no hacen consultas, salvo
plazos_del_proveedor, que lee los materiales del proveedor.
"""

from datetime import date, datetime, timedelta

from agente.busquedas import nombre_completo
from agente.consultas import ESTADO_CRITICO, ESTADO_REORDEN, SELECT_MATERIAL, SI
from agente.formatos import decimal, dinero, entero, fecha, porcentaje
from agente.lectura import consultar
from config import MAXIMO_FILAS_HERRAMIENTA, META_CUMPLIMIENTO

# Hasta cuántos materiales de un proveedor se listan uno por uno con su plazo; con más,
# se agrupan por plazo.
MAXIMO_MATERIALES_PLAZO = 15


# Materiales
def lead_time(fila: dict) -> dict:
    """Plazo prometido, retraso del proveedor y lead time efectivo de un material.

    Los tres vienen tal cual de rpt.reorden: el pipeline los calcula una sola vez
    (analisis.reglas_reorden.aplicar_lead_time_efectivo) y el agente solo los lee.

    Args:
        fila: Fila de SELECT_MATERIAL.

    Returns:
        Los tres valores formateados.
    """
    return {
        "Plazo de entrega prometido por el proveedor en días": entero(
            fila["Plazo de entrega en días"]
        ),
        "Retraso promedio del proveedor en días": decimal(fila["Retraso del proveedor en días"], 2),
        "Lead time efectivo en días (prometido + retraso; es el que usa el punto de reorden)": (
            decimal(fila["Lead time efectivo en días"])
        ),
    }


def ficha_material(fila: dict, valores: dict) -> dict:
    """Ficha completa de un material: inventario, reorden, plazos, proveedor y valor.

    Args:
        fila: Fila de SELECT_MATERIAL.
        valores: Fila de SELECT_VALOR_INVENTARIO del mismo material.

    Returns:
        La ficha formateada.
    """
    return {
        "encontrados": 1,
        "Material": fila["Material"],
        "Descripción": fila["Descripción"],
        "Categoría": fila["Categoría"],
        "Clase ABC": fila["Clase ABC"],
        "Estado": fila["Estado"],
        "Stock disponible en piezas": entero(fila["Stock disponible"]),
        "En tránsito en piezas": entero(fila["En tránsito"]),
        "Stock de seguridad en piezas": entero(fila["Stock de seguridad"]),
        "Punto de reorden en piezas": entero(fila["Punto de reorden"]),
        "Días de cobertura": decimal(fila["Días de cobertura"]),
        "Riesgo de quiebre": fila["Riesgo de quiebre"],
        "Cantidad sugerida a pedir en piezas": entero(fila["Cantidad sugerida"]),
        "Valor de la compra sugerida": dinero(fila["Valor de compra"]),
        **lead_time(fila),
        "Proveedor": fila["Proveedor"],
        "Nombre proveedor": fila["Nombre proveedor"],
        "Valor del inventario en libre utilización": dinero(valores["Libre"] or 0),
        "Valor del inventario en control de calidad": dinero(valores["Calidad"] or 0),
        "Valor del inventario bloqueado": dinero(valores["Bloqueado"] or 0),
    }


def ficha_corta(fila: dict) -> dict:
    """Datos de un material en alerta o en solicitud, para listas."""
    return {
        "Material": fila["Material"],
        "Descripción": fila["Descripción"],
        "Estado": fila["Estado"],
        "Riesgo de quiebre": fila["Riesgo de quiebre"],
        "Clase ABC": fila["Clase ABC"],
        "Stock disponible": entero(fila["Stock disponible"]),
        "En tránsito": entero(fila["En tránsito"]),
        "Días de cobertura": decimal(fila["Días de cobertura"]),
        "Cantidad sugerida": entero(fila["Cantidad sugerida"]),
        "Proveedor": nombre_completo(fila),
    }


def conteo_alertas(filas: list[dict]) -> dict:
    """Cuántos materiales son críticos, en reorden o con riesgo de quiebre.

    Args:
        filas: Filas de SELECT_MATERIAL.

    Returns:
        Los tres conteos formateados.
    """
    return {
        "Críticos": entero(sum(f["Estado"] == ESTADO_CRITICO for f in filas)),
        "En reorden": entero(sum(f["Estado"] == ESTADO_REORDEN for f in filas)),
        "Con riesgo de quiebre": entero(sum(f["Riesgo de quiebre"] == SI for f in filas)),
    }


# Solicitudes
def subtotal(filas: list[dict]) -> dict:
    """Solicitudes, piezas y valor de un grupo de solicitudes."""
    return {
        "Solicitudes": entero(len(filas)),
        "Piezas": entero(sum(f["Cantidad sugerida"] for f in filas)),
        "Valor": dinero(sum(f["Valor de compra"] for f in filas)),
    }


def desglose_por_proveedor(filas: list[dict]) -> list[dict]:
    """Solicitudes, piezas y valor por proveedor, del mayor al menor valor.

    Args:
        filas: Solicitudes (filas de SELECT_MATERIAL con cantidad sugerida).

    Returns:
        Una fila por proveedor.
    """
    por_proveedor: dict[str, list[dict]] = {}
    for fila in filas:
        por_proveedor.setdefault(nombre_completo(fila), []).append(fila)
    return [
        {"Proveedor": nombre, **subtotal(grupo)}
        for nombre, grupo in sorted(
            por_proveedor.items(), key=lambda par: -sum(f["Valor de compra"] for f in par[1])
        )
    ]


def detalle_solicitud(fila: dict) -> dict:
    """Una solicitud de pedido para el detalle.

    Args:
        fila: Fila de SELECT_MATERIAL con cantidad sugerida.

    Returns:
        Material, prioridad, piezas, valor y proveedor.
    """
    return {
        "Material": fila["Material"],
        "Descripción": fila["Descripción"],
        "Prioridad": fila["Estado"],
        "Piezas": entero(fila["Cantidad sugerida"]),
        "Valor": dinero(fila["Valor de compra"]),
        "Proveedor": nombre_completo(fila),
    }


# Proveedores
def ranking_cumplimiento(cumplimiento: list[dict]) -> list[dict]:
    """Proveedores del peor al mejor cumplimiento, con su posición.

    Args:
        cumplimiento: Filas de SELECT_CUMPLIMIENTO, ya del peor al mejor.

    Returns:
        Una fila formateada por proveedor.
    """
    total = len(cumplimiento)
    return [
        {
            "Posición (1 = peor cumplimiento)": f"{posicion} de {total}",
            "Proveedor": fila["Proveedor"],
            "Nombre proveedor": fila["Nombre proveedor"],
            "País": fila["País"],
            "Entregas recibidas": entero(fila["Entregas"]),
            "% a tiempo": porcentaje(fila["A tiempo"] or 0),
            "Retraso promedio en días": decimal(fila["Retraso"]),
            "Cumple la meta": "SÍ" if (fila["A tiempo"] or 0) >= META_CUMPLIMIENTO[0] else "NO",
        }
        for posicion, fila in enumerate(cumplimiento, start=1)
    ]


def rango(valores: list[float], decimales: int) -> str:
    """Rango "mínimo a máximo" o un solo valor si todos son iguales."""
    minimo, maximo = decimal(min(valores), decimales), decimal(max(valores), decimales)
    return minimo if minimo == maximo else f"{minimo} a {maximo}"


def plazos_agrupados(filas: list[dict]) -> list[dict]:
    """Cuántos materiales tienen cada combinación de plazo prometido y lead time.

    Args:
        filas: Materiales del proveedor (filas de SELECT_MATERIAL).

    Returns:
        Una fila por plazo, del más corto al más largo.
    """
    grupos: dict[tuple, int] = {}
    for f in filas:
        clave = (f["Plazo de entrega en días"], f["Lead time efectivo en días"])
        grupos[clave] = grupos.get(clave, 0) + 1
    return [
        {
            "Plazo prometido en días": entero(prometido),
            "Lead time efectivo en días": decimal(efectivo),
            "Materiales": entero(cuantos),
        }
        for (prometido, efectivo), cuantos in sorted(grupos.items())
    ]


def plazos_del_proveedor(proveedor: str) -> dict:
    """Plazo prometido y lead time efectivo de los materiales de un proveedor.

    Args:
        proveedor: Número SAP del proveedor ya resuelto.

    Returns:
        Rangos, retraso promedio y cuántos materiales tienen cada plazo.
    """
    filas = consultar(
        SELECT_MATERIAL + " WHERE r.[Proveedor] = ? ORDER BY r.[Material]", (proveedor,)
    )
    if not filas:
        return {"Plazos de entrega": "El proveedor no tiene materiales asignados."}
    prometidos = [float(f["Plazo de entrega en días"]) for f in filas]
    efectivos = [float(f["Lead time efectivo en días"]) for f in filas]
    plazos = {
        "Materiales": entero(len(filas)),
        "Plazo prometido en días": rango(prometidos, 0),
        "Retraso promedio del proveedor en días (de su historial de entregas)": decimal(
            filas[0]["Retraso del proveedor en días"], 2
        ),
        "Lead time efectivo en días (prometido + retraso)": rango(efectivos, 1),
    }
    if len(filas) <= MAXIMO_MATERIALES_PLAZO:
        plazos["Por material"] = [
            {
                "Material": f"{f['Material']} {f['Descripción']}",
                "Plazo prometido en días": entero(f["Plazo de entrega en días"]),
                "Lead time efectivo en días": decimal(f["Lead time efectivo en días"]),
            }
            for f in filas
        ]
    else:
        plazos["Materiales por plazo"] = plazos_agrupados(filas)
    return {"Plazos de entrega de sus materiales": plazos}


# Pedidos en tránsito
def llegada_estimada(fila: dict, hoy: date) -> dict:
    """Cuándo se pidió, cuándo prometió llegar y cuándo llegaría un pedido abierto.

    Misma regla del pipeline (analisis.reglas_reorden.calcular_dias_hasta_llegada): la
    fecha prometida más el retraso promedio histórico del proveedor, redondeado a 2
    decimales, y 0 si el proveedor no tiene historial. Los días se cuentan desde la
    fecha de corte del inventario, no desde la fecha real.

    Args:
        fila: Fila de SELECT_PEDIDOS_TRANSITO.
        hoy: Fecha de corte del inventario.

    Returns:
        El pedido con sus fechas formateadas.
    """
    prometida = fila["Fecha prometida de entrega"]
    if isinstance(prometida, datetime):
        prometida = prometida.date()
    retraso = round(float(fila["Retraso"] or 0), 2)
    dias_prometidos = (prometida - hoy).days
    dias_estimados = round(dias_prometidos + retraso, 1)
    return {
        "Pedido": f"{fila['Pedido']} posición {fila['Posición']}",
        "Material": f"{fila['Material']} {fila['Descripción']}",
        "Proveedor": nombre_completo(fila),
        "Cantidad pedida": entero(fila["Cantidad pedida"]),
        "Piezas por entregar": entero(fila["Cantidad por entregar"]),
        "Fecha del pedido": fecha(fila["Fecha del pedido"]),
        "Fecha prometida de entrega": fecha(prometida),
        "Días desde hoy hasta la fecha prometida": entero(dias_prometidos),
        "Retraso promedio del proveedor en días": decimal(retraso, 2),
        "Fecha estimada de llegada (prometida + retraso promedio)": fecha(
            hoy + timedelta(days=round(dias_estimados))
        ),
        "Días desde hoy hasta la llegada estimada": decimal(dias_estimados),
    }


# Listas
def recortar(filas: list[dict]) -> dict:
    """Limita el detalle a MAXIMO_FILAS_HERRAMIENTA filas y avisa si se recortó."""
    salida: dict = {"Detalle": filas[:MAXIMO_FILAS_HERRAMIENTA]}
    if len(filas) > MAXIMO_FILAS_HERRAMIENTA:
        salida["Nota"] = f"Se muestran solo las primeras {MAXIMO_FILAS_HERRAMIENTA} filas."
    return salida
