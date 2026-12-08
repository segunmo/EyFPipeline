"""Promedio de LightGBM: la probabilidad media de varios modelos (una semilla por archivo).

Es la estrategia del baseline (6 semillas promediadas) y también la de una sola semilla:
`params["semillas"]` elige cuáles usar; si no se dice, usa todas las del manifiesto.
"""
import re

import lightgbm as lgb
import numpy as np
import pandas as pd

# `..._seed_1977.txt` (fábrica, tests) o `trial7_seed1977.txt` (los modelos de experimentos/base/).
_SEMILLA = re.compile(r"seed_?(\d+)\.txt$")


def _archivos_por_semilla(rutas: dict) -> dict[int, object]:
    return {int(m.group(1)): ruta for nombre, ruta in rutas.items() if (m := _SEMILLA.search(nombre))}


def predicciones(features: pd.DataFrame, artefactos: dict, params: dict):
    """Para cada modelo de cada semilla: (manifiesto, lo que devuelve su predict). Lo usa también
    multiclase_lgbm, que después convierte las tres columnas en una probabilidad de baja."""
    for ref, (manifiesto, rutas) in artefactos.items():
        faltan = [c for c in manifiesto.features if c not in features.columns]
        if faltan:
            raise KeyError(f"{ref}: faltan features {faltan[:5]}")
        X = features[manifiesto.features]
        por_semilla = _archivos_por_semilla(rutas)
        for semilla in params.get("semillas", manifiesto.semillas):
            if semilla not in por_semilla:
                raise ValueError(f"{ref}: no hay modelo para la semilla {semilla}")
            modelo = lgb.Booster(model_file=str(por_semilla[semilla]))
            # En paralelo (todos los núcleos): cada fila se puntúa sola recorriendo los árboles,
            # así que el resultado no depende de la cantidad de hilos, y en un solo hilo 6 modelos
            # de 2.689 árboles sobre 160k filas se comen el presupuesto del mes (ADR 0018).
            yield manifiesto, modelo.predict(X)


def puntuar(features: pd.DataFrame, artefactos: dict, params: dict) -> np.ndarray:
    return np.mean([p for _, p in predicciones(features, artefactos, params)], axis=0)
