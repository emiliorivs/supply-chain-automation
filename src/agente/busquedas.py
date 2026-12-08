"""Búsqueda de materiales y proveedores a partir de lo que escribe el usuario.

Un material se busca por número exacto o por palabras de la descripción (todas deben
aparecer, sin importar acentos ni mayúsculas). Si ninguna descripción las tiene, se
prueba sin espacios, para que "smartwatch" encuentre "Smart watch".
"""

from agente.consultas import SELECT_MATERIALES, SELECT_PROVEEDORES, SIN_ESPACIOS
from agente.lectura import SIN_ACENTOS, ConsultaFallidaError, consultar, patron_like

MAXIMO_PALABRAS_BUSQUEDA = 5


def condiciones_material(busqueda: str) -> list[tuple[str, tuple]]:
    """Condiciones WHERE para buscar un material, en el orden en que se prueban.

    Args:
        busqueda: Número de material o palabras de la descripción.

    Returns:
        Pares (condición sobre el alias m, parámetros). La segunda, si existe, es la
        búsqueda sin espacios, que solo se usa si la primera no encuentra nada.

    Raises:
        ConsultaFallidaError: Si la búsqueda está vacía.
    """
    texto = busqueda.strip()
    if texto.isdigit():
        return [("m.[Material] = ?", (texto,))]
    palabras = texto.split()[:MAXIMO_PALABRAS_BUSQUEDA]
    if not palabras:
        raise ConsultaFallidaError("la búsqueda está vacía")
    todas = " AND ".join([f"m.[Descripción] {SIN_ACENTOS} LIKE ? ESCAPE '\\'"] * len(palabras))
    return [
        (todas, tuple(patron_like(palabra) for palabra in palabras)),
        (SIN_ESPACIOS, (patron_like("".join(palabras)),)),
    ]


def buscar_con(select: str, busqueda: str, orden: str) -> list[dict]:
    """Busca materiales con una consulta base, probando cada condición hasta encontrar.

    Args:
        select: SELECT fijo que incluye rpt.materiales con el alias m, sin WHERE.
        busqueda: Número de material o palabras de la descripción.
        orden: Cláusula ORDER BY fija.

    Returns:
        Filas de la primera condición que encontró algo, o lista vacía.
    """
    for condicion, parametros in condiciones_material(busqueda):
        filas = consultar(f"{select} WHERE {condicion}{orden}", parametros)
        if filas:
            return filas
    return []


def buscar_materiales(busqueda: str) -> list[dict]:
    """Materiales (número y descripción) que coinciden con la búsqueda.

    Args:
        busqueda: Número de material o palabras de la descripción.

    Returns:
        Materiales que coinciden, por número.
    """
    return buscar_con(SELECT_MATERIALES, busqueda, " ORDER BY m.[Material]")


def resolver_proveedor(busqueda: str) -> list[dict]:
    """Busca proveedores por número exacto o por parte del nombre.

    Args:
        busqueda: Número SAP (100106) o parte del nombre ("Hanoi").

    Returns:
        Proveedores que coinciden.
    """
    texto = busqueda.strip()
    patron = patron_like(texto)
    return consultar(SELECT_PROVEEDORES, (texto, patron, patron))


def proveedor_unico(busqueda: str) -> tuple[dict | None, dict | None]:
    """Resuelve un proveedor y, si no hay exactamente uno, prepara la respuesta.

    Args:
        busqueda: Número o parte del nombre.

    Returns:
        (proveedor, None) si hay uno; (None, respuesta para el modelo) si hay cero o varios.
    """
    encontrados = resolver_proveedor(busqueda)
    if len(encontrados) == 1:
        return encontrados[0], None
    if not encontrados:
        return None, {
            "encontrados": 0,
            "mensaje": f"No hay ningún proveedor que coincida con '{busqueda}'.",
        }
    return None, {
        "encontrados": len(encontrados),
        "mensaje": "Hay varios proveedores que coinciden. Pregunta al usuario cuál.",
        "opciones": [f"{p['Proveedor']} {p['Nombre proveedor']}" for p in encontrados],
    }


def nombre_completo(fila: dict) -> str:
    """Proveedor como "100106 Nombre del proveedor".

    Args:
        fila: Fila con las columnas Proveedor y Nombre proveedor.

    Returns:
        Número y nombre juntos.
    """
    return f"{fila['Proveedor']} {fila['Nombre proveedor']}"


def filtro_proveedor(
    proveedor: str, alias: str
) -> tuple[tuple[str, tuple, str] | None, dict | None]:
    """Condición SQL para filtrar por un proveedor que escribió el usuario.

    Args:
        proveedor: Número o parte del nombre; vacío si no se filtra.
        alias: Alias de la vista que tiene la columna Proveedor (r o c).

    Returns:
        (filtro, None) con filtro = (" AND alias.[Proveedor] = ?", parámetros, nombre);
        (None, None) si no se pidió filtro; (None, respuesta para el modelo) si el
        proveedor no existe o hay varios.
    """
    if not proveedor.strip():
        return None, None
    encontrado, respuesta = proveedor_unico(proveedor)
    if encontrado is None:
        return None, respuesta
    condicion = f" AND {alias}.[Proveedor] = ?"
    return (condicion, (encontrado["Proveedor"],), nombre_completo(encontrado)), None
