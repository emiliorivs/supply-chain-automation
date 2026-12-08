"""Consultas fijas del agente sobre las vistas rpt: el único SQL que puede correr.

Son textos constantes con parámetros (?). Las herramientas solo los combinan con otros
fragmentos de este archivo; nunca con texto del modelo o del usuario.
"""

from agente.lectura import SIN_ACENTOS

ESTADO_CRITICO = "CRÍTICO"
ESTADO_REORDEN = "REORDEN"
SI = "SÍ"

SELECT_MATERIAL = """
SELECT r.[Material], m.[Descripción], m.[Categoría], m.[Clase ABC], r.[Estado],
       r.[Stock disponible], r.[En tránsito], r.[Stock de seguridad], r.[Punto de reorden],
       r.[Días de cobertura], r.[Riesgo de quiebre], r.[Cantidad sugerida],
       r.[Valor de compra], r.[Plazo de entrega en días], r.[Retraso del proveedor en días],
       r.[Lead time efectivo en días], r.[Proveedor], p.[Nombre proveedor]
FROM rpt.reorden AS r
JOIN rpt.materiales AS m ON m.[Material] = r.[Material]
JOIN rpt.proveedores AS p ON p.[Proveedor] = r.[Proveedor]
"""
ORDEN_PRIORIDAD = " ORDER BY r.[Orden del estado], r.[Días de cobertura], r.[Material]"
FILTRO_EN_ALERTA = " AND (r.[Estado] IN (?, ?) OR r.[Riesgo de quiebre] = ?)"
FILTROS_TIPO_ALERTA = {
    "todos": ("", ()),
    "critico": (" AND r.[Estado] = ?", (ESTADO_CRITICO,)),
    "reorden": (" AND r.[Estado] = ?", (ESTADO_REORDEN,)),
    "riesgo_quiebre": (" AND r.[Riesgo de quiebre] = ?", (SI,)),
    # Todos los materiales con 0 piezas disponibles, estén o no en alerta.
    "sin_stock": (" AND r.[Stock disponible] = 0", ()),
}

SELECT_VALOR_INVENTARIO = """
SELECT SUM([Valor libre utilización]) AS [Libre], SUM([Valor en control de calidad]) AS [Calidad],
       SUM([Valor stock bloqueado]) AS [Bloqueado]
FROM rpt.inventario WHERE [Material] = ?
"""

SELECT_PROVEEDORES = f"""
SELECT p.[Proveedor], p.[Nombre proveedor], p.[Nombre corto], p.[País]
FROM rpt.proveedores AS p
WHERE p.[Proveedor] = ? OR p.[Nombre proveedor] {SIN_ACENTOS} LIKE ? ESCAPE '\\'
   OR p.[Nombre corto] {SIN_ACENTOS} LIKE ? ESCAPE '\\'
ORDER BY p.[Proveedor]
"""

SELECT_CUMPLIMIENTO = """
SELECT p.[Proveedor], p.[Nombre proveedor], p.[País], COUNT(e.[Material]) AS [Entregas],
       AVG(CAST(e.[A tiempo] AS float)) AS [A tiempo],
       AVG(CAST(e.[Días de retraso] AS float)) AS [Retraso]
FROM rpt.proveedores AS p
LEFT JOIN rpt.entradas_mercancia AS e ON e.[Proveedor] = p.[Proveedor]
GROUP BY p.[Proveedor], p.[Nombre proveedor], p.[País]
ORDER BY [A tiempo] ASC, p.[Proveedor]
"""

# Pedidos de compra abiertos (ME2N) con el retraso promedio histórico de su proveedor
# (MB51), el mismo dato con que el pipeline estima la llegada del tránsito.
SELECT_PEDIDOS_TRANSITO = """
SELECT c.[Pedido], c.[Posición], c.[Material], m.[Descripción], c.[Proveedor],
       p.[Nombre proveedor], c.[Cantidad pedida], c.[Cantidad por entregar],
       c.[Fecha del pedido], c.[Fecha prometida de entrega], e.[Retraso]
FROM rpt.compras_abiertas AS c
JOIN rpt.materiales AS m ON m.[Material] = c.[Material]
JOIN rpt.proveedores AS p ON p.[Proveedor] = c.[Proveedor]
LEFT JOIN (
    SELECT [Proveedor], AVG(CAST([Días de retraso] AS float)) AS [Retraso]
    FROM rpt.entradas_mercancia GROUP BY [Proveedor]
) AS e ON e.[Proveedor] = c.[Proveedor]
WHERE c.[Cantidad por entregar] > 0
"""
ORDEN_PEDIDOS = " ORDER BY c.[Fecha prometida de entrega], c.[Pedido], c.[Posición]"

SELECT_MATERIALES = "SELECT [Material], [Descripción] FROM rpt.materiales AS m"
SIN_ESPACIOS = f"REPLACE(m.[Descripción], ' ', '') {SIN_ACENTOS} LIKE ? ESCAPE '\\'"

# Entregas a clientes (DataCo). Modo y región son de la orden: se cuentan una vez por
# orden. La categoría es de la línea: se cuenta por línea. Igual que el Excel.
ORDENES = """
WITH ordenes AS (
    SELECT [ID Orden], MAX([ID Modo]) AS [ID Modo], MAX([ID Región]) AS [ID Región],
           MAX([Tarde]) AS [Tarde], MAX([Retraso en días]) AS [Retraso]
    FROM rpt.pedidos GROUP BY [ID Orden]
)
"""
METRICAS = """
       COUNT(*) AS [Cantidad], AVG(CAST(o.[Tarde] AS float)) AS [Tarde],
       AVG(CAST(o.[Retraso] AS float)) AS [Retraso],
       AVG(CASE WHEN o.[Tarde] = 1 THEN CAST(o.[Retraso] AS float) END) AS [Retraso si tarde]
"""
CONSULTAS_ENTREGAS = {
    "total": (ORDENES + "SELECT N'Todas las órdenes' AS [Grupo]," + METRICAS + "FROM ordenes AS o"),
    "modo_envio": (
        ORDENES
        + "SELECT me.[Modo de envío] AS [Grupo],"
        + METRICAS
        + "FROM ordenes AS o JOIN rpt.modos_envio AS me ON me.[ID Modo] = o.[ID Modo] "
        "GROUP BY me.[Modo de envío] ORDER BY [Tarde] DESC"
    ),
    "region": (
        ORDENES
        + "SELECT re.[Región] + ' (' + re.[Mercado] + ')' AS [Grupo],"
        + METRICAS
        + "FROM ordenes AS o JOIN rpt.regiones AS re ON re.[ID Región] = o.[ID Región] "
        "GROUP BY re.[Región], re.[Mercado] ORDER BY [Tarde] DESC"
    ),
    "categoria": (
        "SELECT m.[Categoría] AS [Grupo],"
        + METRICAS.replace("o.[Retraso]", "o.[Retraso en días]")
        + "FROM rpt.pedidos AS o JOIN rpt.materiales AS m ON m.[Material] = o.[Material] "
        "GROUP BY m.[Categoría] HAVING COUNT(*) >= ? ORDER BY [Tarde] DESC"
    ),
}
