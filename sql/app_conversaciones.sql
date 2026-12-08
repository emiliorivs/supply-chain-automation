-- ============================================================================
-- Esquema app: conversaciones guardadas de la página del agente (src/app_agente.py).
--
-- Separado de raw, dw y rpt: el pipeline (ejecutar_todo.bat) solo crea y borra
-- objetos de esos tres esquemas y nunca toca app.
--
-- app_conversaciones es un usuario de base de datos SIN login: la página se conecta
-- y cambia a él con EXECUTE AS USER ... WITH NO REVERT. Solo puede leer, agregar,
-- cambiar y borrar filas del esquema app. No puede crear tablas ni ver raw, dw o rpt.
--
-- agente_lectura (el usuario del agente) no puede ver el esquema app.
--
-- Se puede correr las veces que haga falta: no borra datos.
--   sqlcmd -S localhost\SQLEXPRESS -E -C -b -i sql\app_conversaciones.sql
-- ============================================================================
USE [SupplyChain];
GO

IF SCHEMA_ID(N'app') IS NULL
    EXEC(N'CREATE SCHEMA [app]');
GO

-- Una fila por conversación. El título sale de la primera pregunta, recortado.
-- Las fechas se guardan en UTC, igual en SQL Server local que en Azure SQL.
IF OBJECT_ID(N'app.conversaciones', N'U') IS NULL
BEGIN
    CREATE TABLE [app].[conversaciones] (
        [id]          BIGINT IDENTITY(1, 1) NOT NULL
                      CONSTRAINT [PK_app_conversaciones] PRIMARY KEY,
        [titulo]      NVARCHAR(120) NOT NULL,
        [creada]      DATETIME2(0) NOT NULL
                      CONSTRAINT [DF_app_conversaciones_creada] DEFAULT SYSUTCDATETIME(),
        [actualizada] DATETIME2(0) NOT NULL
                      CONSTRAINT [DF_app_conversaciones_actualizada] DEFAULT SYSUTCDATETIME()
    );
    CREATE INDEX [IX_app_conversaciones_actualizada]
        ON [app].[conversaciones] ([actualizada] DESC);
END;
GO

-- Un mensaje del historial del agente por fila, en orden. "datos" guarda el mensaje
-- completo en JSON (incluidas las llamadas a herramientas y sus resultados), para que
-- el agente pueda seguir la conversación con todo su contexto. "contenido" es el texto
-- visible, para consultar sin abrir el JSON.
IF OBJECT_ID(N'app.mensajes', N'U') IS NULL
BEGIN
    CREATE TABLE [app].[mensajes] (
        [id]              BIGINT IDENTITY(1, 1) NOT NULL
                          CONSTRAINT [PK_app_mensajes] PRIMARY KEY,
        [conversacion_id] BIGINT NOT NULL
                          CONSTRAINT [FK_app_mensajes_conversacion]
                          REFERENCES [app].[conversaciones] ([id]) ON DELETE CASCADE,
        [orden]           INT NOT NULL,
        [rol]             NVARCHAR(20) NOT NULL,
        [contenido]       NVARCHAR(MAX) NULL,
        [datos]           NVARCHAR(MAX) NOT NULL
                          CONSTRAINT [CK_app_mensajes_datos_json] CHECK (ISJSON([datos]) = 1),
        [creado]          DATETIME2(0) NOT NULL
                          CONSTRAINT [DF_app_mensajes_creado] DEFAULT SYSUTCDATETIME(),
        CONSTRAINT [UQ_app_mensajes_orden] UNIQUE ([conversacion_id], [orden])
    );
END;
GO

-- Usuario de la página: solo filas del esquema app.
IF DATABASE_PRINCIPAL_ID(N'app_conversaciones') IS NULL
    CREATE USER [app_conversaciones] WITHOUT LOGIN;
GO
GRANT SELECT, INSERT, UPDATE, DELETE ON SCHEMA::[app] TO [app_conversaciones];
GO

-- El agente no ve las conversaciones: se le niega explícitamente el esquema app.
IF DATABASE_PRINCIPAL_ID(N'agente_lectura') IS NOT NULL
    DENY SELECT, VIEW DEFINITION ON SCHEMA::[app] TO [agente_lectura];
GO
