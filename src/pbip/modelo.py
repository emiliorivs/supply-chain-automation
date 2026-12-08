"""Modelo semántico en TMDL: tablas, columnas, particiones, relaciones y parámetros.

Las tablas y columnas salen de las vistas de rpt (esquema.VISTAS) y las medidas de
pbip.medidas.
"""

import json
import re
import uuid

from esquema import ESQUEMA_RPT, VISTAS, columnas_vista, relaciones_vistas
from pbip.medidas import MEDIDAS

# GUIDs deterministas: el mismo nombre genera siempre el mismo GUID, así regenerar
# el proyecto no ensucia el diff en git.
NAMESPACE_GUID = uuid.UUID("6f1c2a52-8d0e-4b8a-9a77-3c5d2e1f0b11")


# Tipo del esquema -> (dataType TMDL, tipo Power Query, formato, summarizeBy).
TIPOS_TMDL = {
    "texto": ("string", "type text", None, "none"),
    "id": ("int64", "Int64.Type", "0", "none"),
    "entero": ("int64", "Int64.Type", "#,0", "sum"),
    "decimal": ("double", "type number", "#,0.00", "sum"),
    "fecha": ("dateTime", "type date", "dd/mm/yyyy", "none"),
}


# Columnas de texto que se ordenan por otra columna y no alfabéticamente.
ORDENAR_POR = {
    ("dim_modo_envio", "Modo de envío"): "Orden del modo",
    ("fact_reorden", "Estado"): "Orden del estado",
}


# Llaves foráneas y columnas técnicas se ocultan: el usuario filtra por dimensiones.
OCULTAS = {
    "fact_pedidos": {"Material", "ID Región", "ID Modo", "Fecha pedido"},
    "fact_inventario": {"Material", "Proveedor"},
    "fact_reorden": {"Material", "Proveedor", "Orden del estado"},
    "fact_entradas_mercancia": {"Material", "Proveedor"},
    "dim_region": {"ID Región"},
    "dim_modo_envio": {"ID Modo", "Orden del modo"},
}


# Columnas de días que no tiene sentido sumar: salen con "No resumir". Se marcan como
# elegidas por el usuario (SummarizationSetBy = User) para que Power BI Desktop no las
# vuelva a poner en suma al refrescar el esquema.
SIN_RESUMIR = {
    "fact_reorden": {
        "Días de cobertura",
        "Plazo de entrega en días",
        "Retraso del proveedor en días",
        "Lead time efectivo en días",
    },
    "fact_pedidos": {"Retraso en días"},
    "fact_entradas_mercancia": {"Días de retraso"},
}


# Carpetas de medidas auxiliares de presentación: se ocultan al usuario final.
CARPETAS_OCULTAS = {"Formato", "Textos"}


def guid(*partes: str) -> str:
    """Genera un GUID determinista a partir de un nombre.

    Args:
        *partes: Partes del nombre, por ejemplo tabla y columna.

    Returns:
        GUID en texto.
    """
    return str(uuid.uuid5(NAMESPACE_GUID, "/".join(partes)))


def nombre_tmdl(nombre: str) -> str:
    """Pone un nombre entre comillas simples si TMDL lo exige (espacios o acentos).

    Args:
        nombre: Nombre de tabla, columna o medida.

    Returns:
        Nombre listo para TMDL.
    """
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", nombre):
        return nombre
    return "'" + nombre.replace("'", "''") + "'"


# Modelo semántico (TMDL)
def consulta_power_query(tabla: str, columnas: dict[str, str]) -> list[str]:
    """Genera la consulta de Power Query que lee la vista de rpt de una tabla.

    Power BI lee de las vistas y no de las tablas de dw: así el modelo solo trae las
    columnas del tablero, con nombres claros. Seleccionar columnas y fijar tipos se
    traduce a un SELECT (plegado de consultas), así el trabajo lo hace SQL Server.

    Args:
        tabla: Nombre de la tabla en el modelo (fact_* o dim_*).
        columnas: Columnas de la vista y sus tipos.

    Returns:
        Líneas de la consulta M.
    """
    vista = VISTAS[tabla][0]
    nombres = ", ".join(f'"{columna}"' for columna in columnas)
    tipos = ", ".join(f'{{"{c}", {TIPOS_TMDL[t][1]}}}' for c, t in columnas.items())
    return [
        "let",
        "    Origen = Sql.Database(Servidor, BaseDatos),",
        f'    Datos = Origen{{[Schema = "{ESQUEMA_RPT}", Item = "{vista}"]}}[Data],',
        f"    Columnas = Table.SelectColumns(Datos, {{{nombres}}}),",
        f"    Tipos = Table.TransformColumnTypes(Columnas, {{{tipos}}})",
        "in",
        "    Tipos",
    ]


def en_una_linea(dax: str) -> str:
    """Junta en una sola línea un DAX escrito en varias líneas para leerlo; TMDL lo pide así.

    Args:
        dax: Expresión DAX.

    Returns:
        Expresión en una línea.
    """
    return " ".join(dax.split())


def lineas_medidas(tabla: str) -> list[str]:
    """Genera la definición TMDL de las medidas de una tabla.

    Args:
        tabla: Nombre de la tabla.

    Returns:
        Líneas TMDL.
    """
    lineas = []
    for nombre, expresion, formato, *carpeta in MEDIDAS.get(tabla, []):
        carpeta = carpeta[0] if carpeta else None
        lineas.append(f"\tmeasure {nombre_tmdl(nombre)} = {en_una_linea(expresion)}")
        if formato:
            lineas.append(f"\t\tformatString: {formato}")
        if carpeta in CARPETAS_OCULTAS:
            lineas.append("\t\tisHidden")
        if carpeta:
            lineas.append(f"\t\tdisplayFolder: {carpeta}")
        lineas += [f"\t\tlineageTag: {guid(tabla, 'medida', nombre)}", ""]
    return lineas


def tabla_actualizacion_tmdl() -> str:
    """Genera la tabla calculada con NOW(), que guarda la fecha del último refresco.

    Returns:
        Contenido TMDL de la tabla info_actualizacion.
    """
    tabla, columna = "info_actualizacion", "Fecha actualización"
    return "\n".join(
        [
            f"table {tabla}",
            f"\tlineageTag: {guid(tabla)}",
            "",
            *lineas_medidas(tabla),
            f"\tcolumn {nombre_tmdl(columna)}",
            "\t\tdataType: dateTime",
            "\t\tisHidden",
            "\t\tformatString: General Date",
            f"\t\tlineageTag: {guid(tabla, columna)}",
            "\t\tsummarizeBy: none",
            "\t\tisNameInferred",
            f"\t\tsourceColumn: [{columna}]",
            "",
            "\t\tannotation SummarizationSetBy = Automatic",
            "",
            f"\tpartition {tabla} = calculated",
            "\t\tmode: import",
            f'\t\tsource = ROW("{columna}", NOW())',
            "",
        ]
    )


def lineas_columna(tabla: str, columna: str, tipo: str) -> list[str]:
    """Genera la definición TMDL de una columna.

    Args:
        tabla: Nombre de la tabla.
        columna: Nombre de la columna.
        tipo: Tipo del esquema.

    Returns:
        Líneas TMDL.
    """
    tipo_dato, _, formato, resumen = TIPOS_TMDL[tipo]
    fijado_por = "Automatic"
    if columna in SIN_RESUMIR.get(tabla, set()):
        resumen, fijado_por = "none", "User"
    lineas = [f"\tcolumn {nombre_tmdl(columna)}", f"\t\tdataType: {tipo_dato}"]
    if (tabla, columna) == ("dim_calendario", "Fecha"):
        lineas.append("\t\tisKey")
    if columna in OCULTAS.get(tabla, set()):
        lineas.append("\t\tisHidden")
    if formato:
        lineas.append(f"\t\tformatString: {formato}")
    lineas += [
        f"\t\tlineageTag: {guid(tabla, columna)}",
        f"\t\tsummarizeBy: {resumen}",
        f"\t\tsourceColumn: {columna}",
    ]
    if (tabla, columna) in ORDENAR_POR:
        lineas.append(f"\t\tsortByColumn: {nombre_tmdl(ORDENAR_POR[(tabla, columna)])}")
    lineas += ["", f"\t\tannotation SummarizationSetBy = {fijado_por}", ""]
    if tipo == "fecha":
        lineas += ["\t\tannotation UnderlyingDateTimeDataType = Date", ""]
    return lineas


def tabla_tmdl(tabla: str, columnas: dict[str, str]) -> str:
    """Genera la definición TMDL de una tabla: medidas, columnas y partición.

    Args:
        tabla: Nombre de la tabla.
        columnas: Columnas y tipos del esquema.

    Returns:
        Contenido TMDL de la tabla.
    """
    lineas = [f"table {nombre_tmdl(tabla)}", f"\tlineageTag: {guid(tabla)}"]
    if tabla == "dim_calendario":
        lineas.append("\tdataCategory: Time")  # la marca como tabla de fechas
    lineas.append("")
    lineas += lineas_medidas(tabla)
    for columna, tipo in columnas.items():
        lineas += lineas_columna(tabla, columna, tipo)
    lineas += [f"\tpartition {nombre_tmdl(tabla)} = m", "\t\tmode: import", "\t\tsource ="]
    lineas += ["\t\t\t\t" + linea for linea in consulta_power_query(tabla, columnas)]
    lineas += ["", "\tannotation PBI_ResultType = Table", ""]
    return "\n".join(lineas)


def modelo_tmdl() -> str:
    """Genera model.tmdl.

    Returns:
        Contenido de model.tmdl.
    """
    orden_consultas = json.dumps(["Servidor", "BaseDatos", *VISTAS], ensure_ascii=False)
    return "\n".join(
        [
            "model Model",
            "\tculture: es-MX",
            "\tdefaultPowerBIDataSourceVersion: powerBI_V3",
            "\tsourceQueryCulture: es-MX",
            "\tdataAccessOptions",
            "\t\tlegacyRedirects",
            "\t\treturnErrorValuesAsNull",
            "",
            # Sin tablas de fecha automáticas: el modelo ya tiene dim_calendario.
            "annotation __PBI_TimeIntelligenceEnabled = 0",
            "",
            f"annotation PBI_QueryOrder = {orden_consultas}",
            "",
            *[f"ref table {nombre_tmdl(tabla)}" for tabla in VISTAS],
            "ref table info_actualizacion",
            "",
        ]
    )


def relaciones_tmdl() -> str:
    """Genera relationships.tmdl con las relaciones de esquema.py entre tablas con vista.

    Returns:
        Contenido de relationships.tmdl.
    """
    lineas = []
    for hecho, columna, dimension, columna_dimension in relaciones_vistas():
        lineas += [
            f"relationship {guid('rel', hecho, columna, dimension)}",
            f"\tfromColumn: {nombre_tmdl(hecho)}.{nombre_tmdl(columna)}",
            f"\ttoColumn: {nombre_tmdl(dimension)}.{nombre_tmdl(columna_dimension)}",
            "",
        ]
    return "\n".join(lineas)


def archivos_modelo() -> dict[str, str]:
    """Genera todos los archivos TMDL del modelo, salvo los parámetros de conexión.

    Returns:
        Diccionario {ruta relativa: contenido}.
    """
    archivos = {
        "database.tmdl": "database\n\tcompatibilityLevel: 1550\n",
        "model.tmdl": modelo_tmdl(),
        "relationships.tmdl": relaciones_tmdl(),
    }
    for tabla in VISTAS:
        archivos[f"tables/{tabla}.tmdl"] = tabla_tmdl(tabla, columnas_vista(tabla))
    archivos["tables/info_actualizacion.tmdl"] = tabla_actualizacion_tmdl()
    return archivos


def columnas_modelo() -> dict[str, set[str]]:
    """Columnas que tendrá cada tabla del modelo.

    Returns:
        Diccionario {tabla: nombres de columna}.
    """
    columnas = {tabla: set(columnas_vista(tabla)) for tabla in VISTAS}
    columnas["info_actualizacion"] = {"Fecha actualización"}
    return columnas


def parametros_conexion(servidor: str, base: str) -> str:
    """Genera los parámetros Servidor y BaseDatos de Power Query.

    Para apuntar a otro servidor basta con cambiarlos; no hay que tocar ninguna consulta.

    Args:
        servidor: Instancia de SQL Server.
        base: Base de datos.

    Returns:
        Contenido de expressions.tmdl.
    """
    lineas = []
    for nombre, valor in (("Servidor", servidor), ("BaseDatos", base)):
        valor = valor.replace('"', '""')
        lineas += [
            f'expression {nombre} = "{valor}" meta [IsParameterQuery = true, '
            f'Type = "Text", IsParameterQueryRequired = true]',
            f"\tlineageTag: {guid(nombre)}",
            "",
            "\tannotation PBI_ResultType = Text",
            "",
        ]
    return "\n".join(lineas)
