/* ==========================================================================
   consultas.sql - 3 consultas de práctica sobre la base SupplyChain
   Ejecutar en SSMS / Azure Data Studio conectado a localhost\SQLEXPRESS,
   o desde la terminal:
     sqlcmd -S localhost\SQLEXPRESS -E -C -d SupplyChain -i sql\consultas.sql
   Los nombres con espacios o acentos van entre corchetes: [Días reales].
   Los textos con acentos van con N delante (N'CRÍTICO'): N = texto Unicode.

   Esquemas: raw = datos tal como llegan (raw.dataco), dw = modelo estrella e
   historial (dw.fact_pedidos, dw.historial_reorden...), rpt = vistas para
   Power BI (rpt.pedidos, rpt.reorden...). Estas consultas leen de dw.
   ========================================================================== */
USE SupplyChain;
GO

/* --------------------------------------------------------------------------
   1) % de entregas tarde y retraso promedio por modo de envío
   Practica: CTE, SELECT DISTINCT, JOIN, GROUP BY, CASE y CAST.

   Una orden tiene varias líneas pero todas comparten el mismo envío, así que
   primero se deja UNA fila por orden (si no, las órdenes con más líneas
   pesarían más). Es el mismo criterio de la medida "% entregas tarde".
   -------------------------------------------------------------------------- */
WITH ordenes AS (
    SELECT DISTINCT [ID Orden], [ID Modo], [Tarde], [Retraso (días)]
    FROM dw.fact_pedidos
)
SELECT
    m.[Modo de envío],
    m.[Días prometidos],
    COUNT(*)                                          AS [Órdenes],
    CAST(100.0 * SUM(o.[Tarde]) / COUNT(*) AS DECIMAL(5, 1)) AS [% tarde],
    CAST(AVG(1.0 * o.[Retraso (días)]) AS DECIMAL(5, 2))     AS [Retraso promedio en días],
    CAST(AVG(CASE WHEN o.[Tarde] = 1 THEN 1.0 * o.[Retraso (días)] END)
         AS DECIMAL(5, 2))                                  AS [Retraso si tarde en días]
FROM ordenes AS o
JOIN dw.dim_modo_envio AS m ON m.[ID Modo] = o.[ID Modo]
GROUP BY m.[Modo de envío], m.[Días prometidos], m.[Orden modo]
ORDER BY m.[Orden modo];
GO

/* --------------------------------------------------------------------------
   2) Los 10 materiales más urgentes por comprar
   Practica: JOIN de hechos con 2 dimensiones, WHERE, TOP, ORDER BY con CASE
   y una función de ventana (SUM ... OVER) para el total por proveedor.

   Críticos primero; dentro de cada estado, el que tiene menos días de
   cobertura va arriba (igual que la tabla "Propuesta de compra").
   -------------------------------------------------------------------------- */
SELECT TOP (10)
    r.[Material],
    m.[Descripción],
    r.[Estado],
    p.[Nombre proveedor],
    r.[Stock disponible],
    r.[Stock seguridad],
    r.[Punto de reorden],
    r.[Días de cobertura],
    r.[Cantidad sugerida],
    r.[Valor compra],
    SUM(r.[Valor compra]) OVER (PARTITION BY r.[Proveedor]) AS [Total a comprar al proveedor]
FROM dw.fact_reorden AS r
JOIN dw.dim_material  AS m ON m.[Material]  = r.[Material]
JOIN dw.dim_proveedor AS p ON p.[Proveedor] = r.[Proveedor]
WHERE r.[Estado] <> N'OK'
ORDER BY r.[Orden estado], r.[Días de cobertura];
GO
/* Ojo: el total por proveedor se calcula ANTES del TOP (10): suma todos los
   materiales por pedir de ese proveedor, no solo los 10 que se muestran. */

/* --------------------------------------------------------------------------
   3) Evolución del historial: cuántos materiales hay en cada estado por
      ejecución y cuánto cambió el valor a comprar contra la ejecución anterior
   Practica: agregación condicional (SUM + CASE), CTE y LAG.

   Con datos reales esto muestra si la situación mejora o empeora. Aquí el
   inventario es simulado con semilla fija, así que cada ejecución repite la
   misma foto y la variación sale 0.
   -------------------------------------------------------------------------- */
WITH por_ejecucion AS (
    SELECT
        [Fecha ejecución],
        SUM(CASE WHEN [Estado] = N'CRÍTICO' THEN 1 ELSE 0 END) AS [Críticos],
        SUM(CASE WHEN [Estado] = N'REORDEN' THEN 1 ELSE 0 END) AS [En reorden],
        SUM(CASE WHEN [Estado] = N'OK'      THEN 1 ELSE 0 END) AS [OK],
        SUM([Valor compra])                                   AS [Valor a comprar]
    FROM dw.historial_reorden
    GROUP BY [Fecha ejecución]
)
SELECT
    [Fecha ejecución],
    [Críticos],
    [En reorden],
    [OK],
    [Valor a comprar],
    [Valor a comprar]
        - LAG([Valor a comprar]) OVER (ORDER BY [Fecha ejecución]) AS [Cambio vs ejecución anterior]
FROM por_ejecucion
ORDER BY [Fecha ejecución] DESC;
GO
