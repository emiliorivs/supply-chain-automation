"""Archivos PBIR del reporte y validación de que todo lo que usan exista en el modelo."""

import re

from config import FONDO
from pbip.formato import color, numero, propiedades
from pbip.medidas import MEDIDAS
from pbip.modelo import OCULTAS, ORDENAR_POR, columnas_modelo
from pbip.tema import ARCHIVO_TEMA
from pbip.visuales import ALTO_PAGINA, ANCHO_PAGINA, URL_ESQUEMAS, Pagina


def archivos_reporte(paginas: list[Pagina]) -> dict[str, dict]:
    """Genera los archivos PBIR del reporte: metadatos, páginas y visuales.

    Args:
        paginas: Páginas del reporte, en orden.

    Returns:
        Diccionario {ruta relativa: contenido JSON}.
    """
    archivos = archivos_metadatos(paginas)
    for pagina in paginas:
        archivos[f"pages/{pagina.nombre}/page.json"] = pagina_json(pagina)
        for nombre, visual in pagina.visuales.items():
            archivos[f"pages/{pagina.nombre}/visuals/{nombre}/visual.json"] = visual
    return archivos


def archivos_metadatos(paginas: list[Pagina]) -> dict[str, dict]:
    """Versión, configuración del reporte con su tema y orden de las páginas.

    Args:
        paginas: Páginas del reporte, en orden.

    Returns:
        Diccionario {ruta relativa: contenido JSON}.
    """
    return {
        "version.json": {
            "$schema": f"{URL_ESQUEMAS}/versionMetadata/1.0.0/schema.json",
            "version": "2.0.0",
        },
        "report.json": {
            "$schema": f"{URL_ESQUEMAS}/report/1.2.0/schema.json",
            "themeCollection": {
                "customTheme": {
                    "name": ARCHIVO_TEMA,
                    "reportVersionAtImport": "5.59",
                    "type": "RegisteredResources",
                }
            },
            "layoutOptimization": "None",
            "resourcePackages": [
                {
                    "name": "RegisteredResources",
                    "type": "RegisteredResources",
                    "items": [{"name": ARCHIVO_TEMA, "path": ARCHIVO_TEMA, "type": "CustomTheme"}],
                }
            ],
        },
        "pages/pages.json": {
            "$schema": f"{URL_ESQUEMAS}/pagesMetadata/1.0.0/schema.json",
            "pageOrder": [pagina.nombre for pagina in paginas],
            "activePageName": paginas[0].nombre,
        },
    }


def pagina_json(pagina: Pagina) -> dict:
    """page.json de una página: tamaño 1280 × 720 y fondo gris muy claro.

    Args:
        pagina: Página del reporte.

    Returns:
        Contenido de page.json.
    """
    return {
        "$schema": f"{URL_ESQUEMAS}/page/1.3.0/schema.json",
        "name": pagina.nombre,
        "displayName": pagina.titulo,
        "displayOption": "FitToPage",
        "height": ALTO_PAGINA,
        "width": ANCHO_PAGINA,
        "objects": {
            "background": propiedades(color=color(FONDO), transparency=numero(0)),
            "outspace": propiedades(color=color(FONDO)),
        },
    }


def campos_en(objeto: object) -> list[tuple[str, str, str]]:
    """Busca todas las referencias a columnas y medidas dentro de un JSON de visual.

    Args:
        objeto: JSON (o parte) de un visual.

    Returns:
        Lista de (tipo "Column" o "Measure", tabla, nombre).
    """
    campos = []
    if isinstance(objeto, dict):
        for tipo in ("Column", "Measure"):
            if tipo in objeto and "Property" in objeto[tipo]:
                tabla = objeto[tipo]["Expression"]["SourceRef"]["Entity"]
                campos.append((tipo, tabla, objeto[tipo]["Property"]))
        for valor in objeto.values():
            campos += campos_en(valor)
    elif isinstance(objeto, list):
        for valor in objeto:
            campos += campos_en(valor)
    return campos


def validar_referencias(paginas: list["Pagina"]) -> None:
    """Comprueba que todo lo que usan el DAX y los visuales exista en el modelo.

    Las columnas vienen de las vistas de rpt; si alguien quita o renombra una columna
    en esquema.VISTAS, aquí falla con un mensaje claro en vez de romper el tablero
    dentro de Power BI Desktop.

    Args:
        paginas: Páginas del reporte ya construidas.

    Raises:
        ValueError: Con la lista de referencias que no existen.
    """
    columnas = columnas_modelo()
    medidas = {tabla: {medida[0] for medida in lista} for tabla, lista in MEDIDAS.items()}
    faltan = []
    for tabla, lista in MEDIDAS.items():
        for nombre, expresion, *_ in lista:
            for tabla_ref, columna in re.findall(r"\b(\w+)\[([^\]]+)\]", expresion):
                if columna not in columnas.get(tabla_ref, set()):
                    faltan.append(f"medida {tabla}[{nombre}] usa {tabla_ref}[{columna}]")
    for pagina in paginas:
        for nombre_visual, visual in pagina.visuales.items():
            for tipo, tabla, nombre in campos_en(visual):
                existentes = columnas if tipo == "Column" else medidas
                if nombre not in existentes.get(tabla, set()):
                    faltan.append(f"visual {pagina.nombre}/{nombre_visual} usa {tabla}[{nombre}]")
    for (tabla, columna), orden in ORDENAR_POR.items():
        if {columna, orden} - columnas.get(tabla, set()):
            faltan.append(f"ORDENAR_POR usa {tabla}[{columna}] ordenada por [{orden}]")
    for tabla, ocultas in OCULTAS.items():
        for columna in ocultas - columnas.get(tabla, set()):
            faltan.append(f"OCULTAS usa {tabla}[{columna}]")
    if faltan:
        raise ValueError(
            "Referencias a columnas o medidas que no existen en el modelo:\n" + "\n".join(faltan)
        )
