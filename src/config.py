"""Configuración central del proyecto: rutas, conexión a SQL Server y supuestos.

Todo valor que alguien podría querer cambiar sin tocar la lógica vive aquí:
dónde están los archivos, a qué servidor se conecta, los supuestos de la
simulación de inventario y las metas del dashboard.
"""

import logging
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

# Rutas
# Este archivo vive en src/; la raíz del proyecto es la carpeta de arriba.
RAIZ = Path(__file__).resolve().parent.parent
CARPETA_DATOS = RAIZ / "datos"
RUTA_DATACO = CARPETA_DATOS / "DataCoSupplyChainDataset.csv"
CARPETA_SALIDAS = RAIZ / "salidas"
# CSV del modelo estrella que prepara preparar_tablas.py y sube cargar_sql.py.
CARPETA_TABLAS = CARPETA_SALIDAS / "tablas_modelo"
CARPETA_POWERBI = RAIZ / "powerbi"
# Copia de DataCo en Parquet: se lee mucho más rápido y se regenera sola si el CSV cambia.
CARPETA_CACHE = CARPETA_DATOS / "cache"
CACHE_DATACO = CARPETA_CACHE / "dataco.parquet"
FIRMA_CACHE_DATACO = CARPETA_CACHE / "dataco.firma.json"

ARCHIVO_MAESTRO = "maestro_materiales.csv"
ARCHIVO_MB52 = "MB52_stock_almacen.csv"
ARCHIVO_ME2N = "ME2N_pedidos_abiertos.csv"
ARCHIVO_MB51 = "MB51_entradas_mercancia.csv"
ARCHIVO_REPORTE = "reporte_reorden_y_retrasos.xlsx"
ARCHIVO_CORREO = "cuerpo_correo.txt"
NOMBRE_PROYECTO_PBIP = "Dashboard_SupplyChain"

# SQL Server
SERVIDOR_SQL = r"localhost\SQLEXPRESS"
BASE_DATOS = "SupplyChain"

# Fuente DataCo
CODIFICACION_DATACO = "latin-1"
FORMATO_FECHA_DATACO = "%m/%d/%Y %H:%M"
# Pedidos cancelados o sospechosos de fraude no son demanda ni entregas reales.
ESTADOS_ORDEN_EXCLUIDOS = ("CANCELED", "SUSPECTED_FRAUD")
# Un envío cancelado nunca se entregó: su "retraso" no significa nada.
ESTADO_ENVIO_CANCELADO = "Shipping canceled"
# Rango esperado de fechas en DataCo: los pedidos van del 01/01/2015 a la fecha de corte
# y ningún envío debería salir más de 30 días después del corte.
FECHA_INICIO_DATACO = "2015-01-01"
DIAS_MAXIMOS_ENVIO_DESPUES_CORTE = 30
# Número de material estilo SAP (8 dígitos) derivado del Product Card Id.
BASE_NUMERO_MATERIAL = 40_000_000
# En el análisis por categoría se ignoran las de pocas líneas: su % es ruido.
MINIMO_LINEAS_CATEGORIA = 100

# Supuestos de la simulación de inventario (ver README: datos simulados)
SEMILLA = 42
FECHA_CORTE = "2018-01-31"  # último día con pedidos en DataCo
CENTRO = "MX01"
ALMACEN_PRINCIPAL = "A100"
ALMACEN_SECUNDARIO = "A200"
UNIDAD_MEDIDA = "PZA"
MONEDA = "USD"
FACTOR_COSTO = 0.60  # precio estándar = 60 % del precio de venta

# Nivel de servicio por clase ABC expresado como valor Z de la normal.
Z_POR_CLASE = {"A": 2.05, "B": 1.65, "C": 1.28}  # 98 %, 95 %, 90 %
LIMITE_CLASE_A = 0.80  # % acumulado del valor de consumo
LIMITE_CLASE_B = 0.95
DIAS_LOTE_MINIMO = 14  # el lote mínimo cubre dos semanas de demanda

# Proveedores ficticios: (número SAP, nombre, país, lead time base en días, nombre corto).
# El nombre corto, como el "concepto de búsqueda" del maestro de proveedores de SAP,
# es el que usan las gráficas, donde el nombre completo no cabe.
PROVEEDORES = [
    ("100101", "Componentes del Bajío SA de CV", "MX", 5, "Componentes Bajío"),
    ("100102", "Industrias Metálicas Norte SA", "MX", 7, "Metálicas Norte"),
    ("100103", "Plásticos Técnicos de Puebla SA", "MX", 6, "Plásticos Puebla"),
    ("100104", "Great Lakes Parts Inc.", "US", 12, "Great Lakes"),
    ("100105", "Texas Industrial Supply LLC", "US", 10, "Texas Industrial"),
    ("100106", "Shenzhen Precision Co. Ltd.", "CN", 35, "Shenzhen Precision"),
    ("100107", "Bavaria Zulieferteile GmbH", "DE", 28, "Bavaria"),
    ("100108", "Hanoi Molding Industries JSC", "VN", 32, "Hanoi Molding"),
]

# Mezcla de situaciones de stock forzada para que el análisis tenga casos que detectar.
MEZCLA_ESCENARIOS = {"critico": 0.15, "reorden": 0.20, "normal": 0.55, "exceso": 0.10}

# Probabilidad de que un material tenga pedido de compra abierto según su estado:
# el comprador ya reaccionó a muchos materiales bajos y los sanos reciben
# reabastecimiento normal.
PROBABILIDAD_PEDIDO_ABIERTO = {"CRÍTICO": 0.40, "REORDEN": 0.40, "OK": 0.12}
PRIMER_DOCUMENTO_COMPRA = 4_500_000_001  # en SAP los pedidos de compra empiezan en 45...

# Cumplimiento SIMULADO de cada proveedor en el historial de entradas (MB51):
# proveedor -> (probabilidad de entregar a tiempo, retraso medio en días cuando llega tarde).
# Los valores son inventados para tener proveedores buenos, regulares y malos.
CUMPLIMIENTO_PROVEEDOR = {
    "100101": (0.94, 2),  # Componentes del Bajío: bueno
    "100102": (0.86, 3),  # Industrias Metálicas Norte: regular
    "100103": (0.91, 2),  # Plásticos Técnicos de Puebla: bueno
    "100104": (0.97, 2),  # Great Lakes Parts: muy bueno
    "100105": (0.82, 3),  # Texas Industrial Supply: regular
    "100106": (0.68, 6),  # Shenzhen Precision: malo, retrasos largos
    "100107": (0.95, 3),  # Bavaria Zulieferteile: muy bueno
    "100108": (0.58, 8),  # Hanoi Molding: el peor
}
DIAS_HISTORIAL_ENTRADAS = 365  # un año de entradas antes de la fecha de corte
PRIMER_PEDIDO_HISTORICO = 4_400_000_001  # pedidos ya cerrados, anteriores a los 45...
PRIMER_DOCUMENTO_MATERIAL = 5_000_000_001

# Solicitudes de pedido (ME51N): numeración y estado inicial.
PRIMERA_SOLICITUD_PEDIDO = 10_000_001
ESTADO_SOLICITUD = "Pendiente de aprobar"

# Orden de prioridad de los estados (críticos primero) en tablas y gráficas.
ORDEN_ESTADO = {"CRÍTICO": 1, "REORDEN": 2, "OK": 3}

# Dashboard
# Metas de las tarjetas KPI: medida -> (valor de la meta, texto visible).
# En todas, menor es mejor. Cambiar el valor y el texto juntos.
METAS = {
    "% entregas tarde": (0.20, "20%"),
    "Retraso promedio en días": (0.0, "0 días"),
    "Retraso si tarde en días": (1.0, "1 día"),
    "Materiales críticos": (0, "0"),
    "Materiales con riesgo de quiebre": (0, "0"),
}
# Paleta compartida por el dashboard y el Excel: azul = normal, gris = contexto,
# rojo/amarillo/verde = solo alertas.
AZUL = "#1F3A5F"
GRIS = "#9CA3AF"
GRIS_TEXTO = "#6B7280"
TEXTO = "#1F2937"
BORDE = "#E5E7EB"
FONDO = "#F3F4F6"
BLANCO = "#FFFFFF"
ROJO, AMARILLO, VERDE = "#C0392B", "#D4A017", "#2E8B57"
FONDO_ESTADO = {"CRÍTICO": "#F8D7D3", "REORDEN": "#FCEFC7", "OK": "#D5EFE0"}
FUENTE = "Segoe UI"

# Cumplimiento de proveedores (mayor es mejor): verde desde la meta, amarillo desde
# el umbral de alerta, rojo debajo.
META_CUMPLIMIENTO = (0.90, "90%")
UMBRAL_ALERTA_CUMPLIMIENTO = 0.80
# Gráfica por mes: etiquetas del eje Y (se dibujan como líneas de referencia).
MARCAS_EJE_MES = [0.50, 0.55, 0.60]

# Logging
FORMATO_LOG = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"


@contextmanager
def cronometro(log: logging.Logger, fase: str) -> Iterator[None]:
    """Escribe en el log cuánto tardó una fase de un script.

    Uso: ``with cronometro(log, "leer DataCo"): ...``

    Args:
        log: Logger del script.
        fase: Nombre corto de la fase.

    Yields:
        Nada; mide el tiempo del bloque.
    """
    inicio = time.perf_counter()
    yield
    log.info("[tiempo] %s: %.2f s", fase, time.perf_counter() - inicio)


def configurar_logging(nivel: int = logging.INFO) -> None:
    """Envía los mensajes de todos los scripts a la salida estándar con un formato común.

    ejecutar_todo.bat redirige esa salida al archivo de log de cada ejecución.

    Args:
        nivel: Nivel mínimo de los mensajes que se muestran.
    """
    logging.basicConfig(
        level=nivel, format=FORMATO_LOG, datefmt="%Y-%m-%d %H:%M:%S", stream=sys.stdout
    )
