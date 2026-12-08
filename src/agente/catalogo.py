"""Catálogo de herramientas para el modelo (function calling) y su ejecución segura.

DEFINICIONES es lo que ve el modelo: nombre, para qué sirve y qué argumentos acepta.
ejecutar_herramienta recibe lo que pidió el modelo, revisa los argumentos y devuelve el
resultado en JSON; cualquier error vuelve al modelo como {"error": ...}.
"""

import json
import logging
from collections.abc import Callable

from agente.consultas import CONSULTAS_ENTREGAS, FILTROS_TIPO_ALERTA
from agente.formatos import valor_json
from agente.herramientas import (
    consultar_entregas_clientes,
    consultar_material,
    consultar_pedidos_en_transito,
    consultar_proveedor,
    consultar_solicitudes,
    listar_materiales_en_alerta,
)
from agente.lectura import ConsultaFallidaError

log = logging.getLogger("agente.herramientas")

_TEXTO_PROVEEDOR = "Número SAP del proveedor (100106) o parte de su nombre (Hanoi). Opcional."

DEFINICIONES = [
    {
        "type": "function",
        "function": {
            "name": "consultar_material",
            "description": (
                "Inventario de un material: stock disponible, en tránsito, stock de seguridad, "
                "punto de reorden, estado, días de cobertura, riesgo de quiebre, cantidad "
                "sugerida a pedir y su proveedor. Si hay varios que coinciden devuelve opciones."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "busqueda": {
                        "type": "string",
                        "description": (
                            "Número de material (40000502) o palabras de la descripción "
                            "(polo Nike)."
                        ),
                    }
                },
                "required": ["busqueda"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "consultar_proveedor",
            "description": (
                "Cumplimiento de proveedores que entregan a la planta: % a tiempo y retraso "
                "promedio. Con un proveedor, también cuánto tardan en llegar sus materiales "
                "(plazo prometido y lead time efectivo, con rango) y sus materiales en alerta. "
                "Sin proveedor, devuelve a todos del peor al mejor cumplimiento."
            ),
            "parameters": {
                "type": "object",
                "properties": {"proveedor": {"type": "string", "description": _TEXTO_PROVEEDOR}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "listar_materiales_en_alerta",
            "description": (
                "Materiales críticos, en reorden o con riesgo de quiebre, en orden de "
                "prioridad, con totales, o los que tienen 0 en stock. Se puede filtrar por "
                "proveedor o clase ABC. Sirve para ver alertas de inventario. NO la uses "
                "para saber qué pedir o comprar: para eso está consultar_solicitudes."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "tipo": {
                        "type": "string",
                        "enum": list(FILTROS_TIPO_ALERTA),
                        "description": (
                            "Qué alerta listar. todos = críticos, en reorden o con riesgo de "
                            "quiebre. sin_stock = todos los materiales con 0 piezas disponibles."
                        ),
                    },
                    "proveedor": {"type": "string", "description": _TEXTO_PROVEEDOR},
                    "clase_abc": {"type": "string", "enum": ["A", "B", "C"]},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "consultar_solicitudes",
            "description": (
                "Lo que hay que pedir o comprar: las solicitudes de pedido pendientes de "
                "aprobar, de materiales críticos y en reorden. Da el total de solicitudes, "
                "piezas y USD, subtotales por prioridad y por proveedor, y el detalle con los "
                "críticos primero. Úsala siempre que pregunten qué pedir, qué comprar o "
                "cuánto falta pedir en general."
            ),
            "parameters": {
                "type": "object",
                "properties": {"proveedor": {"type": "string", "description": _TEXTO_PROVEEDOR}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "consultar_pedidos_en_transito",
            "description": (
                "Pedidos de compra abiertos (en camino a la planta): número de pedido, piezas "
                "por entregar, cuándo se pidió, fecha prometida por el proveedor y fecha "
                "estimada de llegada con su retraso promedio. Filtra por material, por "
                "proveedor o ambos. Úsala para cuándo llega un material o qué viene en camino."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "material": {
                        "type": "string",
                        "description": (
                            "Número de material (40000502) o palabras de la descripción "
                            "(smartwatch). Opcional."
                        ),
                    },
                    "proveedor": {"type": "string", "description": _TEXTO_PROVEEDOR},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "consultar_entregas_clientes",
            "description": (
                "Retrasos de los envíos a clientes (DataCo): % de entregas tarde y retraso "
                "promedio, en total o por modo de envío, región o categoría. No tiene "
                "relación con inventario ni proveedores."
            ),
            "parameters": {
                "type": "object",
                "properties": {"agrupar_por": {"type": "string", "enum": list(CONSULTAS_ENTREGAS)}},
            },
        },
    },
]

FUNCIONES: dict[str, Callable[..., dict]] = {
    "consultar_material": consultar_material,
    "consultar_proveedor": consultar_proveedor,
    "listar_materiales_en_alerta": listar_materiales_en_alerta,
    "consultar_solicitudes": consultar_solicitudes,
    "consultar_pedidos_en_transito": consultar_pedidos_en_transito,
    "consultar_entregas_clientes": consultar_entregas_clientes,
}


def ejecutar_herramienta(nombre: str, argumentos_json: str) -> str:
    """Ejecuta la herramienta que pidió el modelo y devuelve el resultado en JSON.

    Nunca lanza excepciones: cualquier error vuelve al modelo como {"error": ...}.

    Args:
        nombre: Nombre de la herramienta.
        argumentos_json: Argumentos tal como los mandó el modelo.

    Returns:
        Resultado en JSON.
    """
    try:
        funcion = FUNCIONES.get(nombre)
        if funcion is None:
            raise ConsultaFallidaError(f"no existe la herramienta {nombre}")
        argumentos = json.loads(argumentos_json or "{}")
        if not isinstance(argumentos, dict) or not all(
            isinstance(valor, str) for valor in argumentos.values()
        ):
            raise ConsultaFallidaError("los argumentos deben ser textos")
        resultado = funcion(**argumentos)
    except (ConsultaFallidaError, TypeError, json.JSONDecodeError) as error:
        log.warning("Herramienta %s falló: %s", nombre, error)
        resultado = {"error": str(error)}
    return json.dumps(resultado, ensure_ascii=False, default=valor_json)
