"""Medidas DAX del modelo, reunidas por tabla.

Cada medida es una tupla (nombre, expresión DAX, formato[, carpeta]). Las carpetas
"Formato" y "Textos" son auxiliares de presentación y se ocultan al usuario final.
Las definiciones están en pbip.medidas_entregas y pbip.medidas_inventario.
"""

from pbip.formato import Medida
from pbip.medidas_entregas import medidas_pedidos
from pbip.medidas_inventario import (
    medidas_compra_reorden,
    medidas_conteo_reorden,
    medidas_cumplimiento,
    medidas_inventario,
    medidas_kpi_reorden,
    medidas_titulos_reorden,
)


def definir_medidas() -> dict[str, list[Medida]]:
    """Reúne todas las medidas del modelo por tabla, en el orden en que se escriben.

    Returns:
        Diccionario {tabla: medidas}.
    """
    return {
        "fact_pedidos": medidas_pedidos(),
        "fact_inventario": medidas_inventario(),
        "fact_reorden": [
            *medidas_conteo_reorden(),
            *medidas_compra_reorden(),
            *medidas_kpi_reorden(),
            *medidas_titulos_reorden(),
        ],
        "fact_entradas_mercancia": medidas_cumplimiento(),
        "info_actualizacion": [
            (
                "Última actualización",
                'FORMAT(MAX(info_actualizacion[Fecha actualización]), "dd/mm/yyyy hh:nn")',
                None,
            ),
        ],
    }


MEDIDAS = definir_medidas()
