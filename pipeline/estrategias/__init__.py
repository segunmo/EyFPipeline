"""Estrategias: la unidad que compara el reporte (ADR 0010).

Una estrategia es un módulo en esta carpeta con
    puntuar(features, artefactos, params) -> np.ndarray   # probabilidad por fila, mismo orden
y una regla de corte (abajo), elegida en produccion.yaml. Sumar una estrategia es escribir un
módulo y agregar una entrada al yaml: el orquestador y el reporte las recorren todas.
"""
import importlib
from types import ModuleType

import numpy as np

TIPOS_CORTE = ("top_n",)


def cortar(probabilidad: np.ndarray, corte: dict) -> np.ndarray:
    """enviar (0/1, int8) según el corte. top_n: los N de mayor probabilidad.

    El desempate es estable por posición: las filas llegan ordenadas por numero_de_cliente, así
    que ante probabilidades iguales gana siempre el mismo cliente y la salida es reproducible.
    """
    if corte.get("tipo") not in TIPOS_CORTE:
        raise ValueError(f"tipo de corte desconocido: {corte!r} (conocidos: {TIPOS_CORTE})")
    p = np.asarray(probabilidad, dtype=np.float64)
    orden = np.argsort(-p, kind="stable")
    enviar = np.zeros(len(p), dtype=np.int8)
    enviar[orden[: int(corte["n"])]] = 1
    return enviar


def cargar_estrategia(modulo: str) -> ModuleType:
    return importlib.import_module(f"pipeline.estrategias.{modulo}")
