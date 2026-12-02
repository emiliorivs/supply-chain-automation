"""Reglas de validación de las tablas simuladas: maestro, MB52, ME2N y MB51."""

from pathlib import Path

import pandas as pd

from config import (
    ARCHIVO_MAESTRO,
    ARCHIVO_MB51,
    ARCHIVO_MB52,
    ARCHIVO_ME2N,
    FECHA_INICIO_DATACO,
    PROVEEDORES,
    Z_POR_CLASE,
)
from validacion.fuente_dataco import CORTE
from validacion.validador import ValidadorTabla


# Tablas simuladas
def leer_simulada(carpeta: Path, archivo: str) -> pd.DataFrame | None:
    """Lee una tabla simulada con los códigos como texto.

    Args:
        carpeta: Carpeta de salidas.
        archivo: Nombre del CSV.

    Returns:
        La tabla, o None si el archivo no existe.
    """
    ruta = carpeta / archivo
    if not ruta.exists():
        return None
    codigos = {"Material": str, "Proveedor": str, "Documento compras": str,
               "Documento material": str, "Pedido": str}  # fmt: skip
    return pd.read_csv(ruta, encoding="utf-8-sig", dtype=codigos)


def validar_maestro(maestro: pd.DataFrame) -> list[str]:
    """Valida el maestro de materiales.

    Args:
        maestro: Maestro de materiales.

    Returns:
        Lista de problemas.
    """
    validador = ValidadorTabla(ARCHIVO_MAESTRO, maestro)
    requeridas = [
        "Material", "Texto breve de material", "Proveedor", "Nombre proveedor", "UMB",
        "Plazo entrega (días)", "Clase ABC", "Demanda diaria prom.", "Demanda diaria desv.",
        "Stock seguridad", "Punto de reorden", "Lote mínimo", "Precio estándar", "Product Card Id",
    ]  # fmt: skip
    if not validador.columnas(requeridas):
        return validador.errores
    validador.sin_vacios(["Material", "Proveedor", "Clase ABC"])
    validador.llave_unica(["Material"])
    validador.numericas(["Plazo entrega (días)", "Lote mínimo"], estricto=True)
    validador.numericas(
        ["Demanda diaria prom.", "Demanda diaria desv.", "Stock seguridad", "Punto de reorden",
         "Precio estándar"]
    )  # fmt: skip
    validador.valores_permitidos("Clase ABC", set(Z_POR_CLASE), "las clases ABC A, B y C")
    validador.valores_permitidos(
        "Proveedor", {datos[0] for datos in PROVEEDORES}, "config.PROVEEDORES"
    )
    return validador.errores


def validar_mb52(mb52: pd.DataFrame, materiales: set[str]) -> list[str]:
    """Valida el inventario por almacén (MB52).

    Args:
        mb52: Inventario por almacén.
        materiales: Materiales del maestro.

    Returns:
        Lista de problemas.
    """
    validador = ValidadorTabla(ARCHIVO_MB52, mb52)
    cantidades = ["Libre utilización", "En control calidad", "Bloqueado"]
    valores = ["Valor libre utiliz.", "Valor en control calidad", "Valor stock bloqueado"]
    if not validador.columnas(["Material", "Almacén", "Fecha de reporte", *cantidades, *valores]):
        return validador.errores
    validador.llave_unica(["Material", "Almacén"])
    validador.numericas([*cantidades, *valores])
    validador.valores_permitidos("Material", materiales, "el maestro de materiales")
    validador.fechas("Fecha de reporte", CORTE, CORTE)
    return validador.errores


def validar_me2n(me2n: pd.DataFrame, materiales: set[str]) -> list[str]:
    """Valida los pedidos de compra abiertos (ME2N).

    Args:
        me2n: Pedidos abiertos.
        materiales: Materiales del maestro.

    Returns:
        Lista de problemas.
    """
    validador = ValidadorTabla(ARCHIVO_ME2N, me2n)
    requeridas = [
        "Documento compras", "Posición", "Material", "Proveedor", "Cantidad de pedido",
        "Cantidad entregada", "Por entregar", "Precio neto", "Valor por entregar",
        "Fecha documento", "Fecha de entrega",
    ]  # fmt: skip
    if not validador.columnas(requeridas):
        return validador.errores
    validador.llave_unica(["Documento compras", "Posición"])
    validador.numericas(["Cantidad de pedido"], estricto=True)
    validador.numericas(["Cantidad entregada", "Por entregar", "Precio neto", "Valor por entregar"])
    pendiente = me2n["Cantidad de pedido"] - me2n["Cantidad entregada"]
    validador.condicion(
        "Por entregar",
        me2n["Por entregar"] != pendiente,
        "no es igual a cantidad de pedido menos cantidad entregada",
    )
    validador.valores_permitidos("Material", materiales, "el maestro de materiales")
    documento = validador.fechas("Fecha documento", pd.Timestamp(FECHA_INICIO_DATACO), CORTE)
    entrega = validador.fechas(
        "Fecha de entrega", pd.Timestamp(FECHA_INICIO_DATACO), CORTE + pd.Timedelta(days=365)
    )
    validador.condicion(
        "Fecha de entrega", entrega < documento, "hay entregas antes de la fecha del pedido"
    )
    return validador.errores


def validar_mb51(mb51: pd.DataFrame, materiales: set[str], proveedores: set[str]) -> list[str]:
    """Valida el historial de entradas de mercancías (MB51).

    Args:
        mb51: Entradas de mercancías.
        materiales: Materiales del maestro.
        proveedores: Proveedores del maestro.

    Returns:
        Lista de problemas.
    """
    validador = ValidadorTabla(ARCHIVO_MB51, mb51)
    requeridas = [
        "Documento material", "Pedido", "Material", "Proveedor", "Cantidad", "Fecha pedido",
        "Fecha prometida", "Fecha entrada", "Días de retraso", "A tiempo",
    ]  # fmt: skip
    if not validador.columnas(requeridas):
        return validador.errores
    validador.llave_unica(["Documento material"])
    validador.numericas(["Cantidad"], estricto=True)
    validador.numericas(["Días de retraso"])
    validador.valores_permitidos("A tiempo", {0, 1}, "los valores 0 y 1")
    validador.valores_permitidos("Material", materiales, "el maestro de materiales")
    validador.valores_permitidos("Proveedor", proveedores, "el maestro de materiales")
    inicio = pd.Timestamp(FECHA_INICIO_DATACO)
    pedido = validador.fechas("Fecha pedido", inicio, CORTE)
    prometida = validador.fechas("Fecha prometida", inicio, CORTE)
    validador.fechas("Fecha entrada", inicio, CORTE)
    validador.condicion(
        "Fecha prometida", prometida < pedido, "hay fechas prometidas antes del pedido"
    )
    return validador.errores


def validar_simulados(carpeta: Path) -> list[str]:
    """Valida maestro, MB52, ME2N y MB51 y sus llaves entre tablas.

    Args:
        carpeta: Carpeta de salidas.

    Returns:
        Lista de problemas; vacía si todo está bien.
    """
    tablas = {
        archivo: leer_simulada(carpeta, archivo)
        for archivo in [ARCHIVO_MAESTRO, ARCHIVO_MB52, ARCHIVO_ME2N, ARCHIVO_MB51]
    }
    faltan = [archivo for archivo, tabla in tablas.items() if tabla is None]
    if faltan:
        return [f"No existe {carpeta / archivo}: corre antes generar_inventario.py y "
                "generar_entradas.py" for archivo in faltan]  # fmt: skip

    maestro = tablas[ARCHIVO_MAESTRO]
    errores = validar_maestro(maestro)
    if errores:
        return errores  # sin un maestro válido no se pueden revisar las llaves de los demás
    materiales, proveedores = set(maestro["Material"]), set(maestro["Proveedor"])
    errores += validar_mb52(tablas[ARCHIVO_MB52], materiales)
    errores += validar_me2n(tablas[ARCHIVO_ME2N], materiales)
    errores += validar_mb51(tablas[ARCHIVO_MB51], materiales, proveedores)
    return errores
