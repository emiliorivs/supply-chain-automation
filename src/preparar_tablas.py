"""Prepara las tablas limpias del modelo estrella y las guarda como CSV.

Hechos: fact_pedidos, fact_inventario, fact_reorden, fact_compras_abiertas.
Dimensiones: dim_material, dim_proveedor, dim_region, dim_modo_envio, dim_calendario.

Las columnas y tipos salen de esquema.ESQUEMA. Los CSV son la entrada de
cargar_sql.py, que los sube a SQL Server, de donde los lee Power BI.

Requiere haber corrido antes generar_inventario.py.

Uso:
    python src/preparar_tablas.py [--dataco CSV] [--salidas CARPETA] [--destino CARPETA]
"""

import argparse
import logging
from pathlib import Path
from urllib.parse import unquote_plus

import pandas as pd

from analisis.lectura import cargar_entradas, cargar_inventario
from analisis.reglas_reorden import evaluar_materiales
from config import (
    CARPETA_SALIDAS,
    CARPETA_TABLAS,
    ESTADO_ENVIO_CANCELADO,
    ORDEN_ESTADO,
    PROVEEDORES,
    RUTA_DATACO,
    configurar_logging,
    cronometro,
)
from dataco import convertir_fecha, excluir_ordenes_invalidas, leer_dataco, numero_material
from esquema import ESQUEMA, revisar_llaves

log = logging.getLogger("preparar_tablas")

COLUMNAS_PEDIDOS = {
    "Order Item Id": "ID Línea",
    "Order Id": "ID Orden",
    "order date (DateOrders)": "Fecha pedido",
    "shipping date (DateOrders)": "Fecha envío",
    "Product Card Id": "Product Card Id",
    "Order Region": "Región",
    "Market": "Mercado",
    "Shipping Mode": "Modo de envío",
    "Order Item Quantity": "Cantidad",
    "Order Item Total": "Ventas",
    "Days for shipment (scheduled)": "Días programados",
    "Days for shipping (real)": "Días reales",
    "Delivery Status": "Estado entrega",
    "Order Status": "Estado orden",
}

# Orden lógico de los modos (del más rápido al más lento), no alfabético.
ORDEN_MODOS = {"Same Day": 1, "First Class": 2, "Second Class": 3, "Standard Class": 4}
MESES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
DIAS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]

LARGO_NOMBRE_DATACO = 45  # DataCo recorta "Product Name" a 45 caracteres


def limpiar_texto(columna: pd.Series) -> pd.Series:
    """Quita espacios al inicio y al final y los espacios dobles ("South of  USA").

    Estas columnas repiten pocos valores (23 regiones en 172 mil filas): se limpia cada
    valor distinto una sola vez y se reemplaza en toda la columna.

    Args:
        columna: Texto a limpiar.

    Returns:
        Texto limpio como object, igual que el split y join de pandas.
    """
    limpios = {valor: " ".join(valor.split()) for valor in columna.dropna().unique()}
    return columna.map(limpios).astype(object)


# Pedidos (DataCo real)
def leer_pedidos(ruta_dataco: Path) -> pd.DataFrame:
    """Lee las líneas de pedido entregables de DataCo y calcula su retraso.

    Se excluyen envíos cancelados, cancelaciones y fraude, igual que en el análisis.
    El retraso se calcula aquí una sola vez para no repetir la lógica en DAX.

    Args:
        ruta_dataco: Ruta del CSV de DataCo.

    Returns:
        Líneas de pedido con nombres en español, "Retraso (días)", "Tarde" y "Material".
    """
    pedidos = leer_dataco(list(COLUMNAS_PEDIDOS), ruta_dataco).rename(columns=COLUMNAS_PEDIDOS)
    pedidos = pedidos[pedidos["Estado entrega"] != ESTADO_ENVIO_CANCELADO]
    pedidos = excluir_ordenes_invalidas(pedidos, "Estado orden")

    for columna in ["Fecha pedido", "Fecha envío"]:
        pedidos[columna] = convertir_fecha(pedidos[columna]).dt.date
    for columna in ["Región", "Mercado", "Modo de envío"]:
        pedidos[columna] = limpiar_texto(pedidos[columna])

    pedidos["Retraso (días)"] = pedidos["Días reales"] - pedidos["Días programados"]
    pedidos["Tarde"] = (pedidos["Retraso (días)"] > 0).astype(int)
    pedidos["Material"] = numero_material(pedidos["Product Card Id"])
    return pedidos


def construir_dim_region(pedidos: pd.DataFrame) -> pd.DataFrame:
    """Construye la dimensión región con una llave sustituta entera, más liviana que el texto.

    Args:
        pedidos: Líneas de pedido con "Región" y "Mercado".

    Returns:
        Una fila por región, con "ID Región".
    """
    regiones = (
        pedidos[["Región", "Mercado"]]
        .drop_duplicates()
        .sort_values(["Mercado", "Región"])
        .reset_index(drop=True)
    )
    regiones.insert(0, "ID Región", regiones.index + 1)
    return regiones


def construir_dim_modo(pedidos: pd.DataFrame) -> pd.DataFrame:
    """Construye la dimensión modo de envío, ordenada del modo más rápido al más lento.

    Args:
        pedidos: Líneas de pedido con "Modo de envío" y "Días programados".

    Returns:
        Una fila por modo, con "ID Modo", "Días prometidos" y "Orden modo".
    """
    modos = (
        pedidos.groupby("Modo de envío")["Días programados"]
        .first()
        .rename("Días prometidos")
        .reset_index()
    )
    modos["Orden modo"] = modos["Modo de envío"].map(ORDEN_MODOS)
    modos = modos.sort_values("Orden modo").reset_index(drop=True)
    modos.insert(0, "ID Modo", modos["Orden modo"])
    return modos


def construir_pedidos(ruta_dataco: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Construye fact_pedidos con sus dimensiones región y modo de envío.

    Args:
        ruta_dataco: Ruta del CSV de DataCo.

    Returns:
        Tupla (fact_pedidos, dim_region, dim_modo_envio). El hecho guarda llaves en
        lugar de los textos de región y modo.
    """
    pedidos = leer_pedidos(ruta_dataco)
    dim_region = construir_dim_region(pedidos)
    dim_modo = construir_dim_modo(pedidos)
    fact_pedidos = pedidos.merge(dim_region, on=["Región", "Mercado"]).merge(
        dim_modo[["ID Modo", "Modo de envío"]], on="Modo de envío"
    )
    return fact_pedidos, dim_region, dim_modo


# Inventario (simulado)
def nombres_completos(ruta_dataco: Path) -> pd.Series:
    """Recupera el nombre completo de cada producto desde la URL de su imagen.

    DataCo corta "Product Name" a 45 caracteres, pero la URL de "Product Image"
    conserva el nombre completo. Si la URL también viene recortada (termina en
    "..."), se usa hasta donde llega y se marca con "…". Solo se reemplaza cuando la
    URL empieza igual que el nombre corto.

    Args:
        ruta_dataco: Ruta del CSV de DataCo.

    Returns:
        Nombre por producto, indexado por Product Card Id.
    """
    productos = (
        leer_dataco(["Product Card Id", "Product Name", "Product Image"], ruta_dataco)
        .drop_duplicates("Product Card Id")
        .set_index("Product Card Id")
    )
    corto = productos["Product Name"].str.strip()
    desde_url = (
        productos["Product Image"].str.rsplit("/", n=1).str[-1].map(unquote_plus).str.strip()
    )
    url_recortada = desde_url.str.endswith("...")
    desde_url = desde_url.str.removesuffix("...").str.strip() + url_recortada.map(
        {True: "…", False: ""}
    )
    usar_url = [
        len(nombre) >= LARGO_NOMBRE_DATACO and url.startswith(nombre)
        for nombre, url in zip(corto, desde_url, strict=True)
    ]
    return desde_url.where(usar_url, corto)


def construir_dim_material(maestro: pd.DataFrame, ruta_dataco: Path) -> pd.DataFrame:
    """Construye la dimensión material con el nombre completo del producto.

    El maestro conserva el texto breve recortado, como en SAP; el dashboard muestra
    el nombre completo.

    Args:
        maestro: Maestro de materiales.
        ruta_dataco: Ruta del CSV de DataCo.

    Returns:
        Una fila por material.
    """
    dim_material = maestro.rename(
        columns={
            "Texto breve de material": "Descripción",
            "Grupo de artículos": "Categoría",
            "Sector": "Departamento",
        }
    )
    for columna in ["Categoría", "Departamento"]:
        dim_material[columna] = limpiar_texto(dim_material[columna])
    dim_material["Descripción"] = (
        dim_material["Product Card Id"]
        .map(nombres_completos(ruta_dataco))
        .fillna(dim_material["Descripción"])
    )
    return dim_material


def construir_dim_proveedor(maestro: pd.DataFrame) -> pd.DataFrame:
    """Construye la dimensión proveedor, con el nombre corto que usan las gráficas.

    Args:
        maestro: Maestro de materiales.

    Returns:
        Una fila por proveedor.

    Raises:
        ValueError: Si un proveedor no tiene nombre corto o dos comparten el mismo.
    """
    proveedores = (
        maestro[["Proveedor", "Nombre proveedor", "País proveedor"]]
        .drop_duplicates()
        .rename(columns={"País proveedor": "País"})
        .sort_values("Proveedor")
    )
    nombres_cortos = {datos[0]: datos[4] for datos in PROVEEDORES}
    proveedores.insert(2, "Nombre corto", proveedores["Proveedor"].map(nombres_cortos))
    if proveedores["Nombre corto"].isna().any() or not proveedores["Nombre corto"].is_unique:
        raise ValueError("Cada proveedor necesita un nombre corto único en config.PROVEEDORES")
    return proveedores


def construir_inventario(carpeta_salidas: Path, ruta_dataco: Path) -> dict[str, pd.DataFrame]:
    """Construye los hechos de inventario, reorden, compras y entradas, y las dimensiones.

    El proveedor se copia a los hechos para que el modelo sea una estrella pura:
    proveedor filtra los hechos directamente, sin pasar por material. fact_reorden
    incluye también los materiales OK, para poder contar cuántos están sanos.

    Args:
        carpeta_salidas: Carpeta con maestro, MB52, ME2N y MB51.
        ruta_dataco: Ruta del CSV de DataCo.

    Returns:
        Diccionario {nombre de tabla: tabla}.
    """
    maestro, mb52, me2n = cargar_inventario(carpeta_salidas)
    entradas = cargar_entradas(carpeta_salidas)

    fact_reorden = evaluar_materiales(maestro, mb52, me2n, entradas)
    fact_reorden["Orden estado"] = fact_reorden["Estado"].map(ORDEN_ESTADO)

    fact_compras = me2n.copy()
    for columna in ["Fecha documento", "Fecha de entrega"]:
        fact_compras[columna] = fact_compras[columna].dt.date

    return {
        "fact_inventario": mb52.merge(maestro[["Material", "Proveedor"]], on="Material"),
        "fact_reorden": fact_reorden,
        "fact_compras_abiertas": fact_compras,
        "fact_entradas_mercancia": entradas,
        "dim_material": construir_dim_material(maestro, ruta_dataco),
        "dim_proveedor": construir_dim_proveedor(maestro),
    }


# Calendario
def construir_calendario(desde: pd.Timestamp, hasta: pd.Timestamp) -> pd.DataFrame:
    """Construye el calendario con años completos, requisito de una tabla de fechas en Power BI.

    Args:
        desde: Primera fecha con datos.
        hasta: Última fecha con datos.

    Returns:
        Una fila por día, del 1 de enero del primer año al 31 de diciembre del último.
    """
    fechas = pd.date_range(f"{desde.year}-01-01", f"{hasta.year}-12-31", freq="D")
    return pd.DataFrame(
        {
            "Fecha": fechas.date,
            "Año": fechas.year,
            "Trimestre": "T" + fechas.quarter.astype(str),
            "Mes num": fechas.month,
            "Mes": [MESES[mes - 1] for mes in fechas.month],
            "Año-Mes": fechas.strftime("%Y-%m"),
            "Día semana num": fechas.day_of_week + 1,
            "Día semana": [DIAS[dia] for dia in fechas.day_of_week],
        }
    )


# Validación y escritura
def validar_llaves(tablas: dict[str, pd.DataFrame]) -> None:
    """Comprueba las llaves primarias y foráneas antes de escribir los CSV.

    Args:
        tablas: Diccionario {nombre de tabla: tabla}.

    Raises:
        ValueError: Con todos los problemas de llaves encontrados.
    """
    problemas = revisar_llaves(tablas)
    if problemas:
        raise ValueError("Las llaves no cuadran:\n" + "\n".join(problemas))


def guardar_tablas(tablas: dict[str, pd.DataFrame], destino: Path) -> None:
    """Guarda cada tabla como CSV UTF-8 sin BOM y con punto decimal.

    Args:
        tablas: Diccionario {nombre de tabla: tabla}.
        destino: Carpeta de salida.
    """
    destino.mkdir(parents=True, exist_ok=True)
    for nombre, tabla in tablas.items():
        tabla.to_csv(destino / f"{nombre}.csv", index=False, encoding="utf-8")
        log.info("%-22s %8s filas", nombre, f"{len(tabla):,}")


def main() -> None:
    """Prepara, valida y guarda las tablas del modelo estrella."""
    configurar_logging()
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--dataco", type=Path, default=RUTA_DATACO)
    parser.add_argument(
        "--salidas",
        type=Path,
        default=CARPETA_SALIDAS,
        help="Carpeta con maestro_materiales.csv, MB52, ME2N y MB51",
    )
    parser.add_argument("--destino", type=Path, default=CARPETA_TABLAS)
    args = parser.parse_args()

    with cronometro(log, "pedidos, regiones y modos desde DataCo"):
        fact_pedidos, dim_region, dim_modo = construir_pedidos(args.dataco)
    with cronometro(log, "inventario, reorden y dimensiones"):
        inventario = construir_inventario(args.salidas, args.dataco)
    calendario = construir_calendario(
        pd.Timestamp(fact_pedidos["Fecha pedido"].min()),
        pd.Timestamp(fact_pedidos["Fecha envío"].max()),
    )
    tablas = {
        "fact_pedidos": fact_pedidos,
        **inventario,
        "dim_region": dim_region,
        "dim_modo_envio": dim_modo,
        "dim_calendario": calendario,
    }
    # Solo las columnas del esquema y en su orden; falla si falta alguna.
    tablas = {nombre: tablas[nombre][list(columnas)] for nombre, columnas in ESQUEMA.items()}
    validar_llaves(tablas)
    with cronometro(log, "escribir CSV del modelo"):
        guardar_tablas(tablas, args.destino)
    log.info("CSV guardados en: %s", args.destino)


if __name__ == "__main__":
    main()
