# Automatización de Supply Chain: retrasos de entrega y reorden de inventario

[English version](../README.md)

![Demo: Power Automate corre el pipeline de Python, actualiza el tablero de Power BI y manda el correo semanal](demo.gif)

Cada semana un planner de materiales responde las mismas preguntas: qué materiales están
por agotarse, qué comprar y a qué proveedor, cuánto va a costar y qué proveedores y modos
de envío vienen tarde. Hacerlo a mano implica exportar reportes de SAP, cruzarlos en
Excel, actualizar un tablero y mandar los resultados por correo.

Este proyecto hace toda esa rutina con un solo comando. Python valida los datos y calcula
la propuesta de reorden, SQL Server la guarda, Power BI la muestra y Power Automate
Desktop actualiza el tablero y manda el correo semanal con el PDF y el reporte de Excel
adjuntos.

## Qué hace

1. Valida los datos de pedidos y se detiene si algo está mal.
2. Simula inventario, pedidos de compra abiertos y entradas de mercancía al estilo SAP.
3. Aplica las reglas de reorden (clase ABC, stock de seguridad, punto de reorden, lead
   time) y arma una propuesta de compra por proveedor, además de un reporte de Excel.
4. Carga todo en SQL Server en tres capas: `raw` (el origen tal como llega), `dw`
   (modelo estrella) y `rpt` (vistas que lee Power BI).
5. Genera el proyecto de Power BI (modelo y reporte) desde Python, así el tablero
   siempre coincide con la base.
6. Power Automate actualiza el tablero, lo exporta a PDF y manda el correo.

Cada paso es un script aparte en `src/`. `ejecutar_todo.bat` los corre en orden, se
detiene en el primero que falle y devuelve su código de salida, para que Power Automate
sepa cuándo parar.

### Funciones de IA

Sobre el reporte agregué dos funciones, las dos con Azure OpenAI (gpt-4.1-mini):

- **Análisis de la semana en el correo.** El modelo recibe los resultados de la semana,
  ya calculados por Python, y escribe de 4 a 6 oraciones con hallazgos y
  recomendaciones. No calcula nada. Antes de que el texto entre al correo, el código
  revisa que cada número que trae esté en los datos que recibió el modelo. Si un número
  no coincide, el análisis se descarta y el correo sale sin él.
- **Agente de preguntas para el planner.** Un chat, en la terminal o en una página local
  de Streamlit, que contesta preguntas como "¿Qué materiales están en riesgo de
  quiebre?" o "¿Cuándo llegan las piezas del Smartwatch?" con datos al momento. El
  modelo nunca escribe SQL: solo puede llamar seis consultas fijas con parámetros, a
  través de un usuario de base de datos que solo puede leer las vistas de `rpt`.

El agente no es parte del pipeline semanal. Sin credenciales de Azure, el pipeline corre
igual y el correo sale sin el análisis.

## Datos reales y simulados

Los pedidos son reales: el dataset DataCo Smart Supply Chain de Kaggle, con 180,519
líneas de pedido de enero de 2015 a enero de 2018, con productos, precios, modos de
envío, regiones y fechas de entrega.

DataCo no trae inventario ni proveedores, así que los simulo al estilo de los reportes
de SAP, con una semilla fija para que cada corrida dé el mismo resultado:

- 8 proveedores con su país y lead time
- Una foto del stock por almacén (MB52)
- Pedidos de compra abiertos en tránsito (ME2N)
- Un año de entradas de mercancía con fecha prometida y real (MB51)

El análisis de retrasos de entrega usa solo datos reales. Los números de inventario
muestran cómo funciona el método, no una operación real. Los productos son artículos
deportivos y electrónica, pero el mismo método aplica a una planta automotriz.

## Resultados clave

- 62,897 órdenes analizadas: 57.3% llegaron tarde, y First Class llegó tarde todas las
  veces.
- 118 materiales: 22 críticos, 16 en reorden y 18 con riesgo de quiebre.
- $188,789 por comprar en 36 solicitudes de pedido (3,767 piezas).
- Solo 20 de los 22 materiales críticos generan solicitud. Los otros 2 ya están
  cubiertos por un pedido en tránsito (20 críticos + 16 en reorden = 36).
- Solo 3 de los 8 proveedores cumplen la meta de 90% a tiempo. Los dos peores están en
  50.9% y 58.8%.
- Una corrida completa del pipeline bajó de unos 70 s a unos 28 s, gracias a una caché
  en Parquet y a cargar SQL Server solo cuando cambian los datos.
- Costo de IA: unos 0.002 USD por el análisis semanal y de 0.001 a 0.003 USD por
  pregunta al agente.

## Capturas

Power BI, página de retrasos de entrega:

![Tablero de Power BI, página de retrasos de entrega](dashboard_retrasos.png)

Power BI, página de inventario y reorden:

![Tablero de Power BI, página de inventario y reorden](dashboard_inventario.png)

Reporte de Excel, hoja de resumen:

![Hoja de resumen del reporte de Excel con tarjetas de KPI](reporte_reorden_y_retrasos.png)

SQL Server con los esquemas `raw`, `dw` y `rpt`:

![Explorador de objetos de SQL Server con los esquemas raw, dw y rpt](sql_esquemas.png)

Flujo de Power Automate Desktop:

![Flujo de Power Automate Desktop](power_automate.png)

Correo semanal con el PDF y el Excel adjuntos:

![Correo semanal con el PDF y el Excel adjuntos](correo.png)

Agente del planner en la página de Streamlit:

![Página de Streamlit del agente del planner contestando qué pedir esta semana](agente.png)

## Cómo correrlo

Necesitas Windows con Python 3.11+, SQL Server Express (instancia
`localhost\SQLEXPRESS` con autenticación de Windows), ODBC Driver 17 o 18 for SQL Server
y Power BI Desktop.

1. Clona el repositorio e instala las dependencias:
   ```
   git clone https://github.com/emiliorivs/supply-chain-automation.git
   cd supply-chain-automation
   pip install -r requirements.txt
   ```
2. Descarga el dataset de DataCo de Kaggle (busca "DataCo SMART SUPPLY CHAIN FOR BIG
   DATA ANALYSIS") y copia `DataCoSupplyChainDataset.csv` en `datos/`.
3. Corre `ejecutar_todo.bat`. Deja un log de cada corrida en `logs/`. También puedes
   correr cada paso por separado con `python src/<script>.py`.
4. Abre `powerbi/Dashboard_SupplyChain.pbip` en Power BI Desktop y pulsa Actualizar. La
   primera vez elige Windows > Usar mis credenciales actuales y acepta el aviso de
   conexión sin cifrar (es una instancia local).

Si tu instancia de SQL Server tiene otro nombre, cambia `SERVIDOR_SQL` en
`src/config.py`.

Las funciones de IA, los usuarios de base de datos del agente, las pruebas y el flujo de
Power Automate necesitan unos pasos más. Están en los detalles técnicos:

- [Configurar las funciones de IA](detalles_tecnicos.md#configurar-las-funciones-de-ia)
- [Pruebas](detalles_tecnicos.md#pruebas)
- [Power Automate Desktop](detalles_tecnicos.md#power-automate-desktop)

El mismo documento explica la estructura del código, la base de datos, las validaciones
de la IA y las fórmulas de reorden.

## Tecnologías

- Python 3.11: pandas, NumPy, openpyxl, pyodbc, pyarrow, pytest, ruff
- SQL Server Express y T-SQL
- Power BI (proyecto PBIP con modelo TMDL y reporte PBIR) y DAX
- Azure OpenAI con structured outputs y function calling
- Streamlit
- Power Automate Desktop

## Estructura del proyecto

```
├── ejecutar_todo.bat   corre todo el pipeline (lo llama Power Automate)
├── src/                código Python: pasos del pipeline, análisis con IA y agente
├── sql/                consultas de práctica y scripts de los usuarios de base de datos del agente
├── pruebas/            pruebas de las herramientas del agente y casos de prueba con IA
├── powerbi/            proyecto de Power BI (modelo y reporte)
├── docs/               detalles técnicos, flujo de Power Automate y capturas
└── datos/              aquí va el CSV de DataCo (no está en el repositorio)
```

Al correr el pipeline también se crean `salidas/` (archivos estilo SAP, reporte de Excel
y cuerpo del correo), `reportes/` (PDF del tablero) y `logs/`.

## Mejoras futuras

- Conectarlo a un SAP real en lugar de los archivos simulados MB52, ME2N y MB51, con
  RFC/BAPI, OData o exportaciones programadas de reportes. El resto del pipeline
  conservaría los mismos formatos de archivo.
- Pronosticar la demanda por material, con estacionalidad y tendencia, en lugar de usar
  el promedio histórico, y dimensionar el stock de seguridad con el error del
  pronóstico.
