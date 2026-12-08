"""Página web local para consultar al agente del planner (Streamlit).

Solo es la interfaz: crea un Agente() por cada pestaña del navegador y llama a
preguntar(). La lógica, las herramientas y los límites viven en el paquete agente.
Las conversaciones se guardan en el esquema app de SQL Server (agente/conversaciones.py);
si no hay conexión, la página sigue funcionando sin guardar.

Corre solo en esta laptop (localhost, ver src/.streamlit/config.toml):
    python -m streamlit run src/app_agente.py
"""

import logging

import streamlit as st

from agente import conversaciones as historial
from agente.agente import Agente, AgenteNoDisponibleError, Respuesta
from agente.lectura import consultar
from agente.registro import configurar_registro

TITULO = "Consulta de inventario y compras"
PREGUNTAS_EJEMPLO = [
    "¿Qué tengo que pedir esta semana?",
    "¿Qué proveedor cumple peor?",
    "¿Qué materiales están en riesgo de quiebre?",
]
AVISO_SQL = "Sin conexión a SQL Server. Revise que el servicio SQLEXPRESS esté iniciado."
AVISO_AZURE_CREDENCIALES = (
    "Faltan los datos de Azure OpenAI en el archivo .env "
    "(AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_KEY, AZURE_OPENAI_DEPLOYMENT)."
)
AVISO_AZURE_CONEXION = "Sin conexión con Azure OpenAI. Intente de nuevo en unos minutos."
AVISO_INESPERADO = "No se pudo procesar la pregunta. Intente de nuevo."
AVISO_HISTORIAL = "Historial no disponible. Las conversaciones no se están guardando."

# Botones de la barra lateral alineados a la izquierda, como una lista, y el botón de
# borrar más pequeño, a la derecha.
ESTILO = """
<style>
[data-testid="stSidebar"] [data-testid="stBaseButton-tertiary"] {
    justify-content: flex-start; padding: 0.2rem 0.25rem; min-height: 0;
}
[data-testid="stSidebar"] [data-testid="stBaseButton-tertiary"] > div {
    justify-content: flex-start; width: 100%;
}
[data-testid="stSidebar"] [data-testid="stBaseButton-tertiary"] p { text-align: left; }
[data-testid="stSidebar"] [class*="st-key-borrar_"] button > div { justify-content: flex-end; }
[data-testid="stSidebar"] [class*="st-key-borrar_"] p {
    font-size: 0.8rem; color: #5A5A5A; text-align: right;
}
</style>
"""


# Estado de la pestaña
def obtener_agente() -> Agente | None:
    """Agente de esta pestaña del navegador; se crea la primera vez.

    Returns:
        El agente, o None si faltan las credenciales de Azure.
    """
    if "agente" not in st.session_state:
        try:
            st.session_state.agente = Agente()
        except AgenteNoDisponibleError:
            return None
        st.session_state.conversacion_id = None  # None = todavía no se guarda
        st.session_state.guardados = 0  # mensajes del historial ya guardados en SQL
        st.session_state.historial_caido = False
        st.session_state.aviso = None
        st.session_state.confirmar_borrar = None
    return st.session_state.agente


def empezar_nueva(agente: Agente) -> None:
    """Deja la pestaña lista para una conversación nueva."""
    agente.reiniciar()
    st.session_state.conversacion_id = None
    st.session_state.guardados = 0
    st.session_state.aviso = None


def historial_fallo() -> None:
    """Deja de usar el historial en esta pestaña; la página sigue sin guardar."""
    st.session_state.historial_caido = True


# Conversaciones guardadas
def abrir(agente: Agente, conversacion_id: int) -> None:
    """Carga una conversación guardada en el agente para seguirla con todo su contexto."""
    try:
        mensajes = historial.cargar_mensajes(conversacion_id)
    except historial.HistorialNoDisponibleError:
        historial_fallo()
        return
    agente.reiniciar()
    agente.historial.extend(mensajes)
    st.session_state.conversacion_id = conversacion_id
    st.session_state.guardados = len(mensajes)
    st.session_state.aviso = None


def guardar(agente: Agente, pregunta: str) -> None:
    """Guarda en SQL los mensajes nuevos del agente; crea la conversación si hace falta."""
    if st.session_state.historial_caido:
        return
    nuevos = agente.historial[1 + st.session_state.guardados :]
    try:
        if st.session_state.conversacion_id is None:
            st.session_state.conversacion_id = historial.crear(historial.titulo_de(pregunta))
        historial.guardar_mensajes(
            st.session_state.conversacion_id, nuevos, st.session_state.guardados
        )
    except historial.HistorialNoDisponibleError:
        historial_fallo()
        return
    st.session_state.guardados += len(nuevos)


def borrar(agente: Agente, conversacion_id: int) -> None:
    """Borra una conversación; si es la abierta, la pestaña pasa a una nueva."""
    try:
        historial.borrar(conversacion_id)
    except historial.HistorialNoDisponibleError:
        historial_fallo()
        return
    if st.session_state.conversacion_id == conversacion_id:
        empezar_nueva(agente)


def recientes() -> list[historial.Conversacion]:
    """Lista de recientes, o vacía si el historial no está disponible."""
    if st.session_state.historial_caido:
        return []
    try:
        return historial.listar_recientes()
    except historial.HistorialNoDisponibleError:
        historial_fallo()
        return []


# Preguntas
def sql_disponible() -> bool:
    """Prueba la conexión a SQL Server con una lectura mínima del usuario de solo lectura.

    Returns:
        True si SQL Server responde.
    """
    try:
        consultar("SELECT COUNT(*) AS n FROM rpt.proveedores")
    except Exception:  # noqa: BLE001 - cualquier falla se muestra con el mismo aviso
        return False
    return True


def responder(agente: Agente, pregunta: str) -> None:
    """Pasa la pregunta al agente y guarda la conversación.

    Si la pregunta no llegó al modelo (SQL Server o Azure caídos), no queda en el
    historial: solo se muestra un aviso.

    Args:
        agente: Agente de esta pestaña.
        pregunta: Texto del usuario.
    """
    st.session_state.aviso = None
    if not sql_disponible():
        st.session_state.aviso = AVISO_SQL
        return
    largo_antes = len(agente.historial)
    try:
        respuesta: Respuesta = agente.preguntar(pregunta)
    except Exception:  # noqa: BLE001 - preguntar() no lanza, pero la página nunca se cae
        logging.getLogger("agente").exception("Error inesperado en la página")
        del agente.historial[largo_antes:]
        st.session_state.aviso = AVISO_INESPERADO
        return
    if not respuesta.completa and respuesta.tokens_entrada == 0:
        # Sin un solo token, el modelo nunca contestó: es la conexión con Azure, no un
        # límite del agente. La pregunta no queda en la conversación.
        del agente.historial[largo_antes:]
        st.session_state.aviso = AVISO_AZURE_CONEXION
        return
    guardar(agente, pregunta)


# Dibujo
def texto_seguro(texto: str) -> str:
    """Escapa el signo $ para que Streamlit no lo lea como fórmula matemática."""
    return texto.replace("$", "\\$")


def mostrar_conversacion(agente: Agente) -> None:
    """Preguntas y respuestas de la conversación abierta, sin pasos intermedios."""
    for mensaje in agente.historial[1:]:
        if not historial.es_visible(mensaje):
            continue
        if mensaje["role"] == "user":
            with st.container(border=True):
                st.markdown(texto_seguro(mensaje["content"]))
        else:
            st.markdown(texto_seguro(mensaje["content"]))


def barra_lateral(agente: Agente) -> str | None:
    """Nueva conversación, ejemplos y conversaciones recientes.

    Args:
        agente: Agente de esta pestaña.

    Returns:
        La pregunta de ejemplo elegida en este clic, o None.
    """
    elegida = None
    with st.sidebar:
        if st.button("Nueva conversación", width="stretch"):
            empezar_nueva(agente)
            st.rerun()

        st.caption("Ejemplos")
        for numero, pregunta in enumerate(PREGUNTAS_EJEMPLO):
            if st.button(pregunta, key=f"ejemplo_{numero}", type="tertiary", width="stretch"):
                elegida = pregunta

        lista = recientes()
        if st.session_state.historial_caido:
            st.caption(AVISO_HISTORIAL)
        elif lista:
            st.caption("Recientes")
        for conversacion in lista:
            lista_recientes(agente, conversacion)
    return elegida


def lista_recientes(agente: Agente, conversacion: historial.Conversacion) -> None:
    """Una fila de la lista de recientes: abrir y borrar (con confirmación)."""
    abierta = conversacion.id == st.session_state.conversacion_id
    if st.session_state.confirmar_borrar == conversacion.id:
        st.caption(f"Borrar «{conversacion.titulo}»")
        si, no = st.columns(2)
        if si.button("Borrar", key=f"si_{conversacion.id}", width="stretch"):
            st.session_state.confirmar_borrar = None
            borrar(agente, conversacion.id)
            st.rerun()
        if no.button("Cancelar", key=f"no_{conversacion.id}", width="stretch"):
            st.session_state.confirmar_borrar = None
            st.rerun()
        return
    titulo, quitar = st.columns([3, 1], gap="small", vertical_alignment="center")
    etiqueta = f"**{conversacion.titulo}**" if abierta else conversacion.titulo
    if titulo.button(etiqueta, key=f"abrir_{conversacion.id}", type="tertiary", width="stretch"):
        abrir(agente, conversacion.id)
        st.rerun()
    if quitar.button(
        "Borrar", key=f"borrar_{conversacion.id}", type="tertiary", help="Borrar conversación"
    ):
        st.session_state.confirmar_borrar = conversacion.id
        st.rerun()


def main() -> None:
    """Dibuja la página y atiende la pregunta de este clic, si la hay."""
    st.set_page_config(page_title=TITULO, layout="centered")
    configurar_registro("agente")
    st.markdown(ESTILO, unsafe_allow_html=True)
    st.header(TITULO, anchor=False)

    agente = obtener_agente()
    if agente is None:
        st.error(AVISO_AZURE_CREDENCIALES)
        st.stop()

    elegida = barra_lateral(agente)
    mostrar_conversacion(agente)
    if st.session_state.aviso:
        st.warning(st.session_state.aviso)

    escrita = st.chat_input("Escriba su pregunta")
    pregunta = escrita or elegida
    if pregunta:
        with st.container(border=True):
            st.markdown(texto_seguro(pregunta))
        with st.spinner("Consultando datos..."):
            responder(agente, pregunta)
        # Vuelve a dibujar con la respuesta y la lista de recientes al día.
        st.rerun()


main()
