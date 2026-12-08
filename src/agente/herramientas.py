"""Las seis herramientas del agente: cada una arma una consulta fija y da formato al resultado.

El SQL sale de agente.consultas y corre por agente.lectura (solo lectura, como
agente_lectura). Cada herramienta devuelve un diccionario listo para JSON, con los
números ya formateados igual que el Excel y el correo (1,234 · 50.9% · 2.3).
"""

from datetime import date

from agente.busquedas import buscar_con, buscar_materiales, filtro_proveedor, proveedor_unico
from agente.consultas import (
    CONSULTAS_ENTREGAS,
    ESTADO_CRITICO,
    ESTADO_REORDEN,
    FILTRO_EN_ALERTA,
    FILTROS_TIPO_ALERTA,
    ORDEN_PEDIDOS,
    ORDEN_PRIORIDAD,
    SELECT_CUMPLIMIENTO,
    SELECT_MATERIAL,
    SELECT_PEDIDOS_TRANSITO,
    SELECT_VALOR_INVENTARIO,
    SI,
)
from agente.fichas import (
    conteo_alertas,
    desglose_por_proveedor,
    detalle_solicitud,
    ficha_corta,
    ficha_material,
    llegada_estimada,
    plazos_del_proveedor,
    ranking_cumplimiento,
    recortar,
    subtotal,
)
from agente.formatos import decimal, dinero, entero, porcentaje
from agente.lectura import ConsultaFallidaError, consultar
from config import (
    FECHA_CORTE,
    FECHA_CORTE_TEXTO,
    MAXIMO_FILAS_HERRAMIENTA,
    META_CUMPLIMIENTO,
    MINIMO_LINEAS_CATEGORIA,
)


def consultar_material(busqueda: str) -> dict:
    """Inventario, parámetros de reorden y estado de un material.

    Args:
        busqueda: Número de material (40000502) o palabras de la descripción ("polo Nike").

    Returns:
        La ficha del material, o las opciones si hay varios o ninguno.
    """
    filas = buscar_con(SELECT_MATERIAL, busqueda, ORDEN_PRIORIDAD)
    if not filas:
        return {
            "encontrados": 0,
            "mensaje": f"No hay ningún material que coincida con '{busqueda}'.",
        }
    if len(filas) > 1:
        return {
            "encontrados": len(filas),
            "mensaje": "Hay varios materiales que coinciden. Pregunta al usuario cuál.",
            "opciones": [
                f"{f['Material']} {f['Descripción']}" for f in filas[:MAXIMO_FILAS_HERRAMIENTA]
            ],
        }
    valores = consultar(SELECT_VALOR_INVENTARIO, (filas[0]["Material"],))[0]
    return ficha_material(filas[0], valores)


def consultar_proveedor(proveedor: str = "") -> dict:
    """Cumplimiento de un proveedor, sus plazos y sus materiales en alerta, o el ranking.

    Args:
        proveedor: Número o parte del nombre. Vacío para comparar a todos.

    Returns:
        Cumplimiento (y plazos y materiales en alerta si es uno solo).
    """
    ranking = ranking_cumplimiento(consultar(SELECT_CUMPLIMIENTO))
    meta = {"Meta de entregas a tiempo": META_CUMPLIMIENTO[1]}
    if not proveedor.strip():
        return {**meta, "Proveedores del peor al mejor cumplimiento": ranking}

    encontrado, respuesta = proveedor_unico(proveedor)
    if encontrado is None:
        return respuesta
    datos = next(r for r in ranking if r["Proveedor"] == encontrado["Proveedor"])
    alerta = consultar(
        SELECT_MATERIAL + " WHERE r.[Proveedor] = ?" + FILTRO_EN_ALERTA + ORDEN_PRIORIDAD,
        (encontrado["Proveedor"], ESTADO_CRITICO, ESTADO_REORDEN, SI),
    )
    return {
        **meta,
        **datos,
        **plazos_del_proveedor(encontrado["Proveedor"]),
        "Materiales en alerta (críticos, en reorden o con riesgo de quiebre)": entero(len(alerta)),
        **conteo_alertas(alerta),
        **recortar([ficha_corta(fila) for fila in alerta]),
    }


def listar_materiales_en_alerta(
    tipo: str = "todos", proveedor: str = "", clase_abc: str = ""
) -> dict:
    """Materiales críticos, en reorden o con riesgo de quiebre, con filtros opcionales.

    Args:
        tipo: todos, critico, reorden, riesgo_quiebre o sin_stock (0 disponible, esté o
            no en alerta).
        proveedor: Número o parte del nombre del proveedor (opcional).
        clase_abc: A, B o C (opcional).

    Returns:
        Total y detalle en orden de prioridad.
    """
    if tipo not in FILTROS_TIPO_ALERTA:
        raise ConsultaFallidaError(f"tipo inválido: {tipo}. Usa {', '.join(FILTROS_TIPO_ALERTA)}")
    filtro_tipo, parametros_tipo = FILTROS_TIPO_ALERTA[tipo]
    if tipo == "sin_stock":
        sql, parametros = SELECT_MATERIAL + " WHERE 1 = 1" + filtro_tipo, parametros_tipo
    else:
        sql = SELECT_MATERIAL + " WHERE 1 = 1" + FILTRO_EN_ALERTA + filtro_tipo
        parametros = (ESTADO_CRITICO, ESTADO_REORDEN, SI, *parametros_tipo)
    filtros = {"Tipo de alerta": tipo}
    filtro, respuesta = filtro_proveedor(proveedor, "r")
    if respuesta is not None:
        return respuesta
    if filtro is not None:
        sql, parametros = sql + filtro[0], parametros + filtro[1]
        filtros["Proveedor"] = filtro[2]
    if clase_abc.strip():
        clase = clase_abc.strip().upper()
        if clase not in ("A", "B", "C"):
            raise ConsultaFallidaError("la clase ABC debe ser A, B o C")
        sql += " AND m.[Clase ABC] = ?"
        parametros += (clase,)
        filtros["Clase ABC"] = clase
    filas = consultar(sql + ORDEN_PRIORIDAD, parametros)
    return {
        "Filtros": filtros,
        "Total de materiales": entero(len(filas)),
        **conteo_alertas(filas),
        **recortar([ficha_corta(fila) for fila in filas]),
    }


def consultar_solicitudes(proveedor: str = "") -> dict:
    """Solicitudes de pedido pendientes de aprobar, con totales de piezas y valor.

    Cada material con cantidad sugerida mayor que 0 es una solicitud (igual que el Excel).

    Args:
        proveedor: Número o parte del nombre del proveedor (opcional).

    Returns:
        Totales, desglose por proveedor y detalle por material.
    """
    filtro, respuesta = filtro_proveedor(proveedor, "r")
    if respuesta is not None:
        return respuesta
    sql = SELECT_MATERIAL + " WHERE r.[Cantidad sugerida] > 0" + (filtro[0] if filtro else "")
    filas = consultar(sql + ORDEN_PRIORIDAD, filtro[1] if filtro else ())
    return {
        "Filtro": filtro[2] if filtro else "Todos los proveedores",
        "Estado de las solicitudes": "Pendiente de aprobar",
        "Total de solicitudes": entero(len(filas)),
        "Total de piezas": entero(sum(f["Cantidad sugerida"] for f in filas)),
        "Valor total": dinero(sum(f["Valor de compra"] for f in filas)),
        "Por prioridad (críticos primero)": {
            "Críticos": subtotal([f for f in filas if f["Estado"] == ESTADO_CRITICO]),
            "En reorden": subtotal([f for f in filas if f["Estado"] == ESTADO_REORDEN]),
        },
        "Qué incluye": (
            "Incluye críticos y en reorden. Los críticos ya cubiertos por un pedido en "
            "tránsito no generan solicitud: hay que agilizar ese pedido, no comprar."
        ),
        "Por proveedor": desglose_por_proveedor(filas),
        "Orden del detalle": "Críticos primero, luego en reorden",
        **recortar([detalle_solicitud(f) for f in filas]),
    }


def consultar_pedidos_en_transito(material: str = "", proveedor: str = "") -> dict:
    """Pedidos de compra abiertos: cuándo se pidieron, cuándo prometen y cuándo llegarían.

    Args:
        material: Número o palabras de la descripción del material (opcional).
        proveedor: Número o parte del nombre del proveedor (opcional).

    Returns:
        Totales y cada pedido con su llegada prometida y estimada.
    """
    sql, parametros = SELECT_PEDIDOS_TRANSITO, ()
    filtros = {}
    if material.strip():
        materiales = buscar_materiales(material)[:MAXIMO_FILAS_HERRAMIENTA]
        if not materiales:
            return {
                "encontrados": 0,
                "mensaje": f"No hay ningún material que coincida con '{material}'.",
            }
        sql += f" AND c.[Material] IN ({', '.join('?' * len(materiales))})"
        parametros += tuple(m["Material"] for m in materiales)
        filtros["Materiales buscados"] = [f"{m['Material']} {m['Descripción']}" for m in materiales]
    filtro, respuesta = filtro_proveedor(proveedor, "c")
    if respuesta is not None:
        return respuesta
    if filtro is not None:
        sql, parametros = sql + filtro[0], parametros + filtro[1]
        filtros["Proveedor"] = filtro[2]

    filas = consultar(sql + ORDEN_PEDIDOS, parametros)
    salida = {
        "Fecha de hoy del proyecto (corte del inventario)": FECHA_CORTE_TEXTO,
        "Filtros": filtros or "Todos los pedidos abiertos",
        "Pedidos en tránsito": entero(len(filas)),
        "Piezas por entregar": entero(sum(f["Cantidad por entregar"] for f in filas)),
        "Regla de la llegada estimada": (
            "Fecha prometida más el retraso promedio histórico del proveedor, igual que el "
            "riesgo de quiebre del reporte."
        ),
    }
    if not filas:
        salida["mensaje"] = "No hay pedidos de compra abiertos con esos filtros."
        return salida
    hoy = date.fromisoformat(FECHA_CORTE)
    return {**salida, **recortar([llegada_estimada(fila, hoy) for fila in filas])}


def consultar_entregas_clientes(agrupar_por: str = "total") -> dict:
    """Retrasos de las entregas a clientes (DataCo) en total o por grupo.

    Args:
        agrupar_por: total, modo_envio, region o categoria.

    Returns:
        % de entregas tarde y retrasos por grupo, del más tarde al menos tarde.
    """
    if agrupar_por not in CONSULTAS_ENTREGAS:
        raise ConsultaFallidaError(
            f"agrupación inválida: {agrupar_por}. Usa {', '.join(CONSULTAS_ENTREGAS)}"
        )
    parametros = (MINIMO_LINEAS_CATEGORIA,) if agrupar_por == "categoria" else ()
    filas = consultar(CONSULTAS_ENTREGAS[agrupar_por], parametros)
    unidad = "Líneas de pedido" if agrupar_por == "categoria" else "Órdenes"
    salida = {
        "Tema": "Entregas a clientes (DataCo). No tiene relación con inventario ni proveedores.",
        "Agrupado por": agrupar_por,
        "Grupos del más tarde al menos tarde": [
            {
                "Grupo": fila["Grupo"],
                unidad: entero(fila["Cantidad"]),
                "% entregadas tarde": porcentaje(fila["Tarde"]),
                "Retraso promedio en días (negativo = antes de lo programado)": decimal(
                    fila["Retraso"], 2
                ),
                "Retraso promedio de las tardes en días": decimal(fila["Retraso si tarde"], 2),
            }
            for fila in filas
        ],
    }
    if agrupar_por == "categoria":
        salida["Nota"] = (
            f"Solo categorías con al menos {MINIMO_LINEAS_CATEGORIA} líneas, como en el Excel."
        )
    return salida
