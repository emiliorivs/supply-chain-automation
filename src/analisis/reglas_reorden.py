"""Reglas de reorden: stock, tránsito, lead time efectivo, estado, cantidad y cobertura.

Las usan analizar_reorden.py (Excel), preparar_tablas.py (dashboard) y
generar_inventario.py (simulación), así todos salen de la misma lógica.
"""

import numpy as np
import pandas as pd

from config import FECHA_CORTE, Z_POR_CLASE

FECHA_INVENTARIO = pd.Timestamp(FECHA_CORTE)


def stock_por_material(mb52: pd.DataFrame) -> pd.DataFrame:
    """Suma el stock por material (MB52 trae un renglón por material y almacén).

    El stock disponible para planificar es libre + control de calidad, como en el
    MRP de SAP; el bloqueado no cuenta porque no se puede usar.

    Args:
        mb52: Inventario por almacén.

    Returns:
        Un renglón por material con sus cantidades y "Stock disponible".
    """
    stock = mb52.groupby("Material")[["Libre utilización", "En control calidad", "Bloqueado"]].sum()
    stock["Stock disponible"] = stock["Libre utilización"] + stock["En control calidad"]
    return stock.reset_index()


def en_transito_por_material(me2n: pd.DataFrame) -> pd.DataFrame:
    """Suma lo pendiente de entregar por material (ME2N trae un renglón por posición).

    Args:
        me2n: Pedidos de compra abiertos.

    Returns:
        Un renglón por material con "En tránsito" y la fecha de su "Próxima entrega".
    """
    return (
        me2n.groupby("Material")
        .agg(
            **{
                "En tránsito": ("Por entregar", "sum"),
                "Próxima entrega": ("Fecha de entrega", "min"),
            }
        )
        .reset_index()
    )


def retraso_promedio_por_proveedor(entradas: pd.DataFrame) -> pd.Series:
    """Calcula el retraso promedio histórico de cada proveedor en el MB51.

    Es el mismo indicador del dashboard: las entregas anticipadas cuentan como 0 días.

    Args:
        entradas: Historial de entradas de mercancías.

    Returns:
        Días de retraso promedio, indexado por número de proveedor.
    """
    return entradas.groupby("Proveedor")["Días de retraso"].mean()


def cumplimiento_por_proveedor(entradas: pd.DataFrame) -> pd.DataFrame:
    """Calcula el cumplimiento de cada proveedor en el historial de entradas (MB51).

    El retraso promedio cuenta como 0 las entregas que llegaron antes: mide cuánto
    se retrasa el proveedor, sin que llegar antes compense llegar tarde. Es el mismo
    criterio de la gráfica de cumplimiento del dashboard.

    Args:
        entradas: Historial de entradas.

    Returns:
        Una fila por proveedor con entregas, % a tiempo (fracción) y retraso promedio
        en días, del mejor al peor.
    """
    return (
        entradas.groupby(["Proveedor", "Nombre proveedor"])
        .agg(
            Entregas=("Documento material", "count"),
            **{
                "% a tiempo": ("A tiempo", "mean"),
                "Retraso promedio en días": ("Días de retraso", "mean"),
            },
        )
        .sort_values("% a tiempo", ascending=False)
        .reset_index()
    )


def clasificar_estado(
    disponible: pd.Series,
    posicion: pd.Series,
    stock_seguridad: pd.Series,
    punto_reorden: pd.Series,
) -> np.ndarray:
    """Clasifica cada material como CRÍTICO, REORDEN u OK.

    CRÍTICO se decide con el stock físico, porque lo que viene en camino todavía no
    se puede usar en la línea. REORDEN se decide con la posición de inventario
    (disponible + en tránsito), como la planificación por punto de pedido de SAP.

    Args:
        disponible: Stock disponible físico.
        posicion: Posición de inventario (disponible + en tránsito).
        stock_seguridad: Stock de seguridad.
        punto_reorden: Punto de reorden.

    Returns:
        Arreglo con el estado de cada material.
    """
    return np.select(
        [disponible < stock_seguridad, posicion < punto_reorden], ["CRÍTICO", "REORDEN"], "OK"
    )


def calcular_stock_seguridad_y_punto_reorden(
    clase_abc: pd.Series,
    demanda_promedio: pd.Series,
    demanda_desviacion: pd.Series,
    lead_time: pd.Series,
) -> tuple[pd.Series, pd.Series]:
    """Calcula el stock de seguridad y el punto de reorden.

    SS = Z · σd · √LT y ROP = d̄ · LT + SS, con Z según el nivel de servicio de la
    clase ABC. Ambos se redondean hacia arriba a piezas enteras; el ROP es al menos 1.

    Args:
        clase_abc: Clase ABC de cada material.
        demanda_promedio: Demanda diaria promedio.
        demanda_desviacion: Desviación estándar de la demanda diaria.
        lead_time: Lead time en días.

    Returns:
        Tupla (stock de seguridad, punto de reorden).
    """
    z = clase_abc.map(Z_POR_CLASE)
    stock_seguridad = z * demanda_desviacion * np.sqrt(lead_time)
    punto_reorden = demanda_promedio * lead_time + stock_seguridad
    return (
        np.ceil(stock_seguridad).astype(int),
        np.maximum(np.ceil(punto_reorden).astype(int), 1),
    )


def aplicar_lead_time_efectivo(materiales: pd.DataFrame, entradas: pd.DataFrame) -> pd.DataFrame:
    """Recalcula SS y ROP con el lead time efectivo: lead time + retraso del proveedor.

    El lead time del maestro es lo que el proveedor promete; el efectivo es lo que
    tarda en realidad según su historial (MB51). Planear con el prometido deja poco
    colchón con proveedores impuntuales.

    El maestro guarda la demanda redondeada a 3 decimales, y recalcular desde ahí
    puede quedar 1 pieza abajo del valor original. Como el lead time efectivo nunca es
    menor que el original, se toma el mayor de los dos valores.

    Args:
        materiales: Materiales con proveedor, clase ABC, demanda, lead time, SS y ROP.
        entradas: Historial de entradas (MB51).

    Returns:
        La misma tabla con el retraso del proveedor, el lead time efectivo, los SS y ROP
        del maestro conservados aparte y "Stock seguridad" y "Punto de reorden" efectivos.
    """
    # Un proveedor sin historial se asume puntual (0 días de retraso).
    materiales["Retraso proveedor (días)"] = (
        materiales["Proveedor"].map(retraso_promedio_por_proveedor(entradas)).fillna(0).round(2)
    )
    materiales["Lead time efectivo (días)"] = (
        materiales["Plazo entrega (días)"] + materiales["Retraso proveedor (días)"]
    ).round(1)
    materiales["Stock seguridad maestro"] = materiales["Stock seguridad"]
    materiales["Punto de reorden maestro"] = materiales["Punto de reorden"]
    stock_seguridad, punto_reorden = calcular_stock_seguridad_y_punto_reorden(
        materiales["Clase ABC"],
        materiales["Demanda diaria prom."],
        materiales["Demanda diaria desv."],
        materiales["Lead time efectivo (días)"],
    )
    materiales["Stock seguridad"] = np.maximum(
        stock_seguridad, materiales["Stock seguridad maestro"]
    )
    materiales["Punto de reorden"] = np.maximum(
        punto_reorden, materiales["Punto de reorden maestro"]
    )
    return materiales


def calcular_cantidad_sugerida(
    posicion: pd.Series, punto_reorden: pd.Series, lote: pd.Series
) -> np.ndarray:
    """Calcula cuánto pedir con la política "pedir hasta" ROP + 1 lote.

    Solo se pide si la posición está bajo el ROP, y en múltiplos del lote mínimo.
    Un crítico cuyo pedido en tránsito ya lo cubre pide 0: hay que agilizar ese
    pedido, no comprar de nuevo.

    Args:
        posicion: Posición de inventario.
        punto_reorden: Punto de reorden.
        lote: Lote mínimo de compra.

    Returns:
        Arreglo de enteros con la cantidad sugerida.
    """
    faltante = punto_reorden + lote - posicion
    return np.where(posicion < punto_reorden, np.ceil(faltante / lote) * lote, 0).astype(int)


def unir_stock(maestro: pd.DataFrame, mb52: pd.DataFrame, me2n: pd.DataFrame) -> pd.DataFrame:
    """Agrega al maestro el stock disponible, lo que está en tránsito y la posición.

    Es un left join desde el maestro: un material sin renglón en MB52 tiene stock 0
    y también se evalúa, porque es justo el caso más grave.

    Args:
        maestro: Maestro de materiales.
        mb52: Inventario por almacén.
        me2n: Pedidos de compra abiertos.

    Returns:
        Un renglón por material del maestro.
    """
    materiales = maestro.merge(
        stock_por_material(mb52), on="Material", how="left", validate="one_to_one"
    )
    materiales = materiales.merge(
        en_transito_por_material(me2n), on="Material", how="left", validate="one_to_one"
    )
    cantidades = [
        "Libre utilización",
        "En control calidad",
        "Bloqueado",
        "Stock disponible",
        "En tránsito",
    ]
    materiales[cantidades] = materiales[cantidades].fillna(0).astype(int)
    materiales["Posición inventario"] = materiales["Stock disponible"] + materiales["En tránsito"]
    materiales["Próxima entrega"] = materiales["Próxima entrega"].dt.date
    return materiales


def calcular_dias_hasta_llegada(materiales: pd.DataFrame) -> pd.Series:
    """Calcula en cuántos días llega el siguiente reabastecimiento de cada material.

    Con pedido en tránsito, es la fecha prometida de su próxima posición en el ME2N
    más el retraso promedio histórico de su proveedor (MB51): un proveedor que suele
    llegar tarde probablemente también llegará tarde esta vez. Sin pedido, es el lead
    time efectivo, porque un pedido nuevo tardaría eso.

    Args:
        materiales: Materiales con "En tránsito", "Próxima entrega",
            "Retraso proveedor (días)" y "Lead time efectivo (días)".

    Returns:
        Días desde la fecha del inventario hasta la llegada esperada, con un decimal.
    """
    dias_prometidos = (pd.to_datetime(materiales["Próxima entrega"]) - FECHA_INVENTARIO).dt.days
    dias_esperados = dias_prometidos + materiales["Retraso proveedor (días)"]
    tiene_transito = materiales["En tránsito"] > 0
    return dias_esperados.where(tiene_transito, materiales["Lead time efectivo (días)"]).round(1)


def agregar_cobertura(materiales: pd.DataFrame) -> pd.DataFrame:
    """Agrega días de cobertura, días hasta la llegada, riesgo de quiebre y fecha estimada.

    Hay riesgo de quiebre si el stock actual se acaba antes de que llegue el siguiente
    reabastecimiento: el pedido en tránsito o, si no hay, un pedido nuevo.

    Args:
        materiales: Materiales con stock disponible, demanda, tránsito y lead time.

    Returns:
        La misma tabla con las cuatro columnas nuevas.
    """
    demanda = materiales["Demanda diaria prom."].replace(0, np.nan)
    materiales["Días de cobertura"] = (materiales["Stock disponible"] / demanda).round(1)
    materiales["Días hasta llegada"] = calcular_dias_hasta_llegada(materiales)
    materiales["Riesgo de quiebre"] = np.where(
        materiales["Días de cobertura"] < materiales["Días hasta llegada"], "SÍ", "NO"
    )
    # Llegada esperada de un pedido nuevo: con el lead time efectivo, redondeado a días.
    materiales["Fecha llegada estimada"] = (
        FECHA_INVENTARIO
        + pd.to_timedelta(materiales["Lead time efectivo (días)"].round(), unit="D")
    ).dt.date
    return materiales


def evaluar_materiales(
    maestro: pd.DataFrame, mb52: pd.DataFrame, me2n: pd.DataFrame, entradas: pd.DataFrame
) -> pd.DataFrame:
    """Evalúa todos los materiales: estado, cantidad sugerida, valor y cobertura.

    Args:
        maestro: Maestro de materiales.
        mb52: Inventario por almacén.
        me2n: Pedidos de compra abiertos.
        entradas: Historial de entradas (MB51), para el retraso de cada proveedor.

    Returns:
        Un renglón por material, incluidos los que están OK.
    """
    materiales = aplicar_lead_time_efectivo(unir_stock(maestro, mb52, me2n), entradas)
    materiales["Estado"] = clasificar_estado(
        materiales["Stock disponible"],
        materiales["Posición inventario"],
        materiales["Stock seguridad"],
        materiales["Punto de reorden"],
    )
    materiales["Cantidad sugerida"] = calcular_cantidad_sugerida(
        materiales["Posición inventario"], materiales["Punto de reorden"], materiales["Lote mínimo"]
    )
    materiales["Valor compra"] = (
        materiales["Cantidad sugerida"] * materiales["Precio estándar"]
    ).round(2)
    return agregar_cobertura(materiales)
