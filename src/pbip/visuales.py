"""Construcción de visuales PBIR: la clase Pagina y sus tarjetas KPI y gráficas."""

from config import AZUL, BORDE, FUENTE, GRIS_TEXTO, TEXTO
from pbip.formato import (
    NO,
    SI,
    Campo,
    booleano,
    color,
    formato_titulo,
    literal_texto,
    numero,
    propiedades,
    proyeccion,
    sin_relleno,
    sin_tarjeta,
    tarjeta_blanca,
)

URL_ESQUEMAS = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition"
ESQUEMA_VISUAL = f"{URL_ESQUEMAS}/visualContainer/1.4.0/schema.json"
PAGINAS = [
    ("retrasos", "Retrasos de entrega", "Retrasos"),
    ("inventario", "Inventario y reorden", "Inventario"),
]
ANCHO_PAGINA, ALTO_PAGINA = 1280, 720
ALTO_BARRA = 76
Y_KPI, ALTO_KPI = 92, 112
Y_FILA_GRAFICAS = 220
MARGEN = 16


def construir_visual(
    tipo: str,
    roles: dict[str, list] | None,
    objetos: dict | None,
    contenedor: dict | None,
    orden: list[tuple[Campo, str]] | None,
) -> dict:
    """Arma el objeto "visual" de PBIR: tipo, consulta, orden y formato.

    Args:
        tipo: Tipo de visual de Power BI (card, slicer, tableEx...).
        roles: Campos por rol de datos; cuadros de texto, formas y botones no tienen.
        objetos: Formato del visual.
        contenedor: Formato del contenedor; por defecto, tarjeta blanca.
        orden: Lista de (campo, "Ascending" | "Descending").

    Returns:
        Objeto visual.
    """
    visual = {"visualType": tipo, "drillFilterOtherVisuals": True}
    if roles:
        visual["query"] = {
            "queryState": {
                rol: {"projections": [proyeccion(campo) for campo in campos]}
                for rol, campos in roles.items()
            }
        }
    if orden:
        visual["query"]["sortDefinition"] = {
            "sort": [{"field": campo, "direction": sentido} for campo, sentido in orden],
            "isDefaultSort": True,
        }
    if objetos:
        visual["objects"] = objetos
    visual["visualContainerObjects"] = contenedor if contenedor is not None else tarjeta_blanca()
    return visual


def objetos_grafica(
    puntos: list[dict] | None, etiquetas: bool, ajustes_eje: dict | None, extra: dict | None
) -> dict:
    """Formato de una gráfica con poco ruido: etiquetas de datos y sin eje de valores.

    El eje de valores se oculta porque las etiquetas ya dicen el número.

    Args:
        puntos: Colores por valor; por defecto, todo azul.
        etiquetas: Si muestra etiquetas de datos.
        ajustes_eje: Propiedades que se agregan al eje de categorías.
        extra: Objetos de formato que reemplazan o se agregan a los de base.

    Returns:
        Objetos de formato de la gráfica.
    """
    return {
        "dataPoint": puntos or [{"properties": {"fill": color(AZUL)}}],
        "labels": propiedades(
            show=booleano(etiquetas),
            fontSize=numero(9),
            color=color(TEXTO),
            fontFamily=literal_texto(FUENTE),
        ),
        "valueAxis": propiedades(
            show=NO,
            gridlineShow=NO,
            gridlineColor=color(BORDE),
            gridlineStyle=literal_texto("dotted"),
            fontSize=numero(9),
            labelColor=color(GRIS_TEXTO),
            fontFamily=literal_texto(FUENTE),
            showAxisTitle=NO,
        ),
        "categoryAxis": propiedades(
            fontSize=numero(9),
            labelColor=color(GRIS_TEXTO),
            fontFamily=literal_texto(FUENTE),
            gridlineShow=NO,
            showAxisTitle=NO,
            **(ajustes_eje or {}),
        ),
        **(extra or {}),
    }


class Pagina:
    """Acumula los visuales de una página; el orden de alta define z y tabOrder."""

    def __init__(self, nombre: str, titulo: str) -> None:
        """Crea una página vacía.

        Args:
            nombre: Nombre interno de la página.
            titulo: Título visible.
        """
        self.nombre = nombre
        self.titulo = titulo
        self.visuales: dict[str, dict] = {}

    def agregar(
        self,
        nombre: str,
        tipo: str,
        posicion: tuple[int, int, int, int],
        roles: dict[str, list] | None = None,
        objetos: dict | None = None,
        contenedor: dict | None = None,
        orden: list[tuple[Campo, str]] | None = None,
    ) -> None:
        """Agrega un visual a la página.

        Args:
            nombre: Nombre interno del visual.
            tipo: Tipo de visual de Power BI (card, slicer, tableEx...).
            posicion: (x, y, ancho, alto) en píxeles.
            roles: Campos por rol de datos.
            objetos: Formato del visual.
            contenedor: Formato del contenedor; por defecto, tarjeta blanca.
            orden: Lista de (campo, "Ascending" | "Descending").
        """
        x, y, ancho, alto = posicion
        capa = len(self.visuales) * 1000
        self.visuales[nombre] = {
            "$schema": ESQUEMA_VISUAL,
            "name": nombre,
            "position": {
                "x": x,
                "y": y,
                "z": capa,
                "height": alto,
                "width": ancho,
                "tabOrder": capa,
            },
            "visual": construir_visual(tipo, roles, objetos, contenedor, orden),
        }

    def kpi(
        self,
        nombre: str,
        x: int,
        ancho: int,
        valor: Campo,
        etiqueta: str,
        contexto: Campo,
        color_valor: str | Campo,
        color_contexto: str | Campo,
    ) -> None:
        """Agrega una tarjeta KPI: etiqueta, valor grande y una línea de contexto.

        La línea de contexto (meta o referencia con su indicador ✓ / ▲ / ●) es una
        segunda tarjeta superpuesta en la parte baja de la primera.

        Args:
            nombre: Nombre interno del visual.
            x: Posición horizontal.
            ancho: Ancho de la tarjeta.
            valor: Medida del KPI.
            etiqueta: Texto sobre el valor.
            contexto: Medida con el texto de contexto.
            color_valor: Color del valor, fijo o dinámico.
            color_contexto: Color del contexto, fijo o dinámico.
        """
        self._agregar_valor_kpi(nombre, x, ancho, valor, etiqueta, color_valor)
        self._agregar_contexto_kpi(f"{nombre}_contexto", x, ancho, contexto, color_contexto)

    def _agregar_valor_kpi(
        self,
        nombre: str,
        x: int,
        ancho: int,
        valor: Campo,
        etiqueta: str,
        color_valor: str | Campo,
    ) -> None:
        """Tarjeta blanca con la etiqueta arriba y el valor grande en color."""
        self.agregar(
            nombre,
            "card",
            (x, Y_KPI, ancho, ALTO_KPI),
            {"Values": [valor]},
            objetos={
                "labels": propiedades(
                    fontSize=numero(22),
                    color=color(color_valor),
                    fontFamily=literal_texto(FUENTE),
                    bold=SI,
                ),
                "categoryLabels": propiedades(show=NO),
            },
            contenedor={
                **tarjeta_blanca(),
                **formato_titulo(etiqueta, GRIS_TEXTO, 10, False),
                "padding": propiedades(
                    top=numero(8), bottom=numero(30), left=numero(12), right=numero(12)
                ),
            },
        )

    def _agregar_contexto_kpi(
        self, nombre: str, x: int, ancho: int, contexto: Campo, color_contexto: str | Campo
    ) -> None:
        """Línea de contexto superpuesta en la parte baja de la tarjeta KPI."""
        self.agregar(
            nombre,
            "card",
            (x + 12, Y_KPI + ALTO_KPI - 34, ancho - 24, 28),
            {"Values": [contexto]},
            objetos={
                "labels": propiedades(
                    fontSize=numero(9),
                    color=color(color_contexto),
                    fontFamily=literal_texto(FUENTE),
                ),
                "categoryLabels": propiedades(show=NO),
            },
            contenedor={**sin_tarjeta(), **sin_relleno()},
        )

    def grafica(
        self,
        nombre: str,
        tipo: str,
        posicion: tuple[int, int, int, int],
        categoria: Campo,
        valor: Campo | tuple[Campo, str],
        titulo: Campo,
        puntos: list[dict] | None = None,
        orden: list[tuple[Campo, str]] | None = None,
        etiquetas: bool = True,
        ajustes_eje: dict | None = None,
        extra: dict | None = None,
    ) -> None:
        """Agrega una gráfica de barras, columnas o línea en una tarjeta blanca.

        Args:
            nombre: Nombre interno del visual.
            tipo: clusteredBarChart, clusteredColumnChart o lineChart.
            posicion: (x, y, ancho, alto) en píxeles.
            categoria: Columna del eje de categorías.
            valor: Medida del eje de valores.
            titulo: Medida con el título dinámico.
            puntos: Colores por valor; por defecto, todo azul.
            orden: Orden del visual.
            etiquetas: Si muestra etiquetas de datos.
            ajustes_eje: Propiedades que se agregan al eje de categorías, por ejemplo
                más espacio para los nombres.
            extra: Objetos de formato que reemplazan o se agregan a los de base.
        """
        self.agregar(
            nombre,
            tipo,
            posicion,
            {"Category": [categoria], "Y": [valor]},
            objetos=objetos_grafica(puntos, etiquetas, ajustes_eje, extra),
            orden=orden,
            contenedor={**tarjeta_blanca(), **formato_titulo(titulo)},
        )
