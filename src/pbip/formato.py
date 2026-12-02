"""Piezas de formato de PBIR: literales, colores, campos y contenedores de visuales.

PBIR guarda cada propiedad de formato como una expresión (literal, color o medida);
estas funciones las arman para que los visuales se lean como formato y no como JSON.
"""

from typing import Any

from config import AZUL, BLANCO, BORDE, FUENTE, GRIS_TEXTO, TEXTO

Medida = tuple  # (nombre, expresión DAX, formato[, carpeta])


Campo = dict[str, Any]  # referencia a una columna o medida en el formato de PBIR


# Piezas de formato del reporte (PBIR)
def medida(tabla: str, nombre: str) -> Campo:
    """Referencia a una medida.

    Args:
        tabla: Tabla de la medida.
        nombre: Nombre de la medida.

    Returns:
        Campo PBIR.
    """
    return {"Measure": {"Expression": {"SourceRef": {"Entity": tabla}}, "Property": nombre}}


def columna(tabla: str, nombre: str) -> Campo:
    """Referencia a una columna.

    Args:
        tabla: Tabla de la columna.
        nombre: Nombre de la columna.

    Returns:
        Campo PBIR.
    """
    return {"Column": {"Expression": {"SourceRef": {"Entity": tabla}}, "Property": nombre}}


def literal(valor: str) -> dict:
    """Valor literal de una propiedad de formato.

    Args:
        valor: Valor en la sintaxis de PBIR.

    Returns:
        Expresión literal.
    """
    return {"expr": {"Literal": {"Value": valor}}}


def literal_texto(valor: str) -> dict:
    """Texto literal, entre comillas simples y con las comillas internas escapadas.

    Args:
        valor: Texto.

    Returns:
        Expresión literal.
    """
    return literal("'" + valor.replace("'", "''") + "'")


def numero(valor: float) -> dict:
    """Número literal (sufijo D de PBIR).

    Args:
        valor: Número.

    Returns:
        Expresión literal.
    """
    return literal(f"{valor}D")


def entero(valor: int) -> dict:
    """Entero literal (sufijo L de PBIR), para propiedades de tipo integer.

    Args:
        valor: Número entero.

    Returns:
        Expresión literal.
    """
    return literal(f"{valor}L")


SI, NO = literal("true"), literal("false")


# Eje de nombres en las gráficas de proveedores: Power BI reserva por defecto 25 % del
# ancho y corta los nombres. El nombre corto más largo mide 102 px en Segoe UI 9 pt;
# 30 % de una gráfica de 408 px son ~122 px.
ESPACIO_NOMBRES_PROVEEDOR = {"maxMarginFactor": entero(30)}


def booleano(valor: bool) -> dict:
    """Booleano literal.

    Args:
        valor: Verdadero o falso.

    Returns:
        SI o NO.
    """
    return SI if valor else NO


def color(valor: str | Campo) -> dict:
    """Color fijo ("#RRGGBB") o dinámico (una medida que devuelve el color).

    Args:
        valor: Color hexadecimal o campo de una medida.

    Returns:
        Objeto de color de PBIR.
    """
    if isinstance(valor, str):
        return {"solid": {"color": literal_texto(valor)}}
    return {"solid": {"color": {"expr": valor}}}


def propiedades(**valores: Any) -> list[dict]:
    """Objeto de formato con un solo bloque de propiedades.

    Args:
        **valores: Propiedades y sus valores.

    Returns:
        Lista con el bloque de propiedades.
    """
    return [{"properties": valores}]


def colores_por_valor(
    campo: Campo, colores: dict[str, str], defecto: str | None = None
) -> list[dict]:
    """Colores por valor de categoría para dataPoint; el bloque sin selector es el color base.

    Args:
        campo: Columna de la categoría.
        colores: Color por valor.
        defecto: Color del resto de valores.

    Returns:
        Bloques de dataPoint.
    """
    puntos = [{"properties": {"fill": color(defecto)}}] if defecto else []
    for valor, hexadecimal in colores.items():
        comparacion = {
            "ComparisonKind": 0,  # igual a
            "Left": campo,
            "Right": {"Literal": {"Value": f"'{valor}'"}},
        }
        puntos.append(
            {
                "properties": {"fill": color(hexadecimal)},
                "selector": {"data": [{"scopeId": {"Comparison": comparacion}}]},
            }
        )
    return puntos


def colores_por_medida(medida_color: Campo) -> list[dict]:
    """Color de cada barra según una medida que devuelve el color (formato condicional).

    Args:
        medida_color: Medida que devuelve "#RRGGBB".

    Returns:
        Bloques de dataPoint: color base y regla para todas las barras.
    """
    return [
        {"properties": {"fill": color(AZUL)}},
        {
            "properties": {"fill": color(medida_color)},
            "selector": {"data": [{"dataViewWildcard": {"matchingOption": 1}}]},
        },
    ]


def tarjeta_blanca(radio: int = 10, sombra: bool = True) -> dict:
    """Contenedor con fondo blanco, borde gris claro redondeado y sombra suave.

    Args:
        radio: Radio del borde.
        sombra: Si lleva sombra.

    Returns:
        Objetos de contenedor.
    """
    return {
        "background": propiedades(show=SI, color=color(BLANCO), transparency=numero(0)),
        "border": propiedades(show=SI, color=color(BORDE), radius=numero(radio), width=numero(1)),
        "dropShadow": propiedades(
            show=booleano(sombra),
            preset=literal_texto("Custom"),
            position=literal_texto("Outer"),
            color=color("#000000"),
            transparency=numero(88),
            shadowBlur=numero(12),
            shadowDistance=numero(2),
            shadowSpread=numero(0),
            angle=numero(90),
        ),
    }


def sin_tarjeta() -> dict:
    """Contenedor transparente, sin borde, sombra ni iconos.

    Returns:
        Objetos de contenedor.
    """
    return {
        "background": propiedades(show=NO),
        "border": propiedades(show=NO),
        "dropShadow": propiedades(show=NO),
        "visualHeader": propiedades(show=NO),
    }


def sin_relleno() -> dict:
    """Padding cero del contenedor.

    Returns:
        Objeto padding.
    """
    return {
        "padding": propiedades(top=numero(0), bottom=numero(0), left=numero(0), right=numero(0))
    }


def formato_titulo(
    contenido: str | Campo, tono: str = TEXTO, tamano: int = 11, negrita: bool = True
) -> dict:
    """Título del contenedor: texto fijo o una medida (título dinámico).

    Args:
        contenido: Texto o campo de una medida.
        tono: Color del texto.
        tamano: Tamaño de letra.
        negrita: Si va en negritas.

    Returns:
        Objeto title.
    """
    valor = literal_texto(contenido) if isinstance(contenido, str) else {"expr": contenido}
    return {
        "title": propiedades(
            show=SI,
            text=valor,
            fontFamily=literal_texto(FUENTE),
            fontSize=numero(tamano),
            bold=booleano(negrita),
            fontColor=color(tono),
            titleWrap=SI,
        )
    }


def proyeccion(campo: Campo | tuple[Campo, str]) -> dict:
    """Proyección de un campo en un visual.

    Args:
        campo: Campo, o tupla (campo, texto visible). El texto visible cambia solo la
            etiqueta en ese visual, sin renombrar la medida o columna del modelo.

    Returns:
        Proyección PBIR.
    """
    campo, visible = campo if isinstance(campo, tuple) else (campo, None)
    tipo = "Measure" if "Measure" in campo else "Column"
    tabla = campo[tipo]["Expression"]["SourceRef"]["Entity"]
    propiedad = campo[tipo]["Property"]
    resultado = {"field": campo, "queryRef": f"{tabla}.{propiedad}", "nativeQueryRef": propiedad}
    if visible:
        resultado["displayName"] = visible
    return resultado


def referencia_consulta(campo: Campo) -> str:
    """Devuelve el queryRef de un campo, que usan los selectores de formato por columna.

    Args:
        campo: Campo PBIR.

    Returns:
        queryRef, por ejemplo "fact_reorden.Estado".
    """
    return proyeccion(campo)["queryRef"]


def linea_referencia(
    numero_linea: int,
    valor: float,
    nombre: str,
    color_linea: str = BORDE,
    estilo: str = "dotted",
    posicion_horizontal: str = "left",
    posicion_vertical: str = "above",
) -> dict:
    """Línea de referencia constante del eje de valores, con su nombre como etiqueta.

    Args:
        numero_linea: Número de la línea dentro del visual (1, 2, 3...).
        valor: Valor del eje donde va la línea.
        nombre: Texto de la etiqueta.
        color_linea: Color de la línea.
        estilo: "dotted", "dashed" o "solid".
        posicion_horizontal: Lado de la etiqueta: "left" o "right".
        posicion_vertical: Altura de la etiqueta: "above" (arriba) o "under" (abajo).

    Returns:
        Bloque de y1AxisReferenceLine.
    """
    return {
        "properties": {
            "show": SI,
            "value": numero(valor),
            "displayName": literal_texto(nombre),
            "lineColor": color(color_linea),
            "style": literal_texto(estilo),
            "width": numero(1),
            "position": literal_texto("back"),
            "dataLabelShow": SI,
            "dataLabelText": literal_texto("Name"),
            "dataLabelColor": color(GRIS_TEXTO),
            "dataLabelHorizontalPosition": literal_texto(posicion_horizontal),
            "dataLabelVerticalPosition": literal_texto(posicion_vertical),
        },
        "selector": {"id": str(numero_linea)},
    }


def lineas_referencia_eje(valores: list[float]) -> list[dict]:
    """Líneas de referencia punteadas con etiqueta, usadas como marcas del eje Y.

    Power BI no permite fijar el intervalo del eje, así que se ocultan sus etiquetas
    automáticas y se dibuja una línea con su etiqueta en cada valor.

    Args:
        valores: Valores del eje donde va una marca.

    Returns:
        Bloques de y1AxisReferenceLine.
    """
    return [
        linea_referencia(indice + 1, valor, f"{valor:.0%}") for indice, valor in enumerate(valores)
    ]
