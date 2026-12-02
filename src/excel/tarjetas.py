"""Tarjetas de la hoja Resumen: indicador, color de semáforo y línea de contexto.

Usan las mismas metas y textos de semáforo (✓ / ▲ / ●) que las tarjetas de Power BI.
"""

from config import AMARILLO, AZUL, METAS, ROJO, VERDE


# Hoja Resumen
def color_menor_es_mejor(valor: float, meta: float) -> str:
    """Verde si cumple la meta (valor menor o igual), rojo si no.

    Args:
        valor: Valor del indicador.
        meta: Meta.

    Returns:
        Color "#RRGGBB".
    """
    return VERDE if valor <= meta else ROJO


def tarjeta_meta(nombre: str, meta_clave: str, alerta: str) -> dict:
    """Tarjeta con semáforo contra una meta de config.METAS, con los textos del tablero.

    Args:
        nombre: Indicador del resumen.
        meta_clave: Clave de la meta en config.METAS.
        alerta: Texto que acompaña a la meta cuando no se cumple.

    Returns:
        Definición de la tarjeta.
    """
    meta, texto_meta = METAS[meta_clave]
    return {
        "indicador": nombre,
        "color": lambda v, _: color_menor_es_mejor(v, meta),
        "contexto": lambda v, _: (
            f"✓ Cumple la meta de {texto_meta}" if v <= meta else f"▲ Meta: {texto_meta} · {alerta}"
        ),
    }


def definir_tarjetas() -> list[dict]:
    """Define las tarjetas del resumen: indicador, color y línea de contexto.

    color y contexto reciben (valor, todos los indicadores).

    Returns:
        Lista de tarjetas en orden de izquierda a derecha.
    """
    meta_tarde, texto_tarde = METAS["% entregas tarde"]
    return [
        {
            "indicador": "Valor a comprar en USD",
            "color": lambda _v, _r: AZUL,
            "contexto": lambda _v, r: (
                f"● {r['Solicitudes de pedido pendientes de aprobar']} solicitudes por aprobar"
            ),
        },
        tarjeta_meta("Materiales críticos", "Materiales críticos", "atender primero"),
        tarjeta_meta(
            "Materiales con riesgo de quiebre",
            "Materiales con riesgo de quiebre",
            "se agotan antes",
        ),
        {
            "indicador": "Materiales en reorden",
            "color": lambda v, _: AMARILLO if v > 0 else VERDE,
            "contexto": lambda _v, _r: "● Bajo punto de reorden",
        },
        {
            "indicador": "% de órdenes entregadas tarde",
            "color": lambda v, _: color_menor_es_mejor(v, meta_tarde),
            "contexto": lambda v, _: (
                f"✓ Dentro de la meta de {texto_tarde}"
                if v <= meta_tarde
                else f"▲ {(v - meta_tarde) * 100:.0f} pts sobre la meta de {texto_tarde}"
            ),
        },
    ]
