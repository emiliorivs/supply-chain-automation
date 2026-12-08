"""Agente de IA que contesta preguntas del planner con los datos de SQL Server.

La lógica está separada de la interfaz, para poder cambiar una sin tocar la otra:
    agente.agente: conversación con el modelo, uso de herramientas y límites
    agente.catalogo: herramientas que ve el modelo y su ejecución segura
    agente.herramientas: las seis herramientas
    agente.busquedas: búsqueda de materiales y proveedores
    agente.fichas: formato y totales de lo que devuelven las herramientas
    agente.consultas: consultas SQL fijas sobre las vistas rpt
    agente.lectura: conexión de solo lectura como agente_lectura
    agente.formatos: formato de números y fechas, igual que el Excel
    agente.conversaciones: conversaciones guardadas en el esquema app
    agente.registro: log diario en logs/
Interfaces (en src): chat_agente.py (terminal) y app_agente.py (página local).
"""
