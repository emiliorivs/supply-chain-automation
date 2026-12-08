-- ============================================================================
-- Usuario de solo lectura para el agente del planner (src/agente).
--
-- agente_lectura es un usuario de base de datos SIN login: nadie puede conectarse
-- con él. El agente se conecta con autenticación de Windows y, en cada conexión,
-- cambia a este usuario con EXECUTE AS USER ... WITH NO REVERT. Desde ese momento
-- SQL Server aplica solo los permisos de agente_lectura y la sesión no puede volver
-- a los permisos originales.
--
-- Permisos: únicamente SELECT sobre el esquema rpt. Las vistas de rpt leen las
-- tablas de dw por encadenamiento de propiedad (mismo dueño, dbo), así que no hace
-- falta ningún permiso sobre dw ni raw.
--
-- Se puede correr las veces que haga falta (por ejemplo, si se recrea la base).
-- El pipeline (ejecutar_todo.bat) no borra la base ni el esquema rpt, así que el
-- usuario y su permiso sobreviven a cada ejecución.
-- ============================================================================
USE [SupplyChain];

IF DATABASE_PRINCIPAL_ID(N'agente_lectura') IS NULL
    CREATE USER [agente_lectura] WITHOUT LOGIN;

GRANT SELECT ON SCHEMA::[rpt] TO [agente_lectura];
