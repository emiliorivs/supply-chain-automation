"""Definición única del modelo estrella: tablas, columnas, tipos, llaves y relaciones.

preparar_tablas.py valida contra esta definición, cargar_sql.py crea con ella las
tablas en SQL Server y generar_pbip.py escribe con ella el modelo de Power BI. Por
eso los tres nunca se desincronizan.

Tipos: texto | id (entero que no se suma) | entero | decimal | fecha.
"""

import pandas as pd

ESQUEMA: dict[str, dict[str, str]] = {
    "fact_pedidos": {
        "ID Línea": "id",
        "ID Orden": "id",
        "Fecha pedido": "fecha",
        "Fecha envío": "fecha",
        "Material": "texto",
        "ID Región": "id",
        "ID Modo": "id",
        "Cantidad": "entero",
        "Ventas": "decimal",
        "Días programados": "entero",
        "Días reales": "entero",
        "Retraso (días)": "entero",
        "Tarde": "id",
        "Estado entrega": "texto",
        "Estado orden": "texto",
    },
    "fact_inventario": {
        "Material": "texto",
        "Proveedor": "texto",
        "Centro": "texto",
        "Almacén": "texto",
        "Libre utilización": "entero",
        "En control calidad": "entero",
        "Bloqueado": "entero",
        "Valor libre utiliz.": "decimal",
        "Valor en control calidad": "decimal",
        "Valor stock bloqueado": "decimal",
        "Fecha de reporte": "fecha",
    },
    "fact_reorden": {
        "Material": "texto",
        "Proveedor": "texto",
        "Estado": "texto",
        "Orden estado": "id",
        "Stock disponible": "entero",
        "En tránsito": "entero",
        "Posición inventario": "entero",
        "Stock seguridad": "entero",
        "Punto de reorden": "entero",
        "Lote mínimo": "entero",
        "Demanda diaria prom.": "decimal",
        "Días de cobertura": "decimal",
        "Riesgo de quiebre": "texto",
        "Cantidad sugerida": "entero",
        "Valor compra": "decimal",
        "Plazo entrega (días)": "entero",
        # Lead time efectivo = plazo del maestro + retraso promedio del proveedor (MB51).
        # Es el que usan el stock de seguridad y el punto de reorden.
        "Retraso proveedor (días)": "decimal",
        "Lead time efectivo (días)": "decimal",
        "Fecha llegada estimada": "fecha",
    },
    "fact_compras_abiertas": {
        "Documento compras": "texto",
        "Posición": "id",
        "Fecha documento": "fecha",
        "Fecha de entrega": "fecha",
        "Material": "texto",
        "Proveedor": "texto",
        "Cantidad de pedido": "entero",
        "Cantidad entregada": "entero",
        "Por entregar": "entero",
        "Precio neto": "decimal",
        "Valor por entregar": "decimal",
    },
    # Historial SIMULADO de entradas de mercancías (MB51): una fila por entrada.
    "fact_entradas_mercancia": {
        "Documento material": "texto",
        "Pedido": "texto",
        "Material": "texto",
        "Proveedor": "texto",
        "Cantidad": "entero",
        "Fecha pedido": "fecha",
        "Fecha prometida": "fecha",
        "Fecha entrada": "fecha",
        "Días de diferencia": "entero",
        "Días de retraso": "entero",
        "A tiempo": "id",
    },
    "dim_material": {
        "Material": "texto",
        "Descripción": "texto",
        "Categoría": "texto",
        "Departamento": "texto",
        "Clase ABC": "texto",
        "UMB": "texto",
        "Precio estándar": "decimal",
        "Product Card Id": "id",
    },
    "dim_proveedor": {
        "Proveedor": "texto",
        "Nombre proveedor": "texto",
        "Nombre corto": "texto",
        "País": "texto",
    },
    "dim_region": {
        "ID Región": "id",
        "Región": "texto",
        "Mercado": "texto",
    },
    "dim_modo_envio": {
        "ID Modo": "id",
        "Modo de envío": "texto",
        "Días prometidos": "id",
        "Orden modo": "id",
    },
    "dim_calendario": {
        "Fecha": "fecha",
        "Año": "id",
        "Trimestre": "texto",
        "Mes num": "id",
        "Mes": "texto",
        "Año-Mes": "texto",
        "Día semana num": "id",
        "Día semana": "texto",
    },
}

# Llave primaria de cada tabla: las columnas que identifican una fila.
LLAVES: dict[str, list[str]] = {
    "fact_pedidos": ["ID Línea"],
    "fact_inventario": ["Material", "Centro", "Almacén"],
    "fact_reorden": ["Material"],
    "fact_compras_abiertas": ["Documento compras", "Posición"],
    "fact_entradas_mercancia": ["Documento material"],
    "dim_material": ["Material"],
    "dim_proveedor": ["Proveedor"],
    "dim_region": ["ID Región"],
    "dim_modo_envio": ["ID Modo"],
    "dim_calendario": ["Fecha"],
}

# Relaciones muchos a uno: (hecho, columna, dimensión, columna de la dimensión).
RELACIONES: list[tuple[str, str, str, str]] = [
    ("fact_pedidos", "Material", "dim_material", "Material"),
    ("fact_pedidos", "ID Región", "dim_region", "ID Región"),
    ("fact_pedidos", "ID Modo", "dim_modo_envio", "ID Modo"),
    ("fact_pedidos", "Fecha pedido", "dim_calendario", "Fecha"),
    ("fact_inventario", "Material", "dim_material", "Material"),
    ("fact_inventario", "Proveedor", "dim_proveedor", "Proveedor"),
    ("fact_reorden", "Material", "dim_material", "Material"),
    ("fact_reorden", "Proveedor", "dim_proveedor", "Proveedor"),
    ("fact_compras_abiertas", "Material", "dim_material", "Material"),
    ("fact_compras_abiertas", "Proveedor", "dim_proveedor", "Proveedor"),
    ("fact_entradas_mercancia", "Material", "dim_material", "Material"),
    ("fact_entradas_mercancia", "Proveedor", "dim_proveedor", "Proveedor"),
]


def revisar_llaves(tablas: dict[str, pd.DataFrame]) -> list[str]:
    """Revisa que las llaves primarias no se repitan y que cada llave foránea exista.

    Se usa antes de escribir los CSV y antes de cargar SQL Server. SQL Server también
    rechazaría una llave rota, pero con un mensaje técnico; aquí se dice qué tabla,
    columna y valores fallan. Si una llave no existe, Power BI además agregaría una
    fila "(En blanco)" y los totales no cuadrarían.

    Args:
        tablas: Tablas del modelo estrella.

    Returns:
        Lista de problemas; vacía si todas las llaves cuadran.
    """
    problemas = []
    for tabla, llave in LLAVES.items():
        repetidas = tablas[tabla].duplicated(llave, keep=False)
        if repetidas.any():
            ejemplos = tablas[tabla].loc[repetidas, llave].head(3).to_dict("records")
            problemas.append(
                f"{tabla}: la llave primaria {' + '.join(llave)} se repite en "
                f"{int(repetidas.sum())} filas (ej. {ejemplos})"
            )
    for hecho, columna, dimension, columna_dimension in RELACIONES:
        faltan = set(tablas[hecho][columna].dropna()) - set(tablas[dimension][columna_dimension])
        if faltan:
            problemas.append(
                f"{hecho}.{columna}: {len(faltan)} valores no existen en "
                f"{dimension}.{columna_dimension} (ej. {sorted(map(str, faltan))[:3]})"
            )
    return problemas


DIMENSIONES = [tabla for tabla in ESQUEMA if tabla.startswith("dim_")]
HECHOS = [tabla for tabla in ESQUEMA if tabla.startswith("fact_")]

# Esquemas de SQL Server: raw = datos tal como llegan, dw = modelo estrella limpio,
# rpt = vistas que lee Power BI.
ESQUEMA_RAW, ESQUEMA_DW, ESQUEMA_RPT = "raw", "dw", "rpt"

# Vistas para Power BI: tabla de dw -> (nombre de la vista en rpt, columnas que usa el
# tablero). Solo se exponen esas columnas, así el modelo carga lo mínimo.
# fact_compras_abiertas no está aquí: el tablero usa el tránsito ya sumado en
# fact_reorden. Su vista está en VISTAS_SOLO_SQL.
VISTAS: dict[str, tuple[str, list[str]]] = {
    "fact_pedidos": (
        "pedidos",
        ["ID Orden", "Fecha pedido", "Material", "ID Región", "ID Modo", "Ventas",
         "Retraso (días)", "Tarde"],
    ),
    "fact_inventario": (
        "inventario",
        ["Material", "Proveedor", "Valor libre utiliz.", "Valor en control calidad",
         "Valor stock bloqueado"],
    ),
    "fact_reorden": (
        "reorden",
        ["Material", "Proveedor", "Estado", "Orden estado", "Stock disponible", "En tránsito",
         "Stock seguridad", "Punto de reorden", "Días de cobertura", "Riesgo de quiebre",
         "Cantidad sugerida", "Valor compra", "Plazo entrega (días)",
         "Retraso proveedor (días)", "Lead time efectivo (días)"],
    ),
    "fact_entradas_mercancia": (
        "entradas_mercancia",
        ["Material", "Proveedor", "Días de retraso", "A tiempo"],
    ),
    "dim_material": ("materiales", ["Material", "Descripción", "Categoría", "Clase ABC"]),
    "dim_proveedor": ("proveedores", ["Proveedor", "Nombre proveedor", "Nombre corto", "País"]),
    "dim_region": ("regiones", ["ID Región", "Región", "Mercado"]),
    "dim_modo_envio": ("modos_envio", ["ID Modo", "Modo de envío", "Orden modo"]),
    "dim_calendario": ("calendario", ["Fecha", "Año", "Año-Mes"]),
}  # fmt: skip

# Vistas de rpt que se crean en SQL Server pero NO entran al modelo de Power BI: las lee
# el agente del planner (src/agente). Mismo formato que VISTAS.
VISTAS_SOLO_SQL: dict[str, tuple[str, list[str]]] = {
    "fact_compras_abiertas": (
        "compras_abiertas",
        ["Documento compras", "Posición", "Material", "Proveedor", "Cantidad de pedido",
         "Por entregar", "Fecha documento", "Fecha de entrega"],
    ),
}  # fmt: skip

# Todas las vistas de rpt que crea cargar_sql.py.
VISTAS_SQL = VISTAS | VISTAS_SOLO_SQL

# Nombres claros en las vistas: sin paréntesis ni abreviaturas. Las columnas que no
# aparecen aquí conservan su nombre.
NOMBRES_EN_VISTAS = {
    "Retraso (días)": "Retraso en días",
    "Valor libre utiliz.": "Valor libre utilización",
    "Valor en control calidad": "Valor en control de calidad",
    "Orden estado": "Orden del estado",
    "Stock seguridad": "Stock de seguridad",
    "Valor compra": "Valor de compra",
    "Plazo entrega (días)": "Plazo de entrega en días",
    "Retraso proveedor (días)": "Retraso del proveedor en días",
    "Lead time efectivo (días)": "Lead time efectivo en días",
    "Orden modo": "Orden del modo",
    "Documento compras": "Pedido",
    "Cantidad de pedido": "Cantidad pedida",
    "Por entregar": "Cantidad por entregar",
    "Fecha documento": "Fecha del pedido",
    "Fecha de entrega": "Fecha prometida de entrega",
}


def nombre_en_vista(columna: str) -> str:
    """Nombre con que una columna de dw aparece en las vistas de rpt.

    Args:
        columna: Nombre de la columna en dw.

    Returns:
        Nombre en la vista.
    """
    return NOMBRES_EN_VISTAS.get(columna, columna)


def columnas_vista(tabla: str) -> dict[str, str]:
    """Columnas de la vista de una tabla: nombre en la vista -> tipo del esquema.

    Args:
        tabla: Tabla de dw que tiene vista.

    Returns:
        Columnas en el orden de la vista, con el tipo de la columna de origen.
    """
    return {nombre_en_vista(columna): ESQUEMA[tabla][columna] for columna in VISTAS[tabla][1]}


def relaciones_vistas() -> list[tuple[str, str, str, str]]:
    """Relaciones entre tablas con vista, con los nombres de columna de las vistas.

    Returns:
        Lista de (hecho, columna, dimensión, columna de la dimensión).
    """
    return [
        (hecho, nombre_en_vista(columna), dimension, nombre_en_vista(columna_dimension))
        for hecho, columna, dimension, columna_dimension in RELACIONES
        if hecho in VISTAS and dimension in VISTAS
    ]
