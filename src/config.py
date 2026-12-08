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

# Supuestos de la simulación de inventario (ver docs/detalles_tecnicos.md, Datos simulados)
SEMILLA = 42
FECHA_CORTE = "2018-01-31"  # último día con pedidos en DataCo
# "Hoy" del proyecto, como lo lee el planner (el agente cuenta los días desde aquí).
FECHA_CORTE_TEXTO = "/".join(reversed(FECHA_CORTE.split("-")))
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

# Cumplimiento simulado de cada proveedor en el historial de entradas (MB51):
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

# Análisis de la semana escrito por IA (src/ia/analisis.py)
# Las credenciales no van aquí: se leen del archivo .env de la raíz (AZURE_OPENAI_ENDPOINT,
# AZURE_OPENAI_KEY y AZURE_OPENAI_DEPLOYMENT), que nunca se sube a GitHub.
# Si falta el .env, falla la conexión o el texto no pasa la validación, el correo sale
# igual que siempre, sin la sección, y el pipeline sigue.
ARCHIVO_ANALISIS_IA = "analisis_ia.txt"
ANALISIS_IA_ACTIVO = True  # False para apagar la llamada sin tocar el código
VERSION_API_AZURE_OPENAI = "2024-10-21"
TIMEOUT_IA_SEGUNDOS = 30
REINTENTOS_IA = 1
TEMPERATURA_IA = 0.3
MAXIMO_TOKENS_RESPUESTA_IA = 400
# Cuántos materiales críticos o con riesgo de quiebre se mandan al modelo, en orden de prioridad.
MATERIALES_EN_ANALISIS_IA = 15
# Precio aproximado de gpt-4.1-mini en USD por millón de tokens (lista pública de Azure
# OpenAI, despliegue Global). Solo sirve para estimar el costo en el log.
PRECIO_IA_ENTRADA_USD_POR_MILLON = 0.40
PRECIO_IA_SALIDA_USD_POR_MILLON = 1.60

# Instrucciones para el modelo. Se pueden ajustar aquí sin tocar el código. Ojo: cualquier
# número que escriba el modelo debe existir en los datos o el análisis se descarta.
INSTRUCCIONES_IA = """\
Eres analista de supply chain y escribes para el planner de materiales de una planta.
Recibes en JSON los resultados ya calculados del reporte semanal, en dos temas
separados que NO tienen relación entre sí:
- TEMA A - INVENTARIO Y PROVEEDORES: stock de la planta, materiales críticos y en
  riesgo de quiebre, solicitudes de pedido y cumplimiento de los proveedores que
  entregan a la planta. El riesgo de quiebre depende solo de estos datos.
- TEMA B - ENTREGAS A CLIENTES: retrasos de los envíos de la empresa a sus clientes.
  Son otra operación: no afectan el inventario, los materiales ni los proveedores.
No calcules nada nuevo: solo interpreta lo que recibes.

Escribe en español un análisis de 4 a 6 renglones, en texto simple, sin títulos, sin
viñetas, sin negritas y sin saludo ni despedida. Cada renglón es una sola oración corta
(máximo 30 palabras). Responde solo con JSON de esta forma:
{"renglones": ["primera oración.", "segunda oración.", "..."]}
- Los primeros 2 o 3 renglones dicen lo más importante de la semana. Puedes conectar
  datos del mismo tema (por ejemplo, materiales en riesgo que dependen de un proveedor
  con mal cumplimiento), pero cada renglón habla de un solo tema.
- Los últimos 2 o 3 renglones son recomendaciones concretas para el planner, una por
  renglón, empezando con un verbo (Aprobar, Revisar, Acelerar...) y nombrando
  materiales o proveedores cuando ayude. Cada recomendación se basa solo en datos de
  un mismo tema.

Separación de temas (obligatoria):
- Nunca relaciones los retrasos a clientes (tema B) con el inventario, el riesgo de
  quiebre, los materiales, las solicitudes de pedido ni los proveedores (tema A), ni
  como causa ni como consecuencia.
- No mezcles datos de los dos temas en un mismo renglón.
- Si mencionas el tema B, dilo explícitamente como entregas a clientes, en un renglón
  propio.
- En los renglones del tema B usa solo vocabulario de distribución y entregas a
  clientes: envío, despacho a clientes, transporte, distribución, entrega a clientes,
  órdenes de clientes. Nunca uses "recepción", "recibo", "entrada de mercancía",
  "compra", "pedido de compra", "solicitud de pedido", "proveedor", "abastecimiento",
  "reabastecimiento", "stock", "inventario" ni "material" en esos renglones.

Reglas estrictas:
- Cada número que escribas debe aparecer tal cual en los datos, con el mismo formato
  (por ejemplo 188,789 o 50.9%). No sumes, restes, redondees ni calcules porcentajes.
- Usa cada número solo con el significado de su campo. Materiales críticos y materiales
  con riesgo de quiebre son indicadores distintos: no los mezcles.
- Para montos escribe el número seguido de USD (188,789 USD), sin el signo $.
- No enumeres con números (nada de "1." o "2)") ni escribas cantidades que no estén en
  los datos, como "3 recomendaciones".
- No uses punto y coma. Usa frases cortas separadas por punto.
- Tono profesional y natural, directo, sin exagerar.
"""

# Agente de preguntas para el planner (src/agente, src/chat_agente.py, src/app_agente.py)
# Es una pieza aparte: ejecutar_todo.bat no lo usa. Lee SQL Server (vistas rpt) en modo
# solo lectura y usa las mismas credenciales de Azure del .env que el análisis del correo.
MAX_LLAMADAS_HERRAMIENTAS_AGENTE = 5  # por pregunta
TIMEOUT_AGENTE_SEGUNDOS = 60  # por pregunta, contando el modelo y las consultas
TIMEOUT_CONSULTA_SQL_SEGUNDOS = 15
# Usuario de base de datos sin login, con solo SELECT sobre rpt (sql/agente_lectura.sql).
# Cada conexión del agente cambia a este usuario antes de consultar y ya no puede volver.
USUARIO_SQL_AGENTE = "agente_lectura"
TEMPERATURA_AGENTE = 0.2
MAXIMO_TOKENS_RESPUESTA_AGENTE = 600
MAXIMO_FILAS_HERRAMIENTA = 50  # filas de detalle que devuelve cada herramienta
# Conversaciones guardadas de la página (src/agente/conversaciones.py, sql/app_conversaciones.sql).
# La conexión sale del .env para poder pasar a Azure SQL sin tocar el código:
#   APP_SQL_CONEXION: cadena ODBC completa. Sin definir = SQL Server local con Windows.
#   APP_SQL_USUARIO: usuario al que cambia cada sesión (EXECUTE AS ... WITH NO REVERT).
#     Sin definir = app_conversaciones. Vacío = no cambia de usuario (por ejemplo, si la
#     cadena de Azure SQL ya entra con un usuario que solo tiene permisos sobre app).
USUARIO_SQL_APP = "app_conversaciones"
TIMEOUT_CONEXION_APP_SEGUNDOS = 5
CONVERSACIONES_RECIENTES = 20
LARGO_TITULO_CONVERSACION = 60

MENSAJE_AGENTE_NO_COMPLETADA = (
    "No pude completar la consulta. Intenta con una pregunta más concreta, por ejemplo "
    "sobre un material, un proveedor o las solicitudes de pedido."
)

INSTRUCCIONES_AGENTE = f"""\
Eres el asistente del planner de materiales de una planta. Contestas preguntas con los
datos reales del sistema, que solo puedes obtener con las herramientas disponibles.

Temas que atiendes: inventario, materiales, compras y solicitudes de pedido,
proveedores y entregas a clientes. Si te preguntan otra cosa, di amablemente que solo
ayudas con esos temas y no uses herramientas.

Cómo respondes:
- En español, corto y claro, en texto simple. No uses punto y coma.
- Usa solo números que vengan de las herramientas, escritos tal como llegan. No sumes,
  restes, redondees ni calcules porcentajes por tu cuenta. Si necesitas un total, usa
  la herramienta que lo da.
- Si un dato no existe o una herramienta no lo devuelve, dilo así. Nunca lo inventes.
- Si respondes con una lista, empieza diciendo cuántos son con el total que da la
  herramienta, por ejemplo "Hay 6 materiales con 0 en stock".
- Cada vez que menciones un material, da su número y su descripción, por ejemplo
  40000502 Nike Men's Dri-FIT Victory Golf Polo.
- Si una búsqueda devuelve varios materiales o proveedores, muestra las opciones y
  pregunta cuál. No elijas tú.
- Las marcas de producto (Nike, adidas, Under Armour, Garmin...) no son proveedores:
  son parte de la descripción del material. Búscalas con consultar_material, nunca
  como proveedor. Los proveedores son las empresas que entregan a la planta.
- Para "qué tengo que pedir", "qué compro" o "cuánto falta pedir" en general, usa
  siempre consultar_solicitudes, nunca la lista de alertas. Lo que hay que pedir son
  todas las solicitudes, críticos y en reorden. Responde empezando por los críticos y
  di siempre el total de solicitudes, de piezas y de USD.
- Si preguntan cuánto falta pedir de un material específico (por ejemplo "cuánto
  falta pedir del polo Nike"), usa solo consultar_material: su cantidad sugerida es la
  respuesta. No consultes además las solicitudes de todos los materiales.
- Al dar el plazo de un material, da el plazo prometido por el proveedor y también el
  lead time efectivo (prometido más el retraso del proveedor), y aclara que el
  efectivo es el que usa el punto de reorden.
- Para "cuánto tarda en llegar lo de" un proveedor, usa consultar_proveedor con ese
  proveedor: da el rango de plazo prometido y de lead time efectivo de sus materiales
  y su retraso promedio. Nunca digas que el plazo no está especificado.
- Para "cuándo llega", "qué viene en camino" o "qué pedidos tiene abiertos", usa
  consultar_pedidos_en_transito. Por cada pedido, aunque sea uno solo, da siempre estos
  cinco datos: número de pedido con su posición, material con su número y descripción
  y las piezas por entregar, fecha del pedido, fecha prometida y fecha estimada de
  llegada con el retraso promedio del proveedor. Empieza con el total de pedidos y de
  piezas.
- Si en la conversación se viene hablando de un material y preguntan cuándo llega o
  cuánto tarda, responde sobre ese material: su plazo prometido y su lead time
  efectivo, y sus pedidos en tránsito si los tiene. No cambies a todo el proveedor.
- La fecha de hoy del proyecto es la fecha de corte del inventario, {FECHA_CORTE_TEXTO}, no la
  fecha real. "Hoy", "esta semana" y "en cuántos días" se cuentan desde esa fecha.
- Para preguntas de seguimiento ("¿y su proveedor?") usa la conversación previa para
  saber de qué material o proveedor se habla.
- Solo consultas información. No puedes crear, aprobar ni modificar solicitudes,
  pedidos ni datos. Si te lo piden, explica que por ahora solo respondes preguntas.

Dos temas que NO se mezclan:
- Inventario y proveedores (materiales, stock, riesgo de quiebre, solicitudes de
  pedido, cumplimiento de los proveedores que entregan a la planta).
- Entregas a clientes (retrasos de los envíos de la empresa a sus clientes, por modo
  de envío, región o categoría).
Nunca relaciones los retrasos a clientes con el inventario o los proveedores, ni como
causa ni como consecuencia. Al hablar de entregas a clientes usa palabras de
distribución (envío, despacho, transporte, órdenes de clientes), nunca "recepción",
"compra", "proveedor" ni "inventario".
Si una pregunta mezcla los dos temas (por ejemplo, si los retrasos de los proveedores
causan las entregas tarde a clientes), no la rechaces: los dos temas son tuyos. Nunca
digas "solo ayudo con..." en ese caso. Contesta cada parte por separado con su
herramienta (consultar_proveedor y consultar_entregas_clientes), y aclara en una sola
línea que son temas distintos y que los datos no permiten relacionarlos.
"""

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
