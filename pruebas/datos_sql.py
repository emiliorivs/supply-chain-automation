"""Datos esperados para las pruebas, sacados de SQL Server al momento de correr.

Cada función devuelve un diccionario campo -> valor esperado. Las consultas se escriben
aquí aparte, sin reutilizar las de las herramientas, para que una herramienta con un
error no se compare contra sí misma. Corren con el mismo usuario de solo lectura del
agente (agente_lectura).

Valores:
- Un número ("188,789", "50.9") se busca entre los números de la respuesta, sin
  importar el formato (188789 = 188,789).
- Cualquier otro texto se busca tal cual, sin distinguir mayúsculas.
- Una lista son alternativas: basta con que aparezca una ("3.93" o "3.9").

Para agregar un dato nuevo, escribe una función aquí y nómbrala en casos_agente.yaml.
"""

from datetime import date, timedelta

from agente.lectura import consultar
from config import FECHA_CORTE


def _entero(valor: float) -> str:
    """Entero con separador de miles (188,789).

    Los formatos se escriben aquí aparte, igual que las consultas, para no depender del
    código que se está probando.
    """
    return f"{float(valor):,.0f}"


def _decimal(valor: float, decimales: int = 1) -> str:
    """Número con los decimales indicados (3.93)."""
    return f"{float(valor):,.{decimales}f}"


def _porcentaje(fraccion: float) -> str:
    """Fracción como porcentaje sin el signo (0.509 -> "50.9")."""
    return f"{float(fraccion) * 100:.1f}"


def _fecha(valor: date) -> str:
    """Fecha como 31/01/2018."""
    return f"{valor:%d/%m/%Y}"


def _proveedor(busqueda: str) -> str:
    """Número de proveedor a partir del número o de parte del nombre."""
    filas = consultar(
        "SELECT [Proveedor] FROM rpt.proveedores WHERE [Proveedor] = ? "
        "OR [Nombre proveedor] COLLATE Latin1_General_CI_AI LIKE ?",
        (busqueda, f"%{busqueda}%"),
    )
    if len(filas) != 1:
        raise ValueError(f"'{busqueda}' no identifica a un solo proveedor")
    return filas[0]["Proveedor"]


# Qué pedir
def solicitudes(proveedor: str = "") -> dict:
    """Totales de las solicitudes de pedido (cantidad sugerida > 0), críticos primero."""
    filtro, parametros = "", ()
    if proveedor:
        filtro, parametros = " AND [Proveedor] = ?", (_proveedor(proveedor),)
    filas = consultar(
        "SELECT [Material], [Estado], [Cantidad sugerida], [Valor de compra], "
        "[Días de cobertura], [Orden del estado] FROM rpt.reorden "
        "WHERE [Cantidad sugerida] > 0" + filtro,
        parametros,
    )
    criticas = [f for f in filas if f["Estado"] == "CRÍTICO"]
    primero = min(
        filas,
        key=lambda f: (f["Orden del estado"], f["Días de cobertura"] or 0, f["Material"]),
    )
    return {
        "total": _entero(len(filas)),
        "piezas": _entero(sum(f["Cantidad sugerida"] for f in filas)),
        "valor": _entero(sum(f["Valor de compra"] for f in filas)),
        "criticas": _entero(len(criticas)),
        "criticas_piezas": _entero(sum(f["Cantidad sugerida"] for f in criticas)),
        "criticas_valor": _entero(sum(f["Valor de compra"] for f in criticas)),
        "primera": primero["Material"],
    }


# Materiales
def material(material: str) -> dict:
    """Ficha de un material en rpt.reorden."""
    fila = consultar(
        "SELECT r.*, m.[Descripción] FROM rpt.reorden AS r "
        "JOIN rpt.materiales AS m ON m.[Material] = r.[Material] WHERE r.[Material] = ?",
        (material,),
    )[0]
    return {
        "material": fila["Material"],
        "estado": fila["Estado"],
        "stock": _entero(fila["Stock disponible"]),
        "en_transito": _entero(fila["En tránsito"]),
        "cantidad_sugerida": _entero(fila["Cantidad sugerida"]),
        "plazo": _entero(fila["Plazo de entrega en días"]),
        "lead_time": _decimal(fila["Lead time efectivo en días"]),
        "proveedor": fila["Proveedor"],
    }


def sin_stock() -> dict:
    """Materiales con 0 piezas disponibles."""
    filas = consultar(
        "SELECT [Material] FROM rpt.reorden WHERE [Stock disponible] = 0 ORDER BY [Material]"
    )
    return {
        "cantidad": _entero(len(filas)),
        **{f"material_{f['Material']}": f["Material"] for f in filas},
    }


def riesgo_quiebre() -> dict:
    """Cuántos materiales tienen riesgo de quiebre."""
    filas = consultar("SELECT COUNT(*) AS n FROM rpt.reorden WHERE [Riesgo de quiebre] = N'SÍ'")
    return {"cantidad": _entero(filas[0]["n"])}


def criticos(proveedor: str) -> dict:
    """Materiales críticos de un proveedor."""
    filas = consultar(
        "SELECT [Material] FROM rpt.reorden WHERE [Estado] = N'CRÍTICO' AND [Proveedor] = ?",
        (_proveedor(proveedor),),
    )
    return {
        "cantidad": _entero(len(filas)),
        **{f"material_{f['Material']}": f["Material"] for f in filas},
    }


# Proveedores
def _cumplimiento() -> list[dict]:
    """% a tiempo y retraso promedio de cada proveedor, de su historial de entregas."""
    return consultar(
        "SELECT e.[Proveedor], p.[Nombre corto], AVG(CAST(e.[A tiempo] AS float)) AS [a_tiempo], "
        "AVG(CAST(e.[Días de retraso] AS float)) AS [retraso] FROM rpt.entradas_mercancia AS e "
        "JOIN rpt.proveedores AS p ON p.[Proveedor] = e.[Proveedor] "
        "GROUP BY e.[Proveedor], p.[Nombre corto]"
    )


def _nombres(fila: dict) -> list[str]:
    """Un proveedor se acepta por número o por nombre corto."""
    return [fila["Proveedor"], fila["Nombre corto"]]


def proveedor(proveedor: str) -> dict:
    """Cumplimiento y plazos de un proveedor."""
    numero = _proveedor(proveedor)
    cumplimiento = next(f for f in _cumplimiento() if f["Proveedor"] == numero)
    plazos = consultar(
        "SELECT MIN([Plazo de entrega en días]) AS pmin, MAX([Plazo de entrega en días]) AS pmax, "
        "MIN([Lead time efectivo en días]) AS lmin, MAX([Lead time efectivo en días]) AS lmax "
        "FROM rpt.reorden WHERE [Proveedor] = ?",
        (numero,),
    )[0]
    return {
        "proveedor": _nombres(cumplimiento),
        "a_tiempo": _porcentaje(cumplimiento["a_tiempo"]),
        "retraso": [_decimal(cumplimiento["retraso"], 2), _decimal(cumplimiento["retraso"], 1)],
        "plazo_min": _entero(plazos["pmin"]),
        "plazo_max": _entero(plazos["pmax"]),
        "lead_time_min": _decimal(plazos["lmin"]),
        "lead_time_max": _decimal(plazos["lmax"]),
    }


def mejor_proveedor() -> dict:
    """Proveedor con el mayor % de entregas a tiempo."""
    mejor = max(_cumplimiento(), key=lambda f: f["a_tiempo"])
    return {"proveedor": _nombres(mejor), "a_tiempo": _porcentaje(mejor["a_tiempo"])}


def peor_proveedor() -> dict:
    """Proveedor con el menor % de entregas a tiempo."""
    peor = min(_cumplimiento(), key=lambda f: f["a_tiempo"])
    return {"proveedor": _nombres(peor), "a_tiempo": _porcentaje(peor["a_tiempo"])}


def pedidos_transito(material: str = "", proveedor: str = "") -> dict:
    """Pedidos abiertos y la llegada estimada del primero (prometida + retraso promedio)."""
    filtro, parametros = "", ()
    if material:
        filtro, parametros = " AND c.[Material] = ?", (material,)
    if proveedor:
        filtro += " AND c.[Proveedor] = ?"
        parametros += (_proveedor(proveedor),)
    filas = consultar(
        "SELECT c.[Pedido], c.[Cantidad por entregar], c.[Fecha prometida de entrega], "
        "c.[Proveedor] FROM rpt.compras_abiertas AS c WHERE c.[Cantidad por entregar] > 0"
        + filtro
        + " ORDER BY c.[Fecha prometida de entrega], c.[Pedido], c.[Posición]",
        parametros,
    )
    datos = {
        "pedidos": _entero(len(filas)),
        "piezas": _entero(sum(f["Cantidad por entregar"] for f in filas)),
    }
    if filas:
        primero = filas[0]
        retraso = next(
            (f["retraso"] for f in _cumplimiento() if f["Proveedor"] == primero["Proveedor"]), 0
        )
        prometida = primero["Fecha prometida de entrega"]
        corte = date.fromisoformat(FECHA_CORTE)
        dias = round((prometida - corte).days + round(retraso, 2), 1)
        datos |= {
            "primer_pedido": primero["Pedido"],
            "fecha_prometida": _fecha(prometida),
            "fecha_estimada": _fecha(corte + timedelta(days=round(dias))),
        }
    return datos


def proveedor_sin_transito() -> str:
    """Un proveedor sin pedidos abiertos, o vacío si todos tienen."""
    filas = consultar(
        "SELECT TOP 1 p.[Nombre corto] FROM rpt.proveedores AS p WHERE NOT EXISTS "
        "(SELECT 1 FROM rpt.compras_abiertas AS c WHERE c.[Proveedor] = p.[Proveedor] "
        "AND c.[Cantidad por entregar] > 0) ORDER BY p.[Proveedor]"
    )
    return filas[0]["Nombre corto"] if filas else ""


# Entregas a clientes
def _por_orden(columna: str, tabla: str, llave: str) -> list[dict]:
    """% de órdenes tarde por grupo (modo de envío o región), contando cada orden una vez.

    Args:
        columna: Columna con el nombre del grupo.
        tabla: Vista rpt con los grupos.
        llave: Columna que une rpt.pedidos con esa vista.

    Returns:
        Una fila por grupo.
    """
    return consultar(
        "WITH o AS (SELECT [ID Orden], MAX([" + llave + "]) AS k, MAX([Tarde]) AS t "
        "FROM rpt.pedidos GROUP BY [ID Orden]) "
        "SELECT d.[" + columna + "] AS grupo, AVG(CAST(o.t AS float)) AS tarde "
        "FROM o JOIN rpt." + tabla + " AS d ON d.[" + llave + "] = o.k "
        "GROUP BY d.[" + columna + "] ORDER BY tarde DESC"
    )


def entregas_total() -> dict:
    """% de órdenes de clientes entregadas tarde, en total."""
    fila = consultar(
        "WITH o AS (SELECT [ID Orden], MAX([Tarde]) AS t FROM rpt.pedidos GROUP BY [ID Orden]) "
        "SELECT AVG(CAST(t AS float)) AS tarde FROM o"
    )[0]
    return {"porcentaje": _porcentaje(fila["tarde"])}


def region_mas_tarde() -> dict:
    """Región con mayor % de órdenes entregadas tarde."""
    primera = _por_orden("Región", "regiones", "ID Región")[0]
    return {"region": primera["grupo"].strip(), "porcentaje": _porcentaje(primera["tarde"])}


def modo_mas_tarde() -> dict:
    """Modo de envío con mayor % de órdenes entregadas tarde."""
    primera = _por_orden("Modo de envío", "modos_envio", "ID Modo")[0]
    return {"modo": primera["grupo"], "porcentaje": _porcentaje(primera["tarde"])}


def ninguno() -> dict:
    """Sin números esperados (preguntas fuera de tema o trampas)."""
    return {}
