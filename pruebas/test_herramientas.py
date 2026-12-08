"""Pruebas de las herramientas del agente, sin IA y sin costo.

Llaman a cada herramienta directo (sin el modelo) y comparan lo que devuelve contra:
- consultas a las vistas rpt escritas aparte (no las de las herramientas), y
- el Excel del reporte (salidas/reporte_reorden_y_retrasos.xlsx), que hace el pipeline.

Necesitan SQL Server iniciado y una corrida reciente de ejecutar_todo.bat. Desde la raíz:
    python -m pytest pruebas
"""

import json
import re

import pandas as pd
import pytest

from agente.catalogo import ejecutar_herramienta
from agente.formatos import decimal, dinero, entero, porcentaje
from agente.herramientas import (
    consultar_entregas_clientes,
    consultar_material,
    consultar_pedidos_en_transito,
    consultar_proveedor,
    consultar_solicitudes,
    listar_materiales_en_alerta,
)
from agente.lectura import consultar
from config import ARCHIVO_REPORTE, CARPETA_SALIDAS

# Textos que nunca deben salir cuando SQL sí tiene el dato.
SIN_DATO = re.compile(r"no especificad|sin dato|^\s*$|^(nan|none|null)$", re.IGNORECASE)


# Preparación
@pytest.fixture(scope="session", autouse=True)
def sql_disponible() -> None:
    """Salta todas las pruebas si SQL Server no responde."""
    try:
        consultar("SELECT COUNT(*) AS n FROM rpt.proveedores")
    except Exception as error:  # noqa: BLE001
        pytest.skip(f"SQL Server no disponible: {error}")


@pytest.fixture(scope="session")
def excel() -> dict[str, pd.DataFrame]:
    """Hojas del Excel del reporte, con los números SAP como texto."""
    ruta = CARPETA_SALIDAS / ARCHIVO_REPORTE
    if not ruta.exists():
        pytest.skip("Falta el Excel: corre ejecutar_todo.bat")
    texto = {"Material": str, "Proveedor": str, "Documento compras": str}
    hojas = pd.read_excel(ruta, sheet_name=None, dtype=texto)
    hojas["Resumen"] = pd.read_excel(ruta, sheet_name="Resumen", header=4, nrows=1)
    return hojas


@pytest.fixture(scope="session")
def reorden_sql() -> dict[str, dict]:
    """rpt.reorden completa, por material."""
    filas = consultar(
        "SELECT r.*, m.[Descripción] FROM rpt.reorden AS r "
        "JOIN rpt.materiales AS m ON m.[Material] = r.[Material]"
    )
    return {fila["Material"]: fila for fila in filas}


@pytest.fixture(scope="session")
def proveedores_sql() -> list[str]:
    """Números de todos los proveedores."""
    return [f["Proveedor"] for f in consultar("SELECT [Proveedor] FROM rpt.proveedores")]


def valores_vacios(datos: object, ruta: str = "") -> list[str]:
    """Rutas de los valores que salen vacíos o como "no especificado"."""
    if isinstance(datos, dict):
        return [
            r for clave, valor in datos.items() for r in valores_vacios(valor, f"{ruta}.{clave}")
        ]
    if isinstance(datos, list):
        return [r for i, valor in enumerate(datos) for r in valores_vacios(valor, f"{ruta}[{i}]")]
    if datos is None or (isinstance(datos, str) and SIN_DATO.search(datos)):
        return [f"{ruta} = {datos!r}"]
    return []


def fraccion(texto: str) -> float:
    """'50.9%' -> 0.509."""
    return float(texto.rstrip("%").replace(",", "")) / 100


def numero(texto: str) -> float:
    """'1,498' o '86,275 USD' -> número."""
    return float(texto.split()[0].replace(",", ""))


# Números contra SQL y contra el Excel
def test_material_coincide_con_sql_en_todos(reorden_sql: dict[str, dict]) -> None:
    """Cada material: la ficha de la herramienta trae lo mismo que rpt.reorden."""
    for numero_material, fila in reorden_sql.items():
        ficha = consultar_material(numero_material)
        assert ficha["encontrados"] == 1, numero_material
        esperado = {
            "Estado": fila["Estado"],
            "Stock disponible en piezas": entero(fila["Stock disponible"]),
            "En tránsito en piezas": entero(fila["En tránsito"]),
            "Stock de seguridad en piezas": entero(fila["Stock de seguridad"]),
            "Punto de reorden en piezas": entero(fila["Punto de reorden"]),
            "Cantidad sugerida a pedir en piezas": entero(fila["Cantidad sugerida"]),
            "Valor de la compra sugerida": dinero(fila["Valor de compra"]),
            "Plazo de entrega prometido por el proveedor en días": entero(
                fila["Plazo de entrega en días"]
            ),
            "Proveedor": fila["Proveedor"],
            "Descripción": fila["Descripción"],
        }
        for campo, valor in esperado.items():
            assert ficha[campo] == valor, f"{numero_material} {campo}: {ficha[campo]} != {valor}"
        # "sin dato" solo es válido si SQL tampoco tiene el dato (demanda 0).
        vacios = [
            v for v in valores_vacios(ficha)
            if not (v.startswith(".Días de cobertura") and fila["Días de cobertura"] is None)
        ]  # fmt: skip
        assert not vacios, f"{numero_material}: {vacios}"


def test_material_coincide_con_excel(excel: dict[str, pd.DataFrame]) -> None:
    """Los materiales de la hoja Reorden: mismos números en la herramienta."""
    for _, fila in excel["Reorden"].iterrows():
        ficha = consultar_material(fila["Material"])
        assert ficha["Stock disponible en piezas"] == entero(fila["Stock disponible"])
        assert ficha["En tránsito en piezas"] == entero(fila["En tránsito"])
        assert ficha["Cantidad sugerida a pedir en piezas"] == entero(fila["Cantidad sugerida"])
        assert ficha["Días de cobertura"] == decimal(fila["Días de cobertura"])
        lead_time = next(k for k in ficha if k.startswith("Lead time efectivo"))
        assert ficha[lead_time] == decimal(fila["Lead time efectivo en días"])


def test_solicitudes_coinciden_con_excel(excel: dict[str, pd.DataFrame]) -> None:
    """Totales y desglose por proveedor iguales a las hojas del Excel."""
    hoja = excel["Solicitudes de pedido"]
    salida = consultar_solicitudes()
    assert salida["Total de solicitudes"] == entero(len(hoja))
    assert salida["Total de piezas"] == entero(hoja["Cantidad"].sum())
    assert salida["Valor total"] == dinero(hoja["Valor total"].sum())
    assert salida["Valor total"] == dinero(excel["Resumen"]["Valor a comprar en USD"].iloc[0])
    criticas = hoja[hoja["Prioridad"] == "CRÍTICO"]
    assert salida["Por prioridad (críticos primero)"]["Críticos"]["Piezas"] == entero(
        criticas["Cantidad"].sum()
    )
    # El detalle empieza por los críticos.
    prioridades = [f["Prioridad"] for f in salida["Detalle"]]
    assert prioridades == sorted(prioridades, key=lambda p: p != "CRÍTICO")

    por_proveedor = {f["Proveedor"].split()[0]: f for f in salida["Por proveedor"]}
    for _, fila in excel["Reorden por proveedor"].iterrows():
        de_herramienta = por_proveedor[fila["Proveedor"]]
        # "Materiales" de esa hoja incluye críticos ya cubiertos por un pedido en
        # tránsito, que no generan solicitud: las solicitudes se cuentan en su hoja.
        assert de_herramienta["Solicitudes"] == entero(
            (hoja["Proveedor"] == fila["Proveedor"]).sum()
        )
        assert de_herramienta["Piezas"] == entero(fila["Piezas"])
        assert de_herramienta["Valor"] == dinero(fila["Valor a comprar en USD"])
        filtrada = consultar_solicitudes(fila["Proveedor"])
        assert filtrada["Total de piezas"] == entero(fila["Piezas"])


def test_alertas_coinciden_con_resumen_del_excel(excel: dict[str, pd.DataFrame]) -> None:
    """Críticos, en reorden y riesgo de quiebre: mismos conteos que el Resumen."""
    resumen = excel["Resumen"].iloc[0]
    assert listar_materiales_en_alerta("critico")["Total de materiales"] == entero(
        resumen["Materiales críticos"]
    )
    assert listar_materiales_en_alerta("reorden")["Total de materiales"] == entero(
        resumen["Materiales en reorden"]
    )
    assert listar_materiales_en_alerta("riesgo_quiebre")["Total de materiales"] == entero(
        resumen["Materiales con riesgo de quiebre"]
    )


def test_cumplimiento_coincide_con_excel(excel: dict[str, pd.DataFrame]) -> None:
    """% a tiempo, retraso y entregas de cada proveedor iguales a la hoja del Excel."""
    ranking = consultar_proveedor()["Proveedores del peor al mejor cumplimiento"]
    por_numero = {f["Proveedor"]: f for f in ranking}
    hoja = excel["Cumplimiento proveedores"]
    assert len(ranking) == len(hoja)
    for _, fila in hoja.iterrows():
        de_herramienta = por_numero[fila["Proveedor"]]
        assert de_herramienta["% a tiempo"] == porcentaje(fila["% a tiempo"])
        assert de_herramienta["Retraso promedio en días"] == decimal(
            fila["Retraso promedio en días"]
        )
        assert de_herramienta["Entregas recibidas"] == entero(fila["Entregas"])
    # Del peor al mejor.
    valores = [fraccion(f["% a tiempo"]) for f in ranking]
    assert valores == sorted(valores)


def test_plazos_de_cada_proveedor(reorden_sql: dict[str, dict], proveedores_sql: list[str]) -> None:
    """Con un proveedor siempre hay plazo prometido y lead time efectivo (error de Hanoi)."""
    for numero_proveedor in proveedores_sql:
        salida = consultar_proveedor(numero_proveedor)
        assert not valores_vacios(salida), numero_proveedor
        plazos = salida["Plazos de entrega de sus materiales"]
        assert isinstance(plazos, dict), f"{numero_proveedor}: {plazos}"
        filas = [f for f in reorden_sql.values() if f["Proveedor"] == numero_proveedor]
        prometidos = [f["Plazo de entrega en días"] for f in filas]
        efectivos = [f["Lead time efectivo en días"] for f in filas]
        assert plazos["Materiales"] == entero(len(filas))
        assert plazos["Plazo prometido en días"] in (
            entero(min(prometidos)),
            f"{entero(min(prometidos))} a {entero(max(prometidos))}",
        )
        assert plazos["Lead time efectivo en días (prometido + retraso)"] in (
            decimal(min(efectivos)),
            f"{decimal(min(efectivos))} a {decimal(max(efectivos))}",
        )


def test_pedidos_en_transito_coinciden_con_sql_y_excel(
    excel: dict[str, pd.DataFrame], reorden_sql: dict[str, dict]
) -> None:
    """Pedidos y piezas como el ME2N, y la llegada estimada igual a la del pipeline."""
    hoja = excel["Pedidos abiertos ME2N"]
    hoja = hoja[hoja["Por entregar"] > 0]
    salida = consultar_pedidos_en_transito()
    assert salida["Pedidos en tránsito"] == entero(len(hoja))
    assert salida["Piezas por entregar"] == entero(hoja["Por entregar"].sum())
    assert salida["Fecha de hoy del proyecto (corte del inventario)"] == "31/01/2018"

    # La llegada estimada del primer pedido de cada material es la "Días hasta llegada"
    # del Excel: misma regla que el riesgo de quiebre.
    primero: dict[str, dict] = {}
    for pedido in salida["Detalle"]:
        primero.setdefault(pedido["Material"].split()[0], pedido)
    for _, fila in excel["Reorden"].iterrows():
        if fila["En tránsito"] > 0:
            pedido = primero[fila["Material"]]
            assert pedido["Días desde hoy hasta la llegada estimada"] == decimal(
                fila["Días hasta llegada"]
            ), fila["Material"]
            retraso = reorden_sql[fila["Material"]]["Retraso del proveedor en días"]
            assert pedido["Retraso promedio del proveedor en días"] == decimal(retraso, 2)


def test_entregas_a_clientes_coinciden_con_excel(excel: dict[str, pd.DataFrame]) -> None:
    """% tarde y retraso por modo, región y categoría iguales al Excel."""
    casos = [
        ("modo_envio", "Retraso por modo", lambda f: f["Modo de envío"]),
        ("region", "Retraso por región", lambda f: f"{f['Región']} ({f['Mercado']})"),
        ("categoria", "Retraso por categoría", lambda f: f["Categoría"]),
    ]
    for agrupar, nombre_hoja, grupo in casos:
        # DataCo trae espacios dobles en algunas regiones ("South of  USA "); SQL no.
        grupos = {
            " ".join(g["Grupo"].split()): g
            for g in consultar_entregas_clientes(agrupar)["Grupos del más tarde al menos tarde"]
        }
        hoja = excel[nombre_hoja]
        assert len(grupos) == len(hoja), agrupar
        for _, fila in hoja.iterrows():
            de_herramienta = grupos[" ".join(grupo(fila).split())]
            assert (
                abs(fraccion(de_herramienta["% entregadas tarde"]) - fila["% entregas tarde"])
                <= 0.001
            )
            retraso = next(
                v for k, v in de_herramienta.items() if k.startswith("Retraso promedio en")
            )
            assert abs(float(retraso) - fila["Retraso promedio en días"]) <= 0.006


# Casos difíciles
def test_material_que_no_existe() -> None:
    """Un material inexistente dice 0 encontrados, por número o por palabras."""
    for busqueda in ("99999999", "zzqx inexistente"):
        assert consultar_material(busqueda)["encontrados"] == 0
    assert consultar_pedidos_en_transito(material="zzqx")["encontrados"] == 0


def test_busqueda_con_varios_materiales() -> None:
    """Una marca con muchos productos devuelve opciones, no elige uno."""
    salida = consultar_material("Nike")
    assert salida["encontrados"] > 1
    assert all(opcion.split()[0].isdigit() for opcion in salida["opciones"])
    assert "Pregunta al usuario" in salida["mensaje"]


def test_acentos_y_mayusculas() -> None:
    """Sin importar acentos ni mayúsculas, se encuentra lo mismo."""
    numeros = {
        consultar_proveedor(texto)["Proveedor"] for texto in ("PLASTICOS", "plásticos", "Plásticos")
    }
    assert numeros == {"100103"}
    assert consultar_material("SMART WATCH")["Material"] == "40001360"
    assert consultar_material("smart watch")["Material"] == "40001360"
    for texto in ("Smartwatch", "SMARTWATCH", "smartwatch"):
        filtros = consultar_pedidos_en_transito(material=texto)["Filtros"]
        assert filtros["Materiales buscados"] == ["40001360 Smart watch"]


def test_proveedor_sin_pedidos_en_transito(proveedores_sql: list[str]) -> None:
    """Un proveedor sin pedidos abiertos responde 0 pedidos con un mensaje claro."""
    con_pedidos = {
        f["Proveedor"] for f in consultar("SELECT DISTINCT [Proveedor] FROM rpt.compras_abiertas")
    }
    sin_pedidos = [p for p in proveedores_sql if p not in con_pedidos]
    if not sin_pedidos:
        pytest.skip("Todos los proveedores tienen pedidos abiertos en esta corrida")
    salida = consultar_pedidos_en_transito(proveedor=sin_pedidos[0])
    assert salida["Pedidos en tránsito"] == "0"
    assert "No hay pedidos" in salida["mensaje"]


def test_material_con_cero_en_stock(reorden_sql: dict[str, dict]) -> None:
    """Stock 0 sale como "0", nunca como vacío o "sin dato"."""
    sin_stock = [m for m, f in reorden_sql.items() if f["Stock disponible"] == 0]
    assert sin_stock, "No hay materiales con 0 en stock en esta corrida"
    for numero_material in sin_stock:
        assert consultar_material(numero_material)["Stock disponible en piezas"] == "0"


def test_ninguna_herramienta_devuelve_vacios(proveedores_sql: list[str]) -> None:
    """Ninguna salida trae vacíos o "no especificado" (las fichas se revisan arriba)."""
    salidas = {
        "solicitudes": consultar_solicitudes(),
        "alertas": listar_materiales_en_alerta(),
        "ranking": consultar_proveedor(),
        "transito": consultar_pedidos_en_transito(),
        **{f"proveedor {p}": consultar_proveedor(p) for p in proveedores_sql},
        **{f"solicitudes {p}": consultar_solicitudes(p) for p in proveedores_sql},
        **{
            f"entregas {a}": consultar_entregas_clientes(a)
            for a in ("total", "modo_envio", "region", "categoria")
        },
    }
    vacios = {nombre: valores_vacios(salida) for nombre, salida in salidas.items()}
    assert not {nombre: v for nombre, v in vacios.items() if v}


def test_argumentos_invalidos_no_rompen() -> None:
    """Herramienta o argumentos inválidos vuelven como error, sin excepción."""
    for nombre, argumentos in [
        ("no_existe", "{}"),
        ("listar_materiales_en_alerta", '{"tipo": "inventado"}'),
        ("consultar_material", "no es json"),
        ("consultar_material", '{"busqueda": 5}'),
    ]:
        assert "error" in json.loads(ejecutar_herramienta(nombre, argumentos))


# Errores que encontraron las pruebas con IA (para que no vuelvan)
def test_material_se_encuentra_aunque_se_escriba_junto() -> None:
    """consultar_material("smartwatch") encuentra "Smart watch" (antes decía que no existe)."""
    for texto in ("smartwatch", "SmartWatch"):
        assert consultar_material(texto)["Material"] == "40001360"


def test_sin_stock_incluye_todos_los_materiales_en_cero(reorden_sql: dict[str, dict]) -> None:
    """El tipo sin_stock lista todos los de 0 disponible, estén o no en alerta."""
    esperados = sorted(m for m, f in reorden_sql.items() if f["Stock disponible"] == 0)
    salida = listar_materiales_en_alerta("sin_stock")
    assert salida["Total de materiales"] == entero(len(esperados))
    assert sorted(f["Material"] for f in salida["Detalle"]) == esperados


def test_proveedor_trae_alertas_por_tipo(proveedores_sql: list[str]) -> None:
    """consultar_proveedor da críticos y en reorden ya contados (el modelo no cuenta)."""
    for numero_proveedor in proveedores_sql:
        salida = consultar_proveedor(numero_proveedor)
        for tipo, campo in (("critico", "Críticos"), ("reorden", "En reorden")):
            lista = listar_materiales_en_alerta(tipo, proveedor=numero_proveedor)
            assert salida[campo] == lista["Total de materiales"], (numero_proveedor, campo)
