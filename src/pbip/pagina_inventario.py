"""Página "Inventario y reorden": 5 KPI, 3 gráficas y la tabla Propuesta de compra."""

from functools import partial

from config import (
    AMARILLO,
    AZUL,
    BORDE,
    FONDO,
    FUENTE,
    GRIS_TEXTO,
    META_CUMPLIMIENTO,
    ROJO,
    TEXTO,
    VERDE,
)
from pbip.encabezado import agregar_encabezado
from pbip.formato import (
    ESPACIO_NOMBRES_PROVEEDOR,
    NO,
    SI,
    Campo,
    color,
    colores_por_medida,
    colores_por_valor,
    columna,
    formato_titulo,
    linea_referencia,
    literal_texto,
    medida,
    numero,
    propiedades,
    referencia_consulta,
    tarjeta_blanca,
)
from pbip.visuales import MARGEN, Y_FILA_GRAFICAS, Pagina

COLOR_ESTADO = {"CRÍTICO": ROJO, "REORDEN": AMARILLO, "OK": VERDE}

de_reorden = partial(medida, "fact_reorden")
de_inventario = partial(medida, "fact_inventario")
de_entradas = partial(medida, "fact_entradas_mercancia")


def agregar_kpis_inventario(pagina: Pagina) -> None:
    """Agrega las 5 tarjetas KPI: 3 con semáforo y 2 de referencia en azul.

    5 tarjetas: (1280 - 2 márgenes - 4 separaciones) / 5 = 236 px.

    Args:
        pagina: Página de inventario.
    """
    semaforos = [
        ("kpi_criticos", "Materiales críticos", "Materiales críticos", "críticos"),
        ("kpi_reorden", "Materiales en reorden", "Materiales en reorden", "reorden"),
        ("kpi_riesgo", "Materiales con riesgo de quiebre", "Riesgo de quiebre", "riesgo"),
    ]
    for indice, (nombre, base, etiqueta, sufijo) in enumerate(semaforos):
        color_kpi = de_reorden(f"Color {sufijo}")
        pagina.kpi(
            nombre,
            MARGEN + indice * 252,
            236,
            de_reorden(base),
            etiqueta,
            de_reorden(f"Contexto {sufijo}"),
            color_kpi,
            color_kpi,
        )
    referencias = [
        ("kpi_valor_compra", de_reorden("Valor a comprar"), "Valor a comprar en USD",
         de_reorden("Contexto valor a comprar")),
        ("kpi_valor_inventario", de_inventario("Valor inventario"), "Valor inventario en USD",
         de_inventario("Contexto valor inventario")),
    ]  # fmt: skip
    for indice, (nombre, valor, etiqueta, contexto) in enumerate(referencias, start=3):
        pagina.kpi(nombre, MARGEN + indice * 252, 236, valor, etiqueta, contexto, AZUL, GRIS_TEXTO)


def agregar_grafica_cumplimiento(
    pagina: Pagina, proveedor: Campo, posicion: tuple[int, int, int, int]
) -> None:
    """Agrega la gráfica de % de entregas a tiempo por proveedor (entradas MB51 simuladas).

    Cada barra toma su color de la medida "Color cumplimiento" y una línea discontinua
    marca la meta.

    Args:
        pagina: Página donde se agrega.
        proveedor: Columna con el nombre del proveedor.
        posicion: (x, y, ancho, alto) en píxeles.
    """
    a_tiempo = de_entradas("% a tiempo")
    meta, texto_meta = META_CUMPLIMIENTO
    pagina.grafica(
        "cumplimiento_proveedores",
        "clusteredBarChart",
        posicion,
        proveedor,
        (a_tiempo, "% de entregas a tiempo"),
        de_entradas("Título cumplimiento"),
        puntos=colores_por_medida(de_entradas("Color cumplimiento")),
        orden=[(a_tiempo, "Descending")],
        extra={
            "y1AxisReferenceLine": [
                # Etiqueta abajo y a la izquierda de la línea: las barras van ordenadas de
                # mejor a peor, así que abajo están las más cortas y ahí la etiqueta no
                # tapa ninguna barra ni su porcentaje.
                linea_referencia(1, meta, f"Meta {texto_meta}", TEXTO, "dashed", "left", "under")
            ]
        },
        ajustes_eje=ESPACIO_NOMBRES_PROVEEDOR,
    )


def agregar_graficas_inventario(pagina: Pagina, estado: Campo) -> None:
    """Agrega la fila de 3 gráficas: estados, valor por proveedor y cumplimiento.

    Anchos: 400 + 408 + 408 px con separaciones de 16 px.

    Args:
        pagina: Página de inventario.
        estado: Columna Estado.
    """
    proveedor = columna("dim_proveedor", "Nombre corto")
    valor_compra = de_reorden("Valor a comprar")
    pagina.grafica(
        "materiales_por_estado",
        "clusteredColumnChart",
        (MARGEN, Y_FILA_GRAFICAS, 400, 256),
        estado,
        de_reorden("Materiales"),
        de_reorden("Título estado"),
        puntos=colores_por_valor(estado, COLOR_ESTADO),
    )
    pagina.grafica(
        "compra_por_proveedor",
        "clusteredBarChart",
        (432, Y_FILA_GRAFICAS, 408, 256),
        proveedor,
        (valor_compra, "Valor a comprar en USD"),
        de_reorden("Título proveedor"),
        orden=[(valor_compra, "Descending")],
        ajustes_eje=ESPACIO_NOMBRES_PROVEEDOR,
    )
    agregar_grafica_cumplimiento(pagina, proveedor, (856, Y_FILA_GRAFICAS, 408, 256))


def columnas_propuesta() -> list[tuple[Campo, str | None, int]]:
    """Columnas de la tabla Propuesta de compra: (campo, texto visible, ancho en px).

    Anchos medidos en Segoe UI 9 pt: la descripción más larga mide 323 px (-> 338) y
    el proveedor más largo 171 px (-> 182). Las numéricas usan 70 px porque la palabra
    más larga de sus encabezados ("disponible") mide 56 px: el encabezado pasa a dos o
    tres líneas sin partir palabras. Suma 1,220 px de 1,224 útiles.

    Returns:
        Lista de columnas en orden.
    """
    de_tabla = partial(columna, "fact_reorden")
    return [
        (columna("dim_material", "Material"), None, 65),
        (columna("dim_material", "Descripción"), None, 338),
        (de_tabla("Estado"), None, 70),
        (columna("dim_proveedor", "Nombre proveedor"), "Proveedor", 182),
        (de_tabla("Stock disponible"), None, 70),
        (de_reorden("Piezas en tránsito"), "En tránsito", 70),
        (de_tabla("Stock de seguridad"), None, 70),
        (de_tabla("Punto de reorden"), None, 70),
        (de_tabla("Días de cobertura"), None, 70),
        (de_tabla("Plazo de entrega en días"), None, 70),
        (de_reorden("Piezas a pedir"), None, 65),
        (de_reorden("Valor a comprar"), "Valor a comprar en USD", 80),
    ]


def formato_tabla_propuesta(columnas: list[tuple[Campo, str | None, int]], estado: Campo) -> dict:
    """Formato de la tabla: anchos fijos, ajuste de texto y fondo de Estado por medida.

    Args:
        columnas: Columnas de la tabla con su ancho.
        estado: Columna Estado.

    Returns:
        Objetos de formato del visual tableEx.
    """
    return {
        "columnWidth": [
            {
                "properties": {"value": numero(ancho)},
                "selector": {"metadata": referencia_consulta(campo)},
            }
            for campo, _, ancho in columnas
        ],
        "columnHeaders": propiedades(
            wordWrap=SI,
            autoSizeColumnWidth=NO,
            fontFamily=literal_texto(FUENTE),
            fontSize=numero(9),
            bold=SI,
            fontColor=color(TEXTO),
            backColor=color(FONDO),
        ),
        "values": [
            {
                "properties": {
                    "wordWrap": SI,
                    "fontFamily": literal_texto(FUENTE),
                    "fontSize": numero(9),
                    "fontColor": color(TEXTO),
                }
            },
            {
                "properties": {"backColor": color(de_reorden("Color estado"))},
                "selector": {
                    "data": [{"dataViewWildcard": {"matchingOption": 1}}],
                    "metadata": referencia_consulta(estado),
                },
            },
        ],
        "grid": propiedades(gridVertical=NO, gridHorizontalColor=color(BORDE)),
    }


def agregar_tabla_propuesta(pagina: Pagina, estado: Campo) -> None:
    """Agrega la tabla Propuesta de compra.

    Args:
        pagina: Página de inventario.
        estado: Columna Estado.
    """
    columnas = columnas_propuesta()
    pagina.agregar(
        "propuesta_compra",
        "tableEx",
        (MARGEN, 492, 1248, 212),
        {"Values": [(campo, visible) if visible else campo for campo, visible, _ in columnas]},
        objetos=formato_tabla_propuesta(columnas, estado),
        contenedor={**tarjeta_blanca(), **formato_titulo(de_reorden("Título propuesta"))},
        # Críticos primero; dentro de cada estado, el que se acaba antes arriba.
        orden=[(estado, "Ascending"), (columna("fact_reorden", "Días de cobertura"), "Ascending")],
    )


def pagina_inventario() -> Pagina:
    """Construye la página de inventario y reorden.

    Returns:
        Página con encabezado, 5 KPI, 3 gráficas y la tabla Propuesta de compra.
    """
    pagina = Pagina("inventario", "Inventario y reorden")
    agregar_encabezado(
        pagina,
        "Foto de inventario MB52 al 31/01/2018 contra parámetros del maestro.",
        [
            ("filtro_abc", columna("dim_material", "Clase ABC"), "Clase ABC"),
            ("filtro_pais", columna("dim_proveedor", "País"), "País proveedor"),
        ],
    )
    estado = columna("fact_reorden", "Estado")
    agregar_kpis_inventario(pagina)
    agregar_graficas_inventario(pagina, estado)
    agregar_tabla_propuesta(pagina, estado)
    return pagina
