"""Promedio de LightGBM multiclase (ADR 0026): la pieza B de T7, que viene de la estrategia ganadora
de la primera competencia (repo de Emmanuel Valdez).

Cada modelo se entrenó con tres clases (CONTINUA = 0, BAJA_1 = 1, BAJA_2 = 2), las BAJA_1 a medio
peso y una fracción de los CONTINUA (fabrica/entrenar_multiclase.py). Su predict devuelve las tres
probabilidades; el puntaje de baja es P(BAJA_1) + P(BAJA_2), corregido por el submuestreo:
con una fracción q de los CONTINUA, las odds de baja quedan multiplicadas por 1/q, así que
p = q·p̂ / (q·p̂ + 1 − p̂). La corrección no cambia el orden de un modelo; sí el promedio de las
semillas, que así promedia probabilidades en la misma escala que las del base.

q no se escribe acá: lo dice el manifiesto del modelo (`params.continua_conservada`), porque es
una propiedad de cómo se entrenó.
"""
import numpy as np
import pandas as pd

from pipeline.estrategias.promedio_lgbm import predicciones


def a_probabilidad(p: np.ndarray, q: float) -> np.ndarray:
    """(n, 3) de un modelo multiclase → probabilidad de baja corregida por el submuestreo."""
    if p.ndim != 2 or p.shape[1] != 3:
        raise ValueError(f"se esperaba un modelo de 3 clases y predict devolvió {p.shape}")
    b = p[:, 1:].sum(axis=1)
    return q * b / (q * b + 1 - b)


def puntuar(features: pd.DataFrame, artefactos: dict, params: dict) -> np.ndarray:
    return np.mean([a_probabilidad(p, m.params["continua_conservada"])
                    for m, p in predicciones(features, artefactos, params)], axis=0)
