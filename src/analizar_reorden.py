"""Genera el reporte de reorden y retrasos en Excel y el cuerpo del correo semanal.

1. Cruza el inventario (MB52), los pedidos abiertos (ME2N) y el historial de
   entradas (MB51) con el maestro: estados, cantidad a pedir y solicitudes de pedido.
2. Analiza los retrasos de entrega reales de DataCo por modo, región y categoría.
3. Guarda todo en un Excel con una hoja por análisis y escribe el correo.

La lógica vive en el paquete analisis:
    analisis.lectura: archivos SAP      analisis.reglas_reorden: reglas de reorden
    analisis.propuesta: propuesta y solicitudes   analisis.retrasos: retrasos

Uso:
    python src/analizar_reorden.py [--carpeta CARPETA] [--dataco CSV]
"""

import argparse
import logging
from pathlib import Path

import pandas as pd

from analisis.lectura import cargar_entradas, cargar_inventario
from analisis.propuesta import (
    calcular_reorden,
    generar_solicitudes,
    resumen_por_proveedor,
    validar_solicitudes,
)
from analisis.reglas_reorden import FECHA_INVENTARIO, cumplimiento_por_proveedor
from analisis.retrasos import analizar_retrasos, cargar_envios
from config import (
    ARCHIVO_ANALISIS_IA,
    ARCHIVO_CORREO,
    ARCHIVO_REPORTE,
    CARPETA_SALIDAS,
    RUTA_DATACO,
    configurar_logging,
    cronometro,
)
from correo import construir_cuerpo_correo, guardar_cuerpo_correo
from excel.estilos import texto_indicador
from excel.reporte import guardar_reporte
from ia.analisis import generar_analisis

log = logging.getLogger("analizar_reorden")


# Excel
def construir_resumen(
    reorden: pd.DataFrame, solicitudes: pd.DataFrame, envios: pd.DataFrame
) -> pd.DataFrame:
    """Arma los indicadores del resumen, con el formato con que se muestra cada uno.

    Los nombres no llevan paréntesis, igual que en el dashboard; las tarjetas de
    excel/tarjetas.py los buscan por nombre.

    Args:
        reorden: Propuesta de compra.
        solicitudes: Solicitudes de pedido.
        envios: Envíos de DataCo.

    Returns:
        Tabla con columnas Indicador, Valor y Formato (clave de excel.estilos.FORMATOS).
    """
    ordenes = envios.drop_duplicates("Order Id")
    criticos = reorden["Estado"] == "CRÍTICO"
    filas = [
        ("Fecha de corte del inventario", FECHA_INVENTARIO.date(), "fecha"),
        ("Valor a comprar en USD", round(reorden["Valor compra"].sum(), 2), "usd"),
        ("Materiales críticos", int(criticos.sum()), "entero"),
        (
            "Materiales con riesgo de quiebre",
            int((reorden["Riesgo de quiebre"] == "SÍ").sum()),
            "entero",
        ),
        ("Materiales en reorden", int((reorden["Estado"] == "REORDEN").sum()), "entero"),
        (
            "Críticos ya cubiertos por pedidos en tránsito",
            int((criticos & (reorden["Cantidad sugerida"] == 0)).sum()),
            "entero",
        ),
        ("Piezas en tránsito de estos materiales", int(reorden["En tránsito"].sum()), "entero"),
        ("Solicitudes de pedido pendientes de aprobar", len(solicitudes), "entero"),
        ("Piezas en solicitudes de pedido", int(solicitudes["Cantidad"].sum()), "entero"),
        ("Proveedores involucrados", reorden["Proveedor"].nunique(), "entero"),
        ("Órdenes DataCo analizadas sin canceladas", len(ordenes), "entero"),
        ("% de órdenes entregadas tarde", round(ordenes["Tarde"].mean(), 3), "porcentaje"),
        (
            "Retraso promedio de órdenes tarde en días",
            round(ordenes.loc[ordenes["Tarde"], "Retraso (días)"].mean(), 2),
            "decimal2",
        ),
    ]
    return pd.DataFrame(filas, columns=["Indicador", "Valor", "Formato"])


def pedidos_para_excel(me2n: pd.DataFrame) -> pd.DataFrame:
    """Deja las fechas del ME2N sin hora para que Excel las muestre como fechas.

    Args:
        me2n: Pedidos de compra abiertos.

    Returns:
        Copia con las fechas como date.
    """
    fechas = ["Fecha documento", "Fecha de entrega"]
    return me2n.assign(**{columna: me2n[columna].dt.date for columna in fechas})


def main() -> None:
    """Genera el reporte de reorden y retrasos en Excel."""
    configurar_logging()
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--carpeta",
        type=Path,
        default=CARPETA_SALIDAS,
        help="Carpeta con maestro, MB52 y ME2N, donde también se guarda el Excel",
    )
    parser.add_argument("--dataco", type=Path, default=RUTA_DATACO)
    args = parser.parse_args()

    with cronometro(log, "leer maestro, MB52, ME2N y MB51"):
        maestro, mb52, me2n = cargar_inventario(args.carpeta)
        entradas = cargar_entradas(args.carpeta)
    with cronometro(log, "reorden, cumplimiento y solicitudes"):
        reorden = calcular_reorden(maestro, mb52, me2n, entradas)
        cumplimiento = cumplimiento_por_proveedor(entradas)
        # Fecha de corte y no la de hoy: la necesidad se calculó con la foto de inventario
        # de ese día, y así el reporte sale igual en cada ejecución.
        solicitudes = generar_solicitudes(reorden, FECHA_INVENTARIO.date())
        validar_solicitudes(solicitudes, reorden)
    with cronometro(log, "leer envíos de DataCo"):
        envios = cargar_envios(args.dataco)

    with cronometro(log, "análisis de retrasos y resumen"):
        resumen = construir_resumen(reorden, solicitudes, envios)
        retrasos = analizar_retrasos(envios)
    hojas = {
        "Reorden": reorden,
        "Solicitudes de pedido": solicitudes,
        "Reorden por proveedor": resumen_por_proveedor(reorden),
        "Pedidos abiertos ME2N": pedidos_para_excel(me2n),
        "Cumplimiento proveedores": cumplimiento,
        **retrasos,
    }
    ruta = args.carpeta / ARCHIVO_REPORTE
    with cronometro(log, "escribir Excel"):
        guardar_reporte(hojas, resumen, FECHA_INVENTARIO.date(), ruta)
    # Análisis escrito por IA a partir de los resultados ya calculados. Si no se puede
    # generar o no pasa la validación, es None y el correo sale igual que siempre.
    with cronometro(log, "análisis IA"):
        analisis = generar_analisis(resumen, reorden, solicitudes, cumplimiento)
    ruta_analisis = args.carpeta / ARCHIVO_ANALISIS_IA
    if analisis:
        guardar_cuerpo_correo(analisis + "\n", ruta_analisis)
        log.info("Análisis IA guardado en: %s", ruta_analisis)
    else:
        # Que nadie lea el análisis de una semana anterior como si fuera el de hoy.
        ruta_analisis.unlink(missing_ok=True)
    # El correo sale de las mismas tablas que el Excel: nunca puede contradecirlo.
    ruta_correo = args.carpeta / ARCHIVO_CORREO
    guardar_cuerpo_correo(construir_cuerpo_correo(resumen, cumplimiento, analisis), ruta_correo)

    for indicador, valor, formato in resumen.itertuples(index=False):
        log.info("%s: %s", indicador, texto_indicador(valor, formato))
    log.info("Reporte guardado en: %s", ruta)
    log.info("Cuerpo del correo guardado en: %s", ruta_correo)


if __name__ == "__main__":
    main()
