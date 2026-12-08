"""Etapa optuna_multiclase (T8): búsqueda de hiperparámetros y forma de entrenar de la multiclase."""
import json

import numpy as np
import optuna
import pandas as pd
import pytest

from comun import config
from comun.ganancia import ganancia_acumulada
from fabrica import comparar_2019 as comparar
from fabrica import optuna_multiclase as o
from pipeline.estrategias.multiclase_lgbm import a_probabilidad


def test_trial_0_es_la_receta_de_hoy():
    """El trial 0 es la receta multiclase de recetas_2019.json: el estudio arranca del punto conocido."""
    v = o.valores_actuales()
    receta = json.loads(comparar.RECETAS.read_text())["recetas"]["multiclase"]
    assert v["peso_baja1"] == 0.5 and v["continua_conservada"] == 0.2
    assert v["num_leaves"] == receta["params"]["num_leaves"] and v["learning_rate"] == 0.01
    r = o.receta_del_trial(optuna.trial.FixedTrial(v))
    assert r["params"] == receta["params"] | {"objective": "multiclass", "num_class": 3}
    assert r["entrenamiento"] == receta["entrenamiento"] and r["modelo"] == receta["modelo"]


def test_espacio_es_el_del_spec():
    """Un valor fuera de rango (la fracción de CONTINUA llega hasta 0,5) no se acepta."""
    v = o.valores_actuales() | {"continua_conservada": 0.9}
    with pytest.raises(ValueError):
        o.receta_del_trial(optuna.trial.FixedTrial(v))


def test_feval_es_la_ganancia_de_produccion():
    """La ganancia que mira el corte temprano es la de producción: P(BAJA_1)+P(BAJA_2) corregida."""
    clase = pd.Series(["CONTINUA"] * 50 + ["BAJA_2"] * 5 + ["BAJA_1"] * 5)
    p = np.random.default_rng(config.SEMILLA).dirichlet([5, 1, 1], len(clase))
    nombre, valor, mas_es_mejor = o.feval_ganancia(clase, 0.2)(p, None)
    esperado = ganancia_acumulada(clase.to_numpy(), a_probabilidad(p, 0.2)).max()
    assert (nombre, mas_es_mejor) == ("ganancia", True) and valor == pytest.approx(esperado)
