# Detalles técnicos

Complemento del [README](../README.md): diseño del código, la base de datos, los datos
simulados y las fórmulas.

## Pasos del pipeline

| Paso | Script (`src/`) | Salida |
|---|---|---|
| 1 | `validar_datos.py dataco` | Revisa el CSV de DataCo; se detiene si hay errores |
| 2 | `generar_inventario.py` | `salidas/maestro_materiales.csv`, `MB52_stock_almacen.csv`, `ME2N_pedidos_abiertos.csv` |
| 3 | `generar_entradas.py` | `salidas/MB51_entradas_mercancia.csv` (historial de entradas, simulado) |
| 4 | `validar_datos.py simulados` | Revisa maestro, MB52, ME2N y MB51; se detiene si hay errores |
| 5 | `analizar_reorden.py` | `salidas/reporte_reorden_y_retrasos.xlsx` y `salidas/cuerpo_correo.txt` |
| 6 | `preparar_tablas.py` | `salidas/tablas_modelo/*.csv` (modelo estrella) |
| 7 | `cargar_sql.py` | Base `SupplyChain` en SQL Server: esquemas `raw`, `dw` y `rpt` |
| 8 | `generar_pbip.py` | `powerbi/Dashboard_SupplyChain.pbip` (lee de SQL Server) |

## Estructura del código

Los scripts de `src/` son los pasos del pipeline y solo arman el flujo; la lógica vive en
módulos compartidos y en paquetes con una sola responsabilidad cada uno:

| Módulo o paquete | Contenido |
|---|---|
| `config.py` | Rutas, conexión a SQL Server, supuestos de la simulación, paleta y metas de los KPI |
| `esquema.py` | Definición única del modelo estrella: columnas, tipos, llaves, relaciones y vistas |
| `dataco.py` | Lectura de DataCo (con caché Parquet) y reglas comunes |
| `correo.py` | Cuerpo del correo semanal en texto simple |
| `simulacion/` | Datos simulados estilo SAP: `maestro`, `mb52`, `me2n` |
| `validacion/` | Validador genérico (`validador`) y reglas de `fuente_dataco` y `simulados` |
| `analisis/` | `lectura` de archivos SAP, `reglas_reorden`, `propuesta` de compra y `retrasos` |
| `excel/` | Reporte de Excel: `estilos`, `tablas`, `tarjetas`, hoja `resumen` y `reporte` |
| `basedatos/` | SQL Server: `conexion`, `estructura` (DDL, esquemas), `carga` y `huellas` |
| `pbip/` | Power BI: medidas DAX, `modelo` TMDL, `formato`, `visuales`, `encabezado`, páginas, `tema` y `reporte` |

- **Validación de datos:** `validar_datos.py` revisa columnas obligatorias, fechas válidas y
  dentro de rango, cantidades y precios no negativos, llaves sin duplicados y llaves que
  existan en el maestro. Reporta todos los problemas a la vez y termina con código 1, así
  `ejecutar_todo.bat` se detiene y Power Automate detecta el error.
- **Metas del dashboard:** se cambian en `METAS` de `src/config.py`; después se corre
  `python src/generar_pbip.py`.
- **Logs:** cada ejecución deja un log en `logs/` con lo que hizo cada paso y cuánto tardó
  (líneas `[tiempo]`).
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
| `rpt` | 9 vistas para Power BI con solo las columnas que usa el tablero y nombres claros | En cada ejecución |

- **Llaves:** 12 llaves primarias y 12 foráneas, según `LLAVES` y `RELACIONES` de
  `esquema.py`. Antes de tocar la base se revisa que ninguna llave se repita y que cada
  llave foránea exista en su dimensión.
- **Vistas:** Power BI lee de `rpt`, no de las tablas. `generar_pbip.py` comprueba que todo
  lo que usan las medidas y los visuales exista en las vistas.
- La carga es una sola transacción: si falla, queda la carga anterior completa.
- `sql/consultas.sql` tiene 3 consultas de práctica sobre `dw` (CTE, JOIN, funciones de ventana).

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
