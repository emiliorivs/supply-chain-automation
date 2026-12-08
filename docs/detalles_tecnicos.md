# Detalles técnicos

Complemento del [README](../README.md) ([en español](README.es.md)): cómo configurar la
IA y Power Automate, el diseño del código, la base de datos, los datos simulados, la capa
de IA, las pruebas y las fórmulas.

## Pasos del pipeline

| Paso | Script (`src/`) | Salida |
|---|---|---|
| 1 | `validar_datos.py dataco` | Revisa el CSV de DataCo; se detiene si hay errores |
| 2 | `generar_inventario.py` | `salidas/maestro_materiales.csv`, `MB52_stock_almacen.csv`, `ME2N_pedidos_abiertos.csv` |
| 3 | `generar_entradas.py` | `salidas/MB51_entradas_mercancia.csv` (historial de entradas, simulado) |
| 4 | `validar_datos.py simulados` | Revisa maestro, MB52, ME2N y MB51; se detiene si hay errores |
| 5 | `analizar_reorden.py` | `salidas/reporte_reorden_y_retrasos.xlsx`, `salidas/analisis_ia.txt` y `salidas/cuerpo_correo.txt` |
| 6 | `preparar_tablas.py` | `salidas/tablas_modelo/*.csv` (modelo estrella) |
| 7 | `cargar_sql.py` | Base `SupplyChain` en SQL Server: esquemas `raw`, `dw` y `rpt` |
| 8 | `generar_pbip.py` | `powerbi/Dashboard_SupplyChain.pbip` (lee de SQL Server) |

El agente de preguntas (`chat_agente.py` y `app_agente.py`) no es parte del pipeline:
`ejecutar_todo.bat` no lo usa.

## Configurar las funciones de IA

El pipeline funciona sin esto: el correo sale sin la sección de análisis.

1. **Crea el `.env`** en la raíz del proyecto con tu despliegue de Azure OpenAI. Está en
   `.gitignore` y la key nunca se imprime ni se escribe en el log.
   ```
   AZURE_OPENAI_ENDPOINT=https://<tu-recurso>.openai.azure.com/
   AZURE_OPENAI_KEY=<tu-key>
   AZURE_OPENAI_DEPLOYMENT=<nombre-de-tu-despliegue>
   ```
2. **Crea el usuario de solo lectura del agente** (una vez, después de que la primera
   corrida del pipeline cree la base; se puede repetir sin problema):
   ```
   sqlcmd -S localhost\SQLEXPRESS -E -C -b -i sql/agente_lectura.sql
   ```
3. **Crea el esquema `app` para las conversaciones guardadas** (una vez; nunca borra datos):
   ```
   sqlcmd -S localhost\SQLEXPRESS -E -C -b -i sql/app_conversaciones.sql
   ```
   Crea `app.conversaciones`, `app.mensajes` y el usuario `app_conversaciones`, que solo
   puede leer y escribir filas de `app`. Sin este paso la página contesta igual y avisa
   "Historial no disponible" en la barra lateral.
4. **Opcional:** guardar las conversaciones en Azure SQL (ver
   [Conversaciones en Azure SQL](#conversaciones-en-azure-sql)).

Para usar el agente: `python src/chat_agente.py` en la terminal, o
`python -m streamlit run src/app_agente.py` para la página web (http://localhost:8501).

## Power Automate Desktop

Para importar el flujo:

1. Crea un flujo nuevo en Power Automate Desktop y abre el diseñador.
2. Abre `docs/flujo_power_automate.txt`, copia todo el texto y pégalo en el diseñador: las
   acciones se crean solas.
3. Reemplaza los marcadores: `<RUTA_PROYECTO>` (carpeta del proyecto),
   `<CARPETA_TEMP_DE_TU_USUARIO>` (normalmente `%LOCALAPPDATA%\Temp`),
   `<TU_CORREO>` (cuenta que envía en Outlook) y `<CORREO_DESTINO>` (destinatario).
4. Los pasos de Power BI usan atajos de teclado y un clic en coordenadas fijas. Revísalos
   según tu versión e idioma de Power BI y tu resolución de pantalla.

Lo que hace el flujo:

1. Ejecuta `ejecutar_todo.bat` y lee su código de salida. Si no es 0 (falló una validación
   o la carga), termina; el detalle está en `logs/`.
2. Abre el `.pbip` en Power BI Desktop, espera a que cargue y actualiza los datos desde
   SQL Server (Inicio > Actualizar).
3. Exporta el reporte a PDF (Archivo > Exportar > PDF), busca el PDF más reciente en la
   carpeta temporal de Power BI, lo copia a `reportes/` y lo renombra
   `Reporte_Supply_Chain_aaaa-MM-dd.pdf`.
4. Lee el cuerpo del correo de `salidas/cuerpo_correo.txt` y lo manda por Outlook con el
   PDF y el reporte de Excel adjuntos.

## Estructura del código

Los scripts de `src/` son los pasos del pipeline y solo arman el flujo; la lógica vive en
módulos compartidos y en paquetes con una sola responsabilidad cada uno:

| Módulo o paquete | Contenido |
|---|---|
| `config.py` | Rutas, conexión a SQL Server, supuestos de la simulación, paleta, metas de los KPI, instrucciones y límites de la IA |
| `esquema.py` | Definición única del modelo estrella: columnas, tipos, llaves, relaciones y vistas |
| `dataco.py` | Lectura de DataCo (con caché Parquet) y reglas comunes |
| `correo.py` | Cuerpo del correo semanal en texto simple, con la sección de análisis si pasó la validación |
| `simulacion/` | Datos simulados estilo SAP: `maestro`, `mb52`, `me2n` |
| `validacion/` | Validador genérico (`validador`) y reglas de `fuente_dataco` y `simulados` |
| `analisis/` | `lectura` de archivos SAP, `reglas_reorden`, `propuesta` de compra y `retrasos` |
| `excel/` | Reporte de Excel: `estilos`, `tablas`, `tarjetas`, hoja `resumen` y `reporte` |
| `basedatos/` | SQL Server: `conexion`, `estructura` (DDL, esquemas), `carga` y `huellas` |
| `pbip/` | Power BI: medidas DAX, `modelo` TMDL, `formato`, `visuales`, `encabezado`, páginas, `tema` y `reporte` |
| `ia/` | Análisis de la semana: `analisis` (pide y valida), `datos` (lo que se manda al modelo), `azure` (credenciales y costo) y `numeros` (detecta cifras inventadas) |
| `agente/` | Agente del planner: `agente` (lógica), `catalogo` (lo que ve el modelo y la ejecución segura), `herramientas`, `busquedas`, `fichas`, `consultas` (SQL fijo), `lectura` (conexión de solo lectura), `formatos`, `conversaciones` (esquema `app`) y `registro` (log) |

Las interfaces del agente son `chat_agente.py` (terminal) y `app_agente.py` (página de
Streamlit). `agente/agente.py` no tiene entrada ni salida de pantalla, así que las dos usan
la misma lógica.

- **Validación de datos:** `validar_datos.py` revisa columnas obligatorias, fechas válidas y
  dentro de rango, cantidades y precios no negativos, llaves sin duplicados y llaves que
  existan en el maestro. Reporta todos los problemas a la vez y termina con código 1, así
  `ejecutar_todo.bat` se detiene y Power Automate detecta el error.
- **Metas del dashboard:** se cambian en `METAS` de `src/config.py`; después se corre
  `python src/generar_pbip.py`.
- **Logs:** cada ejecución deja un log en `logs/` con lo que hizo cada paso y cuánto tardó
  (líneas `[tiempo]`), y los tokens y el costo aproximado del análisis con IA.
- **Estilo:** PEP 8 verificado con [ruff](https://docs.astral.sh/ruff/)
  (`ruff check .` y `ruff format --check .`).

## Rendimiento

- DataCo se lee del CSV una sola vez y se guarda en `datos/cache/dataco.parquet`; los demás
  pasos leen esa copia, con los mismos valores y tipos. Si el CSV cambia de tamaño o de
  fecha, la caché se regenera sola.
- `cargar_sql.py` solo recarga `raw.dataco` y el modelo de `dw` si su origen cambió. Lo
  comprueba con una huella SHA-256 de los archivos y de la definición de las tablas,
  guardada como propiedad extendida en SQL Server. El historial, las vistas y la validación
  de conteos corren siempre. `python src/cargar_sql.py --recargar-todo` fuerza la carga
  completa.

| | Antes | Después, datos nuevos | Después, corrida normal |
|---|---|---|---|
| Pipeline completo | ~70 s | ~62 s | ~28 s |

## Base de datos SQL Server

| Esquema | Contenido | Se recarga |
|---|---|---|
| `raw` | `raw.dataco`: el CSV de DataCo tal como llega, 180,519 filas sin filtrar, sin `Customer Email` ni `Customer Password` | Solo si el CSV cambió |
| `dw` | Modelo estrella: 5 dimensiones (`dim_*`) y 5 hechos (`fact_*`), más `dw.historial_reorden` | El modelo, solo si cambió; el historial nunca se borra: cada ejecución agrega su foto |
| `rpt` | 9 vistas para Power BI con solo las columnas que usa el tablero y nombres claros, más `rpt.compras_abiertas`, que lee solo el agente | En cada ejecución |
| `app` | Conversaciones de la página del agente: `app.conversaciones` y `app.mensajes` | Nunca: el pipeline no lo toca |

- **Llaves:** 12 llaves primarias y 12 foráneas, según `LLAVES` y `RELACIONES` de
  `esquema.py`. Antes de tocar la base se revisa que ninguna llave se repita y que cada
  llave foránea exista en su dimensión.
- **Vistas:** Power BI lee de `rpt`, no de las tablas. Las columnas de cada vista están en
  `VISTAS` (Power BI) y `VISTAS_SOLO_SQL` (agente) de `esquema.py`, y `generar_pbip.py`
  comprueba que todo lo que usan las medidas y los visuales exista en las vistas.
- La carga es una sola transacción: si falla, queda la carga anterior completa.
- `sql/consultas.sql` tiene 3 consultas de práctica sobre `dw` (CTE, JOIN, funciones de ventana).

### Usuarios de base de datos sin login

Ninguno de los dos acepta conexiones propias. El código se conecta con autenticación de
Windows y, en cada conexión, cambia al usuario con `EXECUTE AS USER ... WITH NO REVERT`.
Desde ese momento SQL Server aplica solo sus permisos y la sesión no puede volver a los
originales.

| Usuario | Script | Permisos |
|---|---|---|
| `agente_lectura` | `sql/agente_lectura.sql` | Solo `SELECT` sobre `rpt`. Lee `dw` a través de las vistas por encadenamiento de propiedad (mismo dueño, `dbo`), sin permisos sobre `dw` ni `raw`. No puede ver `app`. |
| `app_conversaciones` | `sql/app_conversaciones.sql` | Leer, agregar, cambiar y borrar filas de `app`. No puede crear tablas ni ver `raw`, `dw` o `rpt`. |

Los dos scripts se pueden correr varias veces sin perder datos. `ejecutar_todo.bat` no
borra la base ni el esquema `rpt`, así que los usuarios y sus permisos sobreviven a cada
ejecución.

### Conversaciones en Azure SQL

La conexión de la página a `app` sale del `.env`, así que se puede mover a Azure SQL sin
tocar el código. Las dos variables son opcionales:

- `APP_SQL_CONEXION`: cadena ODBC completa. Sin definir, usa el SQL Server local con
  autenticación de Windows.
- `APP_SQL_USUARIO`: usuario al que cambia cada sesión. Sin definir, `app_conversaciones`.
  Vacío, no cambia de usuario (por ejemplo, si la cadena ya entra con un usuario que solo
  tiene permisos sobre `app`).

```
APP_SQL_CONEXION=DRIVER={ODBC Driver 18 for SQL Server};SERVER=tcp:<servidor>.database.windows.net,1433;DATABASE=SupplyChain;Authentication=ActiveDirectoryInteractive;UID=<correo>;Encrypt=yes;
```

En Azure SQL hay que correr antes `sql/app_conversaciones.sql` en esa base, sin la línea
`USE`. Si no hay conexión, la página sigue contestando sin guardar y lo avisa en la barra
lateral.

## Análisis de la semana con IA

- **Qué recibe el modelo (`ia/datos.py`):** solo resultados ya calculados, con los números
  como texto y el mismo formato que el Excel y el correo (por ejemplo `188,789` o `50.9%`),
  para que los copie tal cual. Van en dos temas separados: inventario y proveedores (KPIs,
  los 15 materiales críticos o con riesgo de quiebre más prioritarios, solicitudes y
  cumplimiento) y entregas a clientes. Si falta un KPI de clientes, no se manda nada: es
  mejor eso que mandarlo en el tema equivocado.
- **Qué devuelve:** JSON forzado por esquema (structured outputs) con una lista
  `renglones` de 4 a 6 oraciones. Las instrucciones, en `INSTRUCCIONES_IA` de `config.py`,
  piden no calcular nada, no mezclar los dos temas en un renglón, no usar vocabulario de
  compras en los renglones de clientes y escribir los montos como `188,789 USD`.
- **Validación (`ia/analisis.py`, `ia/numeros.py`):** se extrae cada número del texto y se
  compara contra los números del JSON enviado. `188,789`, `188789` y `188,789.0` cuentan
  como el mismo; las fechas se parten (`31/01/2018` da 31, 01 y 2018) y no se toman los
  dígitos pegados a letras, como los de `MB52`. Un número que no esté descarta el análisis.
  También se descarta si viene vacío o con punto y coma. Si tiene menos de 4 o más de 6
  renglones se usa igual y queda un aviso en el log.
- **Tolerancia a fallas:** sin `.env`, con error de conexión, timeout (30 s, un reintento)
  o validación fallida, `generar_analisis` devuelve `None` y el correo sale sin la sección.
  Nunca lanza excepciones ni detiene el pipeline. `ANALISIS_IA_ACTIVO = False` en
  `config.py` apaga la llamada.
- **Seguridad de la key:** se lee del `.env` (o del entorno) y nunca se imprime ni se
  escribe en el log; los mensajes de error se limpian antes de registrarse.
- **Costo:** unos 3,950 tokens por corrida (3,808 de entrada), ~0.002 USD con gpt-4.1-mini
  (0.40 USD por millón de tokens de entrada y 1.60 de salida, precios en `config.py`, solo
  para la estimación del log).

## Agente de preguntas para el planner

- **Herramientas:** seis funciones con SQL fijo y parámetros (`agente/consultas.py`). El
  modelo ve solo su nombre, su descripción y sus argumentos (`agente/catalogo.py`).
  `ejecutar_herramienta` revisa los argumentos y cualquier error vuelve al modelo como
  `{"error": ...}`, sin romper la conversación. Las seis son:
  - `consultar_material`: stock, en tránsito, stock de seguridad, punto de reorden,
    estado, cobertura, riesgo de quiebre y cantidad sugerida.
  - `consultar_proveedor`: lead time prometido y efectivo, % a tiempo y retraso promedio.
  - `listar_materiales_en_alerta`: materiales críticos, en reorden o con riesgo de quiebre.
  - `consultar_solicitudes`: solicitudes de pedido pendientes, por proveedor.
  - `consultar_pedidos_en_transito`: pedidos de compra abiertos con fecha prometida y
    llegada estimada.
  - `consultar_entregas_clientes`: retrasos de entregas a clientes, en total o por modo de
    envío, región o categoría.
- **Solo lectura:** cada conexión cambia al usuario `agente_lectura` (ver
  [Usuarios de base de datos sin login](#usuarios-de-base-de-datos-sin-login)) y cada
  consulta se deshace al terminar. No puede crear ni aprobar solicitudes.
- **Memoria:** recuerda la conversación, así que entiende seguimientos como "¿y su
  proveedor?".
- **Búsquedas:** un material se busca por número SAP o por parte de su nombre, sin importar
  acentos ni mayúsculas; si hay varios que coinciden, la herramienta devuelve las opciones.
  Un proveedor se busca por número SAP (`100106`) o parte del nombre (`Hanoi`).
- **Pedidos en tránsito:** `consultar_pedidos_en_transito` lee `rpt.compras_abiertas` y da,
  por pedido, la fecha del pedido, la fecha prometida y la llegada estimada: fecha prometida
  más el retraso promedio del proveedor en MB51, la misma regla con que el pipeline calcula
  el riesgo de quiebre.
- **Plazo por proveedor:** `consultar_proveedor` da el plazo prometido y el lead time
  efectivo de sus materiales (uno por uno, o el rango si son muchos) y su retraso promedio.
- **Límites (`config.py`):** 5 llamadas a herramientas y 60 segundos por pregunta, 50 filas
  de detalle por herramienta, 600 tokens de respuesta, temperatura 0.2. Si no termina,
  contesta con un mensaje fijo que sugiere una pregunta más concreta.
- **Fuera de tema:** preguntas que no son del planner se contestan sin llamar herramientas.
- **Fecha de hoy:** es la fecha de corte del inventario (31/01/2018, `FECHA_CORTE`), no la
  fecha real.
- **Log:** cada pregunta, sus herramientas y argumentos, tokens, costo y duración quedan en
  `logs/agente_AAAA-MM-DD.log`. Una pregunta típica usa de 1,800 a 5,200 tokens, entre
  0.001 y 0.003 USD.
- **Página de Streamlit:** `src/.streamlit/config.toml` la deja escuchando solo en
  `localhost`, sin estadísticas de uso ni detalles técnicos de errores en pantalla, y con
  tema claro siempre. Está junto al script, así que Streamlit lo lee sin importar desde
  dónde se corra. **Recientes** muestra las últimas 20 conversaciones, con el título tomado
  de la primera pregunta; al abrir una, el agente la sigue con todo su contexto, porque
  `app.mensajes` guarda cada mensaje completo en JSON, incluidas las llamadas a
  herramientas y sus resultados. **Borrar** la elimina después de confirmar.

## Pruebas

Las dos se corren desde la raíz del proyecto, con SQL Server iniciado y una corrida
reciente del pipeline.

### Sin IA (pytest)

`python -m pytest pruebas` llama a cada herramienta directo y compara sus números contra
consultas a `rpt` escritas aparte y contra el Excel del reporte. Casos difíciles: material
inexistente, búsquedas con varios resultados, acentos y mayúsculas, proveedor sin pedidos
en tránsito, materiales con 0 en stock y que ninguna herramienta devuelva "no especificado"
o vacíos cuando SQL sí tiene el dato. `test_columnas_sql.py` prueba, sin base de datos, la
revisión que compara las columnas de SQL Server contra `esquema.py`. Tarda menos de un
minuto y no gasta nada.

### Con IA (`pruebas/correr_casos_agente.py`)

- **Casos:** 20 en `pruebas/casos_agente.yaml`, en seis categorías (materiales,
  proveedores, qué pedir, seguimiento, clientes y trampas). Cada uno tiene la pregunta, qué
  herramientas debe usar y qué datos deben aparecer. El encabezado del YAML explica cada
  campo.
- **Valores esperados:** los calcula `pruebas/datos_sql.py` con SQL al momento de correr,
  así que siguen siendo correctos si cambian los datos. Para un caso nuevo que necesite otro
  dato, se agrega una función ahí.
- **Revisión sin volver a llamar al modelo:** que use las herramientas correctas y no más
  de las necesarias, que aparezcan los números esperados, que no traiga números que no dio
  ninguna herramienta (la misma revisión de `ia/numeros.py`) y que no diga "no
  especificado", "no tengo esa información" o parecido.
- **Tope de costo:** 0.10 USD por corrida. Antes de cada pregunta estima su costo y, si se
  pasaría, se detiene y avisa. `--tope 0.05` lo cambia. Una corrida completa cuesta unos
  0.04 USD.
- **Opciones:** `--solo-fallidas` (las que fallaron la última vez), `--categoria
  proveedores`, `--caso plazo_hanoi`, `--listar` (ver los casos sin gastar).
- **Resultado:** al final imprime una tabla con cada caso, si pasó o falló, por qué y el
  costo total. Sale con código 1 si algo falla o se alcanzó el tope. Las respuestas
  completas quedan en `salidas/pruebas_agente/ultima_corrida.json` (no se versiona) y el
  detalle de herramientas y tokens en `logs/pruebas_agente_AAAA-MM-DD.log`.

## Datos simulados

DataCo no trae inventario ni proveedores, así que el pipeline los simula con semilla fija
(siempre salen iguales) para demostrar el proceso de reorden:

- **Proveedores:** 8 proveedores inventados, con nombre, país, lead time y un nombre corto
  para las gráficas. Cualquier parecido con empresas reales es coincidencia.
- **Inventario (MB52):** foto de stock al 31/01/2018 por almacén, con stock en control de
  calidad o bloqueado y una mezcla controlada de escenarios (crítico, reorden, normal, exceso).
- **Pedidos abiertos (ME2N):** cantidades, entregas parciales y fechas prometidas; son más
  frecuentes en materiales bajos.
- **Entradas de mercancías (MB51):** un año de pedidos cerrados con fecha prometida y real.
  El cumplimiento de cada proveedor está en `CUMPLIMIENTO_PROVEEDOR` de `config.py`.
- **Solicitudes de pedido (ME51N):** hoja del Excel con la propuesta de compra lista para aprobar.
- **Maestro de materiales:** productos y demanda reales de DataCo; lead time, costo (60% del
  precio de venta) y lote mínimo son supuestos.

## Fórmulas principales

- **Lead time efectivo** = lead time del maestro + retraso promedio histórico del proveedor (MB51).
- **Stock de seguridad:** `SS = Z × σd × √LT efectivo`, con Z según la clase ABC (A 98%, B 95%, C 90%).
- **Punto de reorden:** `ROP = d̄ × LT efectivo + SS`. Nunca baja del valor del maestro.
- **Posición de inventario** = stock disponible + en tránsito (ME2N).
- **Estado:** CRÍTICO si el stock físico está bajo el SS; REORDEN si la posición está bajo el ROP.
- **Cantidad sugerida:** lleva la posición hasta `ROP + lote mínimo`, en múltiplos del lote.
  Un crítico ya cubierto por un pedido en tránsito pide 0: hay que agilizar ese pedido.
- **Riesgo de quiebre:** el stock se acaba antes de que llegue el siguiente reabastecimiento
  (pedido en tránsito + retraso del proveedor, o lead time efectivo si no hay pedido).
- **Cumplimiento de proveedor:** % de entregas con fecha real ≤ prometida. Meta 90%
  (verde ≥ 90%, amarillo ≥ 80%, rojo < 80%).
- **% entregas tarde:** se calcula por orden, no por línea de pedido.
