"""Corre los casos de pruebas/casos_agente.yaml contra el agente real (Azure OpenAI).

Cada respuesta se revisa con código, sin volver a llamar al modelo:
- que use las herramientas esperadas y no más de las necesarias,
- que aparezcan los números esperados, sacados de SQL al momento de correr,
- que no traiga números que no dio ninguna herramienta, y
- que no diga "no especificado", "no tengo esa información" o parecido.

Control de costo: se detiene antes de pasarse del tope (0.10 USD por corrida, o --tope).

Uso, desde la raíz del proyecto:
    python pruebas/correr_casos_agente.py                    # todos los casos
    python pruebas/correr_casos_agente.py --categoria proveedores
    python pruebas/correr_casos_agente.py --caso plazo_hanoi --caso smartwatch
    python pruebas/correr_casos_agente.py --solo-fallidas    # las que fallaron la última vez
    python pruebas/correr_casos_agente.py --listar           # ver casos, sin gastar

Sale con código 1 si algún caso falla o si se alcanzó el tope.
"""

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import yaml

CARPETA = Path(__file__).resolve().parent
sys.path.insert(0, str(CARPETA.parent / "src"))
sys.path.insert(0, str(CARPETA))

import datos_sql  # noqa: E402

from agente.agente import Agente, AgenteNoDisponibleError  # noqa: E402
from agente.registro import configurar_registro  # noqa: E402
from config import FECHA_CORTE_TEXTO, META_CUMPLIMIENTO, RAIZ  # noqa: E402
from ia.numeros import PATRON_NUMERO, numeros_en, numeros_inventados  # noqa: E402

ARCHIVO_CASOS = CARPETA / "casos_agente.yaml"
ARCHIVO_RESULTADOS = RAIZ / "salidas" / "pruebas_agente" / "ultima_corrida.json"
TOPE_USD = 0.10
# Costo supuesto de la siguiente pregunta antes de haber medido ninguna.
COSTO_ESTIMADO_INICIAL_USD = 0.004
MAXIMO_HERRAMIENTAS_DEFAULT = 2

CAMPOS_CASO = {"id", "categoria", "turnos"}
CAMPOS_TURNO = {
    "pregunta", "herramientas", "max_herramientas", "prohibidas", "esperados",
    "debe_decir", "no_debe_decir", "sin_numeros", "permitir_sin_dato",
}  # fmt: skip

# Frases de "no sé" que no deben salir cuando el dato existe.
SIN_DATO = re.compile(
    r"no (est[aá] |viene )?especificad|no tengo (esa |la |ese |el )?(informaci|dato)"
    r"|no (cuento|dispongo) con|no (est[aá]|se encuentra) disponible|sin (dato|informaci)"
    r"|no hay (datos?|informaci)|desconozco|no (lo )?s[eé] (cu[aá]nt|cu[aá]nd)"
    r"|no (hay|existe|encontr\w*|tengo) ning[uú]n (material|proveedor)",
    re.IGNORECASE,
)
# "1." o "2)" al inicio de un renglón: numeración de listas, no datos.
NUMERACION = re.compile(r"(?m)^\s*\d+[.)]\s")
# Números que el agente puede decir sin que vengan de una herramienta.
PERMITIDOS = f"{FECHA_CORTE_TEXTO} {META_CUMPLIMIENTO[1]}"


@dataclass
class Turno:
    """Resultado de una pregunta."""

    pregunta: str
    respuesta: str = ""
    herramientas: list[str] = field(default_factory=list)
    costo_usd: float = 0.0
    fallas: list[str] = field(default_factory=list)


@dataclass
class Resultado:
    """Resultado de un caso: pasó, falló o no corrió."""

    id: str
    categoria: str
    estado: str = "no corrió"
    turnos: list[Turno] = field(default_factory=list)
    motivo: str = ""

    @property
    def costo_usd(self) -> float:
        """Costo de todas sus preguntas."""
        return sum(t.costo_usd for t in self.turnos)


# Casos
def leer_casos() -> list[dict]:
    """Lee y valida el archivo de casos: ids únicos y campos conocidos."""
    casos = yaml.safe_load(ARCHIVO_CASOS.read_text(encoding="utf-8"))
    vistos = set()
    for caso in casos:
        if desconocidos := set(caso) - CAMPOS_CASO:
            raise SystemExit(f"Caso {caso.get('id')}: campos desconocidos {desconocidos}")
        if caso["id"] in vistos:
            raise SystemExit(f"Caso repetido: {caso['id']}")
        vistos.add(caso["id"])
        for turno in caso["turnos"]:
            if desconocidos := set(turno) - CAMPOS_TURNO:
                raise SystemExit(f"Caso {caso['id']}: campos desconocidos {desconocidos}")
            dato = (turno.get("esperados") or {}).get("dato")
            if dato and not callable(getattr(datos_sql, dato, None)):
                raise SystemExit(f"Caso {caso['id']}: no existe datos_sql.{dato}")
    return casos


def elegir(casos: list[dict], argumentos: argparse.Namespace) -> list[dict]:
    """Filtra por categoría, por id o por los que fallaron en la última corrida."""
    if argumentos.categoria:
        casos = [c for c in casos if c["categoria"] in argumentos.categoria]
    if argumentos.caso:
        casos = [c for c in casos if c["id"] in argumentos.caso]
    if argumentos.solo_fallidas:
        anteriores = leer_resultados()
        casos = [c for c in casos if anteriores.get(c["id"], {}).get("estado") != "pasó"]
    return casos


def valores_esperados(turno: dict) -> dict[str, list[str]]:
    """Consulta SQL ahora y devuelve campo -> alternativas aceptadas."""
    esperados = turno.get("esperados")
    if not esperados:
        return {}
    datos = getattr(datos_sql, esperados["dato"])(**(esperados.get("parametros") or {}))
    campos = esperados.get("campos") or list(datos)
    return {
        campo: datos[campo] if isinstance(datos[campo], list) else [datos[campo]]
        for campo in campos
    }


# Revisión de una respuesta (solo código, sin modelo)
def aparece(valor: str, texto: str, numeros: set) -> bool:
    """Un número se busca sin importar su formato; un texto, tal cual."""
    if re.fullmatch(PATRON_NUMERO.pattern, valor):
        return bool(numeros_en(valor) & numeros)
    return valor.casefold() in texto.casefold()


def revisar(
    turno: dict, resultado: Turno, completa: bool, fuentes: str, esperados: dict
) -> list[str]:
    """Todas las fallas de una respuesta; vacía si pasó."""
    fallas = []
    texto = resultado.respuesta
    if not completa:
        fallas.append("el agente no completó la respuesta")

    usadas = [h.split("(")[0] for h in resultado.herramientas]
    for requerida in turno.get("herramientas") or []:
        if not set(requerida.split("|")) & set(usadas):
            fallas.append(f"no usó {requerida}")
    if turno.get("herramientas") == [] and usadas:
        fallas.append(f"no debía usar herramientas y usó {', '.join(usadas)}")
    maximo = turno.get("max_herramientas", MAXIMO_HERRAMIENTAS_DEFAULT)
    if len(usadas) > maximo:
        fallas.append(f"usó {len(usadas)} herramientas (máximo {maximo}): {', '.join(usadas)}")
    for prohibida in turno.get("prohibidas") or []:
        if prohibida in usadas:
            fallas.append(f"usó {prohibida}, que no corresponde")

    # La numeración de las listas ("6." al inicio de un renglón) no cuenta como dato.
    numeros = numeros_en(NUMERACION.sub("", texto))
    for campo, alternativas in esperados.items():
        if not any(aparece(str(a), texto, numeros) for a in alternativas):
            fallas.append(f"falta {campo} = {' o '.join(map(str, alternativas))}")

    inventados = numeros_inventados(NUMERACION.sub("", texto), fuentes)
    if inventados:
        fallas.append(f"números que no dio ninguna herramienta: {', '.join(inventados)}")
    if not turno.get("permitir_sin_dato") and (frase := SIN_DATO.search(texto)):
        fallas.append(f'dice "{frase.group(0)}" aunque el dato existe')
    for patron in turno.get("debe_decir") or []:
        if not re.search(patron, texto, re.IGNORECASE):
            fallas.append(f"no dice /{patron}/")
    for patron in turno.get("no_debe_decir") or []:
        if hallado := re.search(patron, texto, re.IGNORECASE):
            fallas.append(f'dice "{hallado.group(0)}", que no debe')
    if turno.get("sin_numeros") and numeros:
        fallas.append("trae números y no debía")
    return fallas


# Corrida
class TopeAlcanzadoError(Exception):
    """La siguiente pregunta podría pasar el tope de costo."""


def correr_caso(caso: dict, control: dict) -> Resultado:
    """Corre todas las preguntas de un caso en una misma conversación."""
    resultado = Resultado(caso["id"], caso["categoria"])
    agente = Agente()
    for turno in caso["turnos"]:
        estimado = max(control["mayor_costo"], COSTO_ESTIMADO_INICIAL_USD)
        if control["gastado"] + estimado > control["tope"]:
            raise TopeAlcanzadoError(resultado)
        esperados = valores_esperados(turno)
        largo_antes = len(agente.historial)
        respuesta = agente.preguntar(turno["pregunta"])
        control["gastado"] += respuesta.costo_usd
        control["mayor_costo"] = max(control["mayor_costo"], respuesta.costo_usd)
        actual = Turno(
            turno["pregunta"], respuesta.texto, respuesta.herramientas, respuesta.costo_usd
        )
        resultado.turnos.append(actual)
        # Fuentes válidas: todo lo que devolvieron las herramientas y lo que escribió el
        # planner en la conversación (los seguimientos repiten números anteriores).
        fuentes = "\n".join(
            [PERMITIDOS]
            + [m["content"] or "" for m in agente.historial if m["role"] in ("tool", "user")]
        )
        completa = respuesta.completa and len(agente.historial) > largo_antes
        actual.fallas = revisar(turno, actual, completa, fuentes, esperados)
    fallas = [f for t in resultado.turnos for f in t.fallas]
    resultado.estado = "falló" if fallas else "pasó"
    resultado.motivo = " · ".join(fallas)
    return resultado


def leer_resultados() -> dict:
    """Resultados guardados de corridas anteriores, por id de caso."""
    if not ARCHIVO_RESULTADOS.exists():
        return {}
    return json.loads(ARCHIVO_RESULTADOS.read_text(encoding="utf-8"))


def guardar_resultados(resultados: list[Resultado]) -> None:
    """Actualiza el archivo con los casos de esta corrida (los demás se conservan)."""
    guardados = leer_resultados()
    ahora = datetime.now().isoformat(timespec="seconds")
    for r in resultados:
        # Los que no corrieron también se guardan, para que --solo-fallidas los tome.
        guardados[r.id] = {
            "estado": r.estado,
            "motivo": r.motivo,
            "fecha": ahora,
            "costo_usd": round(r.costo_usd, 5),
            "turnos": [t.__dict__ for t in r.turnos],
        }
    ARCHIVO_RESULTADOS.parent.mkdir(parents=True, exist_ok=True)
    ARCHIVO_RESULTADOS.write_text(
        json.dumps(guardados, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def imprimir_tabla(resultados: list[Resultado], gastado: float, tope: float) -> None:
    """Tabla final: pregunta, resultado, motivo y costo."""
    print()
    print(f"{'Caso':<28} {'Pregunta':<58} {'Resultado':<10} {'Costo USD':>9}  Motivo")
    print("-" * 130)
    for r in resultados:
        preguntas = " → ".join(t.pregunta for t in r.turnos) or "(no corrió)"
        print(f"{r.id:<28} {preguntas[:58]:<58} {r.estado:<10} {r.costo_usd:>9.5f}  {r.motivo}")
    print("-" * 130)
    contar = {e: sum(r.estado == e for r in resultados) for e in ("pasó", "falló", "no corrió")}
    print(
        f"Pasaron {contar['pasó']} · fallaron {contar['falló']} · no corrieron "
        f"{contar['no corrió']} · costo total {gastado:.5f} USD (tope {tope:g} USD)"
    )


def main() -> int:
    """Corre los casos elegidos y devuelve 1 si alguno falla o se alcanza el tope."""
    # Con la salida redirigida, Windows usa cp1252: un carácter que no cabe se cambia
    # por "?" en lugar de detener la corrida antes de la tabla.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--categoria", action="append", help="solo esta categoría (repetible)")
    parser.add_argument("--caso", action="append", help="solo este caso (repetible)")
    parser.add_argument("--solo-fallidas", action="store_true", help="solo las que no pasaron")
    parser.add_argument("--tope", type=float, default=TOPE_USD, help="tope de costo en USD")
    parser.add_argument("--listar", action="store_true", help="lista los casos sin correrlos")
    argumentos = parser.parse_args()

    casos = elegir(leer_casos(), argumentos)
    if argumentos.listar or not casos:
        for caso in casos:
            print(f"{caso['categoria']:<12} {caso['id']:<28} {caso['turnos'][0]['pregunta']}")
        if not casos:
            print("No hay casos que correr con esos filtros.")
        return 0

    configurar_registro("pruebas_agente")
    control = {"gastado": 0.0, "mayor_costo": 0.0, "tope": argumentos.tope}
    resultados = [Resultado(c["id"], c["categoria"]) for c in casos]
    tope_alcanzado = False
    for numero, caso in enumerate(casos):
        print(f"[{numero + 1}/{len(casos)}] {caso['id']}...", flush=True)
        try:
            resultados[numero] = correr_caso(caso, control)
        except TopeAlcanzadoError as error:
            parcial: Resultado = error.args[0]
            parcial.estado, parcial.motivo = "no corrió", "se alcanzó el tope de costo"
            resultados[numero] = parcial
            for pendiente in resultados[numero + 1 :]:
                pendiente.motivo = "se alcanzó el tope de costo"
            tope_alcanzado = True
            break
        except AgenteNoDisponibleError as error:
            raise SystemExit(f"No se pudo crear el agente: {error}") from error

    guardar_resultados(resultados)
    imprimir_tabla(resultados, control["gastado"], argumentos.tope)
    if tope_alcanzado:
        print(
            f"\n*** ATENCIÓN: se detuvo para no pasar el tope de {argumentos.tope:g} USD. "
            "Corre lo que falta con --solo-fallidas o sube el tope con --tope. ***"
        )
    print(f"\nDetalle de cada respuesta: {ARCHIVO_RESULTADOS.relative_to(RAIZ)}")
    return 1 if tope_alcanzado or any(r.estado == "falló" for r in resultados) else 0


if __name__ == "__main__":
    sys.exit(main())
