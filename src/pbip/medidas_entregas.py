"""Medidas DAX de entregas (fact_pedidos): % tarde, retrasos, metas, eje y títulos."""

from config import MARCAS_EJE_MES, METAS, ROJO, VERDE
from pbip.formato import Medida


# Medidas DAX
def medidas_meta(base: str, diferencia: str, formato_diferencia: str, unidad: str) -> list[Medida]:
    """Crea la meta, el texto de contexto y el color del semáforo de un KPI.

    Args:
        base: Nombre de la medida del KPI (clave de config.METAS).
        diferencia: Expresión DAX de la distancia a la meta, con v (valor) y m (meta).
        formato_diferencia: Formato DAX de esa distancia.
        unidad: Unidad que se muestra después de la distancia.

    Returns:
        Las tres medidas.
    """
    valor, texto = METAS[base]
    return [
        (f"Meta {base}", str(valor), "0%" if "%" in base else "0.00", "Metas"),
        (
            f"Contexto {base}",
            f"""
            VAR v = [{base}] VAR m = [Meta {base}]
            RETURN IF(ISBLANK(v), BLANK(),
                IF(v <= m, "✓ Dentro de la meta de {texto}",
                   "▲ " & FORMAT({diferencia}, "{formato_diferencia}") & "{unidad} sobre la meta de {texto}"))""",  # noqa: E501
            None,
            "Textos",
        ),
        (
            f"Color {base}",
            f"""
            IF([{base}] <= [Meta {base}], "{VERDE}", "{ROJO}")""",
            None,
            "Formato",
        ),
    ]


def titulo_por_rango(
    filas: str,
    minimo_ordenes: int,
    umbral: float,
    si_parejo: str,
    si_disperso: str,
    por_defecto: str,
) -> str:
    """Crea un título dinámico según el rango (máximo - mínimo) del % de entregas tarde.

    Si el rango no supera el umbral, el título afirma que el factor no explica el
    retraso; si lo supera, solo describe el rango. Así sigue siendo cierto con
    cualquier filtro aplicado.

    Args:
        filas: Expresión DAX con los elementos a comparar.
        minimo_ordenes: Órdenes mínimas para que un elemento cuente.
        umbral: Rango máximo para considerar que los elementos se comportan igual.
        si_parejo: Texto DAX si el rango no supera el umbral.
        si_disperso: Texto DAX si lo supera.
        por_defecto: Texto si hay menos de dos elementos.

    Returns:
        Expresión DAX del título.
    """
    return f"""
        VAR filas = FILTER({filas}, [Órdenes] >= {minimo_ordenes})
        VAR mn = MINX(filas, [% entregas tarde])
        VAR mx = MAXX(filas, [% entregas tarde])
        VAR txt = FORMAT(mn, "0%") & " y " & FORMAT(mx, "0%")
        RETURN IF(COUNTROWS(filas) < 2, "{por_defecto}",
            IF(mx - mn <= {umbral}, {si_parejo}, {si_disperso}))"""


def medidas_pedidos() -> list[Medida]:
    """Define las medidas de entregas: conteos, % tarde, retrasos, metas y títulos.

    Returns:
        Medidas de la tabla fact_pedidos, en el orden en que se escriben.
    """
    return [
        *medidas_base_entregas(),
        *medidas_meta("% entregas tarde", "(v - m) * 100", "0", " pts"),
        *medidas_meta("Retraso promedio en días", "v - m", "0.00", " días"),
        *medidas_meta("Retraso si tarde en días", "v - m", "0.00", " días"),
        *medidas_eje_mes(),
        *medidas_titulos_entregas(),
    ]


def medidas_base_entregas() -> list[Medida]:
    """Define los conteos de órdenes, el % de entregas tarde y los retrasos promedio.

    Returns:
        Medidas base de fact_pedidos.
    """
    return [
        ("Órdenes", "DISTINCTCOUNT(fact_pedidos[ID Orden])", "#,0"),
        ("Órdenes tarde", "CALCULATE([Órdenes], fact_pedidos[Tarde] = 1)", "#,0"),
        ("% entregas tarde", "DIVIDE([Órdenes tarde], [Órdenes])", "0.0%"),
        (
            "Retraso promedio en días",
            "AVERAGEX(SUMMARIZE(fact_pedidos, fact_pedidos[ID Orden], "
            "fact_pedidos[Retraso en días]), fact_pedidos[Retraso en días])",
            "0.00",
        ),
        (
            "Retraso si tarde en días",
            "CALCULATE([Retraso promedio en días], fact_pedidos[Tarde] = 1)",
            "0.00",
        ),
        ("Ventas totales", "SUM(fact_pedidos[Ventas])", "#,0"),
    ]


def medidas_eje_mes() -> list[Medida]:
    """Define el rango del eje de la gráfica por mes y el contexto de la tarjeta Órdenes.

    El eje va al menos de 50 % a 60 %, y se abre en pasos de 5 % si un mes filtrado
    queda fuera, para que la línea nunca se corte.

    Returns:
        Medidas auxiliares de fact_pedidos.
    """
    return [
        (
            "Eje mes mínimo",
            f"""
        VAR mn = MINX(FILTER(VALUES(dim_calendario[Año-Mes]), [Órdenes] > 0), [% entregas tarde])
        RETURN MIN({MARCAS_EJE_MES[0]}, FLOOR(mn, 0.05))""",
            "0%",
            "Formato",
        ),
        (
            "Eje mes máximo",
            f"""
        VAR mx = MAXX(FILTER(VALUES(dim_calendario[Año-Mes]), [Órdenes] > 0), [% entregas tarde])
        RETURN MAX({MARCAS_EJE_MES[-1]}, CEILING(mx, 0.05))""",
            "0%",
            "Formato",
        ),
        (
            "Contexto órdenes",
            """
        VAR meses = COUNTROWS(FILTER(VALUES(dim_calendario[Año-Mes]), [Órdenes] > 0))
        RETURN "≈ " & FORMAT(DIVIDE([Órdenes], meses), "#,0") & " órdenes por mes" """,
            None,
            "Textos",
        ),
    ]


def medidas_titulos_entregas() -> list[Medida]:
    """Define los títulos que cuentan la conclusión de cada gráfica de retrasos.

    Returns:
        Medidas de títulos de fact_pedidos.
    """
    return [
        (
            "Título modo",
            """
        VAR t = TOPN(1, VALUES(dim_modo_envio[Modo de envío]), [% entregas tarde], DESC)
        VAR modo = MAXX(t, dim_modo_envio[Modo de envío])
        VAR pct = MAXX(t, [% entregas tarde])
        RETURN IF(ISBLANK(pct), "% entregas tarde por modo de envío",
            modo & " llega tarde en el " & FORMAT(pct, "0%") & " de sus entregas")""",
            None,
            "Textos",
        ),
        *medidas_titulos_por_rango(),
    ]


def medidas_titulos_por_rango() -> list[Medida]:
    """Títulos de mes, región y categoría: dicen si el factor explica o no el retraso.

    Returns:
        Medidas de títulos de fact_pedidos construidas con titulo_por_rango.
    """
    return [
        (
            "Título mes",
            titulo_por_rango(
                "VALUES(dim_calendario[Año-Mes])",
                1,
                0.10,
                '"Cada mes entre " & txt & ": el retraso es estructural, no estacional"',
                '"El % de entregas tarde va de " & txt & " según el mes"',
                "% entregas tarde por mes",
            ),
            None,
            "Textos",
        ),
        (
            "Título región",
            titulo_por_rango(
                "VALUES(dim_region[Región])",
                100,
                0.10,
                '"Las regiones se comportan casi igual, entre " & txt & ": el problema no es geográfico"',  # noqa: E501
                '"Por región, el % de entregas tarde va de " & txt',
                "% entregas tarde por región",
            ),
            None,
            "Textos",
        ),
        (
            "Título categoría",
            titulo_por_rango(
                "VALUES(dim_material[Categoría])",
                100,
                0.15,
                '"Ninguna categoría se dispara: las de 100+ órdenes están entre " & txt',
                '"Por categoría, el % de entregas tarde va de " & txt',
                "% entregas tarde por categoría",
            ),
            None,
            "Textos",
        ),
    ]
