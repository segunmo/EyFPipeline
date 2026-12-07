"""Estrategias: la unidad que compara el reporte (ADR 0010).

Una estrategia es un módulo en esta carpeta con
    puntuar(features, artefactos, params) -> np.ndarray   # probabilidad por fila, mismo orden
y una regla de corte (abajo), elegida en produccion.yaml. Sumar una estrategia es escribir un
módulo y agregar una entrada al yaml: el orquestador y el reporte las recorren todas.
"""
import importlib
from types import ModuleType

import numpy as np

TIPOS_CORTE = ("top_n", "proporcion")


def envios(corte: dict, clientes: int) -> int:
    """Cuántos clientes se estimulan con este corte en un mes de `clientes` filas.

    - top_n: siempre N, sin importar cuántos clientes lleguen.
    - proporcion: una fracción de los clientes del mes (redondeada). Sigue al tamaño de la
      cartera: en 2020 llegan ~145 mil clientes contra ~135 mil en 2019 (ADR 0025).
    """
    if corte.get("tipo") not in TIPOS_CORTE:
        raise ValueError(f"tipo de corte desconocido: {corte!r} (conocidos: {TIPOS_CORTE})")
    if corte["tipo"] == "top_n":
        return int(corte["n"])
    fraccion = float(corte["fraccion"])
    if not 0 < fraccion < 1:
        raise ValueError(f"fracción de corte fuera de (0, 1): {fraccion}")
    return int(round(fraccion * clientes))


def describir(corte: dict) -> str:
    """El corte en palabras, para el reporte: "top_n 4500" o "proporcion 3.5%"."""
    if corte.get("tipo") == "proporcion":
        return f"proporcion {float(corte['fraccion']) * 100:g}%"
    return f"{corte['tipo']} {corte.get('n', '')}".strip()


def cortar(probabilidad: np.ndarray, corte: dict) -> np.ndarray:
    """enviar (0/1, int8) según el corte: los `envios(...)` de mayor probabilidad.

    El desempate es estable por posición: las filas llegan ordenadas por numero_de_cliente, así
    que ante probabilidades iguales gana siempre el mismo cliente y la salida es reproducible.
    """
    p = np.asarray(probabilidad, dtype=np.float64)
    n = envios(corte, len(p))
    orden = np.argsort(-p, kind="stable")
    enviar = np.zeros(len(p), dtype=np.int8)
    enviar[orden[:n]] = 1
    return enviar


def cargar_estrategia(modulo: str) -> ModuleType:
    return importlib.import_module(f"pipeline.estrategias.{modulo}")
