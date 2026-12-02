"""Página "Retrasos de entrega": 4 KPI y 4 gráficas sobre los pedidos reales de DataCo."""

from functools import partial

from config import AZUL, GRIS, GRIS_TEXTO, MARCAS_EJE_MES, ROJO
from pbip.encabezado import agregar_encabezado
from pbip.formato import (
    NO,
    Campo,
    colores_por_valor,
    columna,
    entero,
    lineas_referencia_eje,
    medida,
    numero,
    propiedades,
)
from pbip.visuales import MARGEN, Y_FILA_GRAFICAS, Pagina

de_pedidos = partial(medida, "fact_pedidos")


def agregar_kpis_retrasos(pagina: Pagina) -> None:
    """Agrega las 4 tarjetas KPI de entregas.

    4 tarjetas: (1280 - 2 márgenes - 3 separaciones) / 4 = 300 px.

    Args:
        pagina: Página de retrasos.
    """
    kpis = [
        ("kpi_ordenes", "Órdenes", "Órdenes", "Contexto órdenes", AZUL, GRIS_TEXTO),
        ("kpi_tarde", "% entregas tarde", "% de entregas tarde"),
        ("kpi_retraso", "Retraso promedio en días", "Retraso promedio en días"),
        ("kpi_retraso_tarde", "Retraso si tarde en días", "Retraso si llega tarde, en días"),
    ]
    for indice, (nombre, base, etiqueta, *colores) in enumerate(kpis):
        if colores:
            contexto, color_valor, color_contexto = colores
        else:
            contexto = f"Contexto {base}"
            color_valor = color_contexto = de_pedidos(f"Color {base}")
        pagina.kpi(
            nombre,
            MARGEN + indice * 316,
            300,
            de_pedidos(base),
            etiqueta,
            de_pedidos(contexto),
            color_valor,
            color_contexto,
        )


def agregar_tendencia_mensual(pagina: Pagina, tarde: Campo) -> None:
    """Agrega la línea de % de entregas tarde por mes, con marcas del eje cada 5 %.

    Args:
        pagina: Página de retrasos.
        tarde: Medida % entregas tarde.
    """
    mes = columna("dim_calendario", "Año-Mes")
    pagina.grafica(
        "tendencia_mensual",
        "lineChart",
        (432, Y_FILA_GRAFICAS, 832, 236),
        mes,
        tarde,
        de_pedidos("Título mes"),
        orden=[(mes, "Ascending")],
        etiquetas=False,
        # Sin eje de valores visible, la primera fecha queda pegada al borde y se corta:
        # "2015-01" mide 41 px y cada mes ~22 px. Un margen de 60 % del ancho de un mes
        # en cada extremo le deja espacio a la primera y a la última etiqueta.
        ajustes_eje={"outerPadding": entero(60)},
        extra={
            "valueAxis": propiedades(
                show=NO,
                gridlineShow=NO,
                start={"expr": de_pedidos("Eje mes mínimo")},
                end={"expr": de_pedidos("Eje mes máximo")},
            ),
            "y1AxisReferenceLine": lineas_referencia_eje(MARCAS_EJE_MES),
            "lineStyles": propiedades(strokeWidth=numero(2)),
        },
    )


def agregar_graficas_retrasos(pagina: Pagina) -> None:
    """Agrega las gráficas de % de entregas tarde por modo, mes, región y categoría.

    Args:
        pagina: Página de retrasos.
    """
    tarde = de_pedidos("% entregas tarde")
    modo = columna("dim_modo_envio", "Modo de envío")
    pagina.grafica(
        "tarde_por_modo",
        "clusteredBarChart",
        (MARGEN, Y_FILA_GRAFICAS, 400, 236),
        modo,
        tarde,
        de_pedidos("Título modo"),
        puntos=colores_por_valor(modo, {"First Class": ROJO}, defecto=GRIS),
    )
    agregar_tendencia_mensual(pagina, tarde)
    for nombre, x, tabla, campo, titulo in [
        ("tarde_por_region", MARGEN, "dim_region", "Región", "Título región"),
        ("tarde_por_categoria", 648, "dim_material", "Categoría", "Título categoría"),
    ]:
        pagina.grafica(
            nombre,
            "clusteredBarChart",
            (x, 472, 616, 232),
            columna(tabla, campo),
            tarde,
            de_pedidos(titulo),
            orden=[(tarde, "Descending")],
        )


def pagina_retrasos() -> Pagina:
    """Construye la página de retrasos de entrega.

    Returns:
        Página con encabezado, 4 KPI y 4 gráficas.
    """
    pagina = Pagina("retrasos", "Retrasos de entrega")
    agregar_encabezado(
        pagina,
        "Pedidos reales DataCo 2015-2018, sin cancelados. % calculado por orden.",
        [
            ("filtro_anio", columna("dim_calendario", "Año"), "Año"),
            ("filtro_mercado", columna("dim_region", "Mercado"), "Mercado"),
        ],
    )
    agregar_kpis_retrasos(pagina)
    agregar_graficas_retrasos(pagina)
    return pagina
