"""Pruebas de la revisión de columnas de SQL Server contra esquema.py (sin base de datos)."""

from basedatos.carga import con_dependientes
from basedatos.estructura import describir_diferencia, diferencias_columnas
from esquema import ESQUEMA, VISTAS_SQL, nombre_en_vista


class CursorFalso:
    """Imita cursor.execute de pyodbc para la consulta a INFORMATION_SCHEMA.COLUMNS."""

    def __init__(self, columnas: dict[tuple[str, str], list[str]]):
        """Guarda las columnas que "tiene" la base falsa: {(esquema, objeto): columnas}."""
        self.columnas = columnas

    def execute(self, _sql: str, esquema: str, objeto: str) -> list[tuple[str]]:
        """Devuelve las filas (columna,) del objeto pedido."""
        return [(columna,) for columna in self.columnas.get((esquema, objeto), [])]


def base_al_dia() -> dict[tuple[str, str], list[str]]:
    """Columnas de una base que coincide exactamente con esquema.py."""
    columnas = {("dw", tabla): list(definicion) for tabla, definicion in ESQUEMA.items()}
    for vista, lista in VISTAS_SQL.values():
        columnas[("rpt", vista)] = [nombre_en_vista(columna) for columna in lista]
    return columnas


def test_base_al_dia_no_tiene_diferencias():
    """Si todo coincide con esquema.py no hay nada que recargar."""
    assert diferencias_columnas(CursorFalso(base_al_dia())) == {}


def test_columna_faltante_en_tabla_y_vista_marca_la_tabla():
    """El caso de la carpeta vieja: falta el retraso del proveedor en tabla y vista."""
    base = base_al_dia()
    base[("dw", "fact_reorden")].remove("Retraso proveedor (días)")
    base[("rpt", "reorden")].remove("Retraso del proveedor en días")
    diferencias = diferencias_columnas(CursorFalso(base))
    assert list(diferencias) == ["fact_reorden"]
    assert len(diferencias["fact_reorden"]) == 2


def test_vista_desfasada_marca_su_tabla_de_dw():
    """Una vista que falta o no coincide se arregla recargando su tabla de dw."""
    base = base_al_dia()
    del base[("rpt", "regiones")]
    assert diferencias_columnas(CursorFalso(base)) == {"dim_region": ["rpt.regiones: no existe"]}


def test_describir_diferencia():
    """El mensaje dice qué columnas faltan, sobran o cambiaron de orden."""
    assert describir_diferencia(["a", "c"], ["a", "b"]) == "faltan ['b']; sobran ['c']"
    assert describir_diferencia(["b", "a"], ["a", "b"]) == "columnas en otro orden"


def test_recargar_una_dimension_arrastra_sus_hechos():
    """Las llaves foráneas obligan a recargar los hechos de una dimensión."""
    assert con_dependientes({"dim_region"}) == {"dim_region", "fact_pedidos"}
    assert con_dependientes({"fact_reorden"}) == {"fact_reorden"}
