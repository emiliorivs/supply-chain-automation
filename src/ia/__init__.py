"""Análisis de la semana escrito por IA (Azure OpenAI) a partir de resultados ya calculados.

Módulos:
- ia.analisis: pide el análisis al modelo y lo valida (lo usa analizar_reorden.py).
- ia.datos: arma los datos que se mandan al modelo.
- ia.azure: credenciales del .env y costo de cada llamada (también para el agente).
- ia.numeros: revisa que el texto no traiga números inventados.
"""
