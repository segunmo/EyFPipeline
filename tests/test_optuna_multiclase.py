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
from tests.conftest import Mundo


@pytest.fixture(scope="module")
def mundo_t8(tmp_path_factory):
    """Un mundo sintético para todo el módulo (armarlo tarda): historia sembrada y base_lgbm@v1."""
    return Mundo(tmp_path_factory.mktemp("mundo_t8"))


@pytest.fixture(scope="module")
def datos_chicos(mundo_t8, tmp_path_factory):
    """Las matrices de la etapa: 201903–201909, sin 201910 (como las arma optuna_multiclase)."""
    d = comparar.matrices(mundo_t8.al, "base_lgbm@v1", tmp_path_factory.mktemp("matrices"))
    return {m: X for m, X in d.items() if m != comparar.MES_TEST}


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


def _receta_actual():
    return o.receta_del_trial(optuna.trial.FixedTrial(o.valores_actuales()))


def test_entrenar_trial_corta_temprano_y_es_determinista(datos_chicos):
    m1, it1, g1 = o.entrenar_trial(datos_chicos, _receta_actual(), config.SEMILLAS_BASE[0], rondas_max=30)
    m2, it2, g2 = o.entrenar_trial(datos_chicos, _receta_actual(), config.SEMILLAS_BASE[0], rondas_max=30)
    assert 1 <= it1 <= 30 and (it1, g1) == (it2, g2)
    assert m1.best_iteration == it1


def test_tiempo_puntuar_es_positivo(datos_chicos):
    m, _, _ = o.entrenar_trial(datos_chicos, _receta_actual(), config.SEMILLAS_BASE[0], rondas_max=5)
    assert o.tiempo_puntuar(m, datos_chicos[comparar.MES_SELECCION].drop(columns=[config.CLASE])) > 0


def _sin_estudio(al):
    """Borra el estudio guardado: cada test de búsqueda arranca de cero en el mundo compartido."""
    if al.datos.existe(o.CARPETA + "estudio.db"):
        al.datos.borrar(o.CARPETA + "estudio.db")


def _completos(estudio):
    return [t for t in estudio.trials if t.state == optuna.trial.TrialState.COMPLETE]


def test_busqueda_arranca_por_el_trial_0_y_llega_a_n(mundo_t8, datos_chicos, tmp_path):
    _sin_estudio(mundo_t8.al)
    s = o.buscar(mundo_t8.al, datos_chicos, ref_s=1.0, tmp=tmp_path, n_trials=3, rondas_max=5)
    completos = _completos(s)
    assert len(completos) == 3 and s.trials[0].params == o.valores_actuales()
    assert mundo_t8.al.datos.existe(o.CARPETA + "estudio.db")
    attrs = completos[0].user_attrs
    assert {"best_iter", "segundos_puntuar", "razon_tiempo", "restriccion", "segundos_entrenar"} <= set(attrs)
    assert attrs["restriccion"] == pytest.approx(attrs["razon_tiempo"] - o.LIMITE_TIEMPO)


def test_retomar_despues_de_un_corte_propone_lo_mismo(mundo_t8, datos_chicos, tmp_path, monkeypatch):
    """Un corte del spot en el medio: el trial cortado queda FAIL, los terminados no se repiten y
    los trials que siguen son los mismos que en una corrida sin cortes."""
    _sin_estudio(mundo_t8.al)
    entera = o.buscar(mundo_t8.al, datos_chicos, ref_s=1.0, tmp=tmp_path / "a", n_trials=4, rondas_max=5)
    _sin_estudio(mundo_t8.al)
    original, llamadas = o.entrenar_trial, []

    def cortar_en_la_segunda(*a, **k):
        llamadas.append(1)
        if len(llamadas) == 2:
            raise RuntimeError("spot")
        return original(*a, **k)
    monkeypatch.setattr(o, "entrenar_trial", cortar_en_la_segunda)
    with pytest.raises(RuntimeError, match="spot"):
        o.buscar(mundo_t8.al, datos_chicos, ref_s=1.0, tmp=tmp_path / "b", n_trials=4, rondas_max=5)
    monkeypatch.setattr(o, "entrenar_trial", original)
    cortada = o.buscar(mundo_t8.al, datos_chicos, ref_s=1.0, tmp=tmp_path / "c", n_trials=4, rondas_max=5)
    assert any(t.state == optuna.trial.TrialState.FAIL for t in cortada.trials)
    assert [t.params for t in _completos(cortada)] == [t.params for t in _completos(entera)]
