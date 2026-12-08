"""Chat en la terminal con el agente del planner.

Escribe una pregunta y presiona Enter. Escribe "salir" para terminar y "nueva" para
empezar una conversación sin historial. El agente recuerda la conversación, así que
puedes preguntar cosas como "¿y su proveedor?".

El detalle de cada pregunta (herramientas, tokens y costo) va a
logs/agente_AAAA-MM-DD.log, no a la pantalla.

Uso:
    python src/chat_agente.py
"""

import sys

from agente.agente import Agente, AgenteNoDisponibleError
from agente.registro import configurar_registro

COMANDOS_SALIR = {"salir", "exit", "quit"}


def main() -> int:
    """Abre el chat hasta que el usuario escriba "salir".

    Returns:
        0 al salir normalmente, 1 si el agente no se pudo iniciar.
    """
    configurar_registro("agente")
    try:
        agente = Agente()
    except AgenteNoDisponibleError as error:
        print(f"No se pudo iniciar el agente: {error}")
        return 1

    print('Asistente del planner. Escribe tu pregunta, "nueva" para reiniciar o "salir".\n')
    total_usd = 0.0
    while True:
        try:
            pregunta = input("Tú: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not pregunta:
            continue
        if pregunta.lower() in COMANDOS_SALIR:
            break
        if pregunta.lower() == "nueva":
            agente.reiniciar()
            print("Agente: Listo, empezamos una conversación nueva.\n")
            continue
        respuesta = agente.preguntar(pregunta)
        total_usd += respuesta.costo_usd
        print(f"Agente: {respuesta.texto}\n")
    print(f"Hasta luego. Costo aproximado de esta sesión: {total_usd:.5f} USD")
    return 0


if __name__ == "__main__":
    sys.exit(main())
