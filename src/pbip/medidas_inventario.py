"""Medidas DAX de inventario, reorden y cumplimiento de proveedores."""

from config import (
    AMARILLO,
    FONDO_ESTADO,
    META_CUMPLIMIENTO,
    METAS,
    ROJO,
    UMBRAL_ALERTA_CUMPLIMIENTO,
    VERDE,
)
from pbip.formato import Medida


def medidas_inventario() -> list[Medida]:
    """Define las medidas del valor del inventario.

    Returns:
        Medidas de la tabla fact_inventario.
    """
    return [
        (
            "Valor inventario",
            "SUM(fact_inventario[Valor libre utilización]) + "
            "SUM(fact_inventario[Valor en control de calidad]) + "
            "SUM(fact_inventario[Valor stock bloqueado])",
            "#,0",
        ),
        (
            "Contexto valor inventario",
            """
        VAR no_libre = SUM(fact_inventario[Valor en control de calidad])
                     + SUM(fact_inventario[Valor stock bloqueado])
        RETURN "● " & FORMAT(DIVIDE(no_libre, [Valor inventario]), "0.0%")
             & " en calidad o bloqueado" """,
            None,
            "Textos",
        ),
    ]


def medidas_conteo_reorden() -> list[Medida]:
    """Define los conteos de materiales por estado y en riesgo de quiebre.

    Returns:
        Medidas base de la tabla fact_reorden.
    """
    return [
        ("Materiales", "COUNTROWS(fact_reorden)", "#,0"),
        (
            "Materiales críticos",
            'COALESCE(CALCULATE(COUNTROWS(fact_reorden), fact_reorden[Estado] = "CRÍTICO"), 0)',
            "#,0",
        ),
        (
            "Materiales en reorden",
            'COALESCE(CALCULATE(COUNTROWS(fact_reorden), fact_reorden[Estado] = "REORDEN"), 0)',
            "#,0",
        ),
        (
            "Materiales con riesgo de quiebre",
            "COALESCE(CALCULATE(COUNTROWS(fact_reorden), "
            'fact_reorden[Riesgo de quiebre] = "SÍ"), 0)',
            "#,0",
        ),
    ]


def medidas_compra_reorden() -> list[Medida]:
    """Define piezas y valor a comprar, piezas en tránsito y el color de cada estado.

    Returns:
        Medidas de compra de fact_reorden.
    """
    color_estado = ", ".join(f'"{estado}", "{fondo}"' for estado, fondo in FONDO_ESTADO.items())
    return [
        # Devuelven BLANK en vez de 0: así la tabla oculta los materiales OK.
        (
            "Piezas a pedir",
            "VAR p = SUM(fact_reorden[Cantidad sugerida]) RETURN IF(p > 0, p)",
            "#,0",
        ),
        (
            "Valor a comprar",
            "VAR v = SUM(fact_reorden[Valor de compra]) RETURN IF(v > 0, v)",
            "#,0",
        ),
        # Solo cuenta CRÍTICO/REORDEN: además de mostrar el dato, mantiene visible en la
        # tabla al crítico ya cubierto por un pedido abierto, que no pide piezas pero
        # hay que agilizar. Los OK siguen ocultos.
        (
            "Piezas en tránsito",
            'VAR t = CALCULATE(SUM(fact_reorden[En tránsito]), fact_reorden[Estado] <> "OK") '
            "RETURN IF(t > 0, t)",
            "#,0",
        ),
        (
            "Color estado",
            f"SWITCH(SELECTEDVALUE(fact_reorden[Estado]), {color_estado})",
            None,
            "Formato",
        ),
    ]


def medidas_kpi_reorden() -> list[Medida]:
    """Define metas, textos de contexto y colores de las tarjetas de inventario.

    Returns:
        Medidas de presentación de la tabla fact_reorden.
    """
    return [*medidas_kpi_criticos_y_reorden(), *medidas_kpi_riesgo_y_valor()]


def medidas_kpi_criticos_y_reorden() -> list[Medida]:
    """Metas, contexto y color de las tarjetas de materiales críticos y en reorden.

    Returns:
        Medidas de presentación de fact_reorden.
    """
    texto_criticos = METAS["Materiales críticos"][1]
    return [
        ("Meta materiales críticos", str(METAS["Materiales críticos"][0]), "0", "Metas"),
        ("Meta riesgo de quiebre", str(METAS["Materiales con riesgo de quiebre"][0]), "0", "Metas"),
        (
            "Contexto críticos",
            f"""
        IF([Materiales críticos] <= [Meta materiales críticos],
           "✓ Cumple la meta de {texto_criticos}",
           "▲ Meta: {texto_criticos} · atender primero")""",
            None,
            "Textos",
        ),
        (
            "Color críticos",
            f"""
        IF([Materiales críticos] <= [Meta materiales críticos], "{VERDE}", "{ROJO}")""",
            None,
            "Formato",
        ),
        (
            "Contexto reorden",
            """
        "● " & FORMAT(DIVIDE([Materiales en reorden], [Materiales]), "0%")
        & " de " & FORMAT([Materiales], "#,0") & " materiales" """,
            None,
            "Textos",
        ),
        (
            "Color reorden",
            f"""
        IF([Materiales en reorden] = 0, "{VERDE}", "{AMARILLO}")""",
            None,
            "Formato",
        ),
    ]


def medidas_kpi_riesgo_y_valor() -> list[Medida]:
    """Contexto y color de la tarjeta de riesgo de quiebre y contexto del valor a comprar.

    Returns:
        Medidas de presentación de fact_reorden.
    """
    texto_riesgo = METAS["Materiales con riesgo de quiebre"][1]
    return [
        (
            "Contexto riesgo",
            f"""
        IF([Materiales con riesgo de quiebre] <= [Meta riesgo de quiebre],
           "✓ Cumple la meta de {texto_riesgo}",
           "▲ Meta: {texto_riesgo} · se agotan antes")""",
            None,
            "Textos",
        ),
        (
            "Color riesgo",
            f"""
        IF([Materiales con riesgo de quiebre] <= [Meta riesgo de quiebre], "{VERDE}", "{ROJO}")""",
            None,
            "Formato",
        ),
        (
            "Contexto valor a comprar",
            """
        "● " & FORMAT(COALESCE(DIVIDE([Valor a comprar], [Valor inventario]), 0), "0%")
        & " del valor del inventario" """,
            None,
            "Textos",
        ),
    ]


def medidas_titulos_reorden() -> list[Medida]:
    """Define los títulos dinámicos de la página de inventario.

    Returns:
        Medidas de títulos de la tabla fact_reorden.
    """
    return [
        (
            "Título estado",
            """
        FORMAT([Materiales críticos], "0") & " críticos y "
        & FORMAT([Materiales en reorden], "0") & " en reorden, de "
        & FORMAT([Materiales], "0") & " materiales" """,
            None,
            "Textos",
        ),
        (
            "Título proveedor",
            """
        VAR total = [Valor a comprar]
        VAR t = TOPN(1, VALUES(dim_proveedor[Nombre corto]), [Valor a comprar], DESC)
        VAR nombre = MAXX(t, dim_proveedor[Nombre corto])
        RETURN IF(ISBLANK(total), "Valor a comprar por proveedor en USD",
            nombre & " concentra el " & FORMAT(DIVIDE(MAXX(t, [Valor a comprar]), total), "0%")
            & " del valor a comprar")""",
            None,
            "Textos",
        ),
        (
            "Título propuesta",
            """
        VAR pedir = CALCULATE(COUNTROWS(fact_reorden), fact_reorden[Cantidad sugerida] > 0)
        VAR cubiertos = CALCULATE(COUNTROWS(fact_reorden), fact_reorden[Estado] = "CRÍTICO",
                                  fact_reorden[Cantidad sugerida] = 0)
        VAR base = IF(ISBLANK([Valor a comprar]), "Propuesta de compra: sin materiales por pedir",
            "Propuesta de compra: " & FORMAT(pedir, "0")
            & " materiales por " & FORMAT([Valor a comprar], "#,0") & " USD")
        RETURN base & IF(cubiertos > 0, " · " & FORMAT(cubiertos, "0")
            & IF(cubiertos = 1, " crítico ya cubierto", " críticos ya cubiertos")
            & " por pedidos en tránsito")""",
            None,
            "Textos",
        ),
    ]


def medidas_cumplimiento() -> list[Medida]:
    """Define las medidas de cumplimiento de proveedores (entradas MB51 simuladas).

    A diferencia de las demás metas, aquí mayor es mejor: verde desde la meta, amarillo
    desde el umbral de alerta y rojo debajo.

    Returns:
        Medidas de la tabla fact_entradas_mercancia.
    """
    meta, texto_meta = META_CUMPLIMIENTO
    return [
        ("Entregas", "COUNTROWS(fact_entradas_mercancia)", "#,0"),
        (
            "% a tiempo",
            "DIVIDE(SUM(fact_entradas_mercancia[A tiempo]), [Entregas])",
            "0%",
        ),
        # Las entregas anticipadas cuentan como 0 días: llegar antes no compensa llegar tarde.
        (
            "Retraso promedio proveedor en días",
            "AVERAGE(fact_entradas_mercancia[Días de retraso])",
            "0.0",
        ),
        ("Meta % a tiempo", str(meta), "0%", "Metas"),
        (
            "Color cumplimiento",
            f"""
        VAR v = [% a tiempo]
        RETURN SWITCH(TRUE(), ISBLANK(v), BLANK(),
            v >= [Meta % a tiempo], "{VERDE}",
            v >= {UMBRAL_ALERTA_CUMPLIMIENTO}, "{AMARILLO}",
            "{ROJO}")""",
            None,
            "Formato",
        ),
        (
            "Título cumplimiento",
            f"""
        VAR proveedores = FILTER(VALUES(dim_proveedor[Nombre proveedor]), [Entregas] > 0)
        VAR total = COUNTROWS(proveedores)
        VAR cumplen = COUNTROWS(FILTER(proveedores, [% a tiempo] >= [Meta % a tiempo]))
        RETURN IF(total = 0, "% de entregas a tiempo por proveedor",
            FORMAT(cumplen, "0") & " de " & FORMAT(total, "0")
            & " proveedores cumplen la meta de {texto_meta} a tiempo")""",
            None,
            "Textos",
        ),
    ]
