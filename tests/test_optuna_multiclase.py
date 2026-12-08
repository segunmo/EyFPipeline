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
    """Un corte del spot en el medio (el proceso muere: no corre nada más, ni la subida del estudio):
    los terminados no se repiten y los trials que siguen son los mismos que sin cortes."""
    _sin_estudio(mundo_t8.al)
    entera = o.buscar(mundo_t8.al, datos_chicos, ref_s=1.0, tmp=tmp_path / "a", n_trials=4, rondas_max=5)
    _sin_estudio(mundo_t8.al)
    original, llamadas, muerto = o.entrenar_trial, [], []
    subir = mundo_t8.al.datos.subir

    def cortar_en_la_segunda(*a, **k):
        llamadas.append(1)
        if len(llamadas) == 2:
            muerto.append(1)               # desde acá el proceso "ya no existe": no sube nada
            raise RuntimeError("spot")
        return original(*a, **k)
    monkeypatch.setattr(o, "entrenar_trial", cortar_en_la_segunda)
    monkeypatch.setattr(mundo_t8.al.datos, "subir", lambda *a, **k: None if muerto else subir(*a, **k))
    with pytest.raises(RuntimeError, match="spot"):
        o.buscar(mundo_t8.al, datos_chicos, ref_s=1.0, tmp=tmp_path / "b", n_trials=4, rondas_max=5)
    monkeypatch.setattr(o, "entrenar_trial", original)
    monkeypatch.setattr(mundo_t8.al.datos, "subir", subir)
    cortada = o.buscar(mundo_t8.al, datos_chicos, ref_s=1.0, tmp=tmp_path / "c", n_trials=4, rondas_max=5)
    assert [t.params for t in _completos(cortada)] == [t.params for t in _completos(entera)]


def test_un_trial_que_falla_siempre_no_traba_el_estudio(mundo_t8, datos_chicos, tmp_path, monkeypatch):
    """Si unos parámetros fallan con un error (no un corte), queda FAIL en el bucket y, al relanzar,
    Optuna propone OTROS: si no, el mismo error se repetiría para siempre."""
    _sin_estudio(mundo_t8.al)
    original, propuestos = o.entrenar_trial, []

    def falla_el_segundo(datos, receta, *a, **k):
        propuestos.append(receta["params"]["num_leaves"])
        if len(propuestos) == 2:
            raise ValueError("error de estos parámetros")
        return original(datos, receta, *a, **k)
    monkeypatch.setattr(o, "entrenar_trial", falla_el_segundo)
    with pytest.raises(ValueError):
        o.buscar(mundo_t8.al, datos_chicos, ref_s=1.0, tmp=tmp_path / "a", n_trials=3, rondas_max=5)
    o.buscar(mundo_t8.al, datos_chicos, ref_s=1.0, tmp=tmp_path / "b", n_trials=3, rondas_max=5)
    assert propuestos[2] != propuestos[1]   # el relanzamiento no repite los parámetros que fallaron


def _estudio_en_memoria(trials):
    """Un estudio con trials ya terminados: (ganancia, restriccion) por trial, numerados en orden.
    El trial 0 es la receta de hoy."""
    s = optuna.create_study(direction="maximize")
    for i, (valor, restriccion) in enumerate(trials):
        s.add_trial(optuna.trial.create_trial(value=valor, user_attrs={"restriccion": restriccion, "receta_actual": i == 0}))
    return s


def test_trial_lento_no_va_al_desempate():
    # trial 0 = la receta de hoy (peor); el 1 es el mejor pero lento; 2 y 3 cumplen.
    s = _estudio_en_memoria([(10, -0.1), (99, 0.5), (50, -0.2), (60, 0.0)])
    assert o.candidatos(s, n=2) == [3, 2, 0]


def test_si_ninguno_cumple_el_desempate_es_solo_el_trial_0():
    s = _estudio_en_memoria([(10, 0.4), (99, 0.5)])
    assert o.candidatos(s, n=5) == [0]


def test_etapa_completa_y_reanudable(mundo_t8, monkeypatch):
    from fabrica import entrenar_multiclase
    _sin_estudio(mundo_t8.al)
    entrenar_multiclase.entrenar_multiclase(mundo_t8.al, "v1", config.SEMILLAS_BASE[:1], rondas=3)  # la referencia
    vistos = []
    original = o.entrenar_trial
    monkeypatch.setattr(o, "entrenar_trial", lambda datos, *a, **k: (vistos.append(sorted(datos)), original(datos, *a, **k))[1])
    r = o.optuna_multiclase(mundo_t8.al, n_trials=3, rondas_max=5)
    assert r["receta"]["entrenamiento"]["objetivo"] == "multiclase" and r["receta"]["rondas"] >= 1
    assert r["receta"]["params"]["objective"] == "multiclass" and r["ganador"] in [f["trial"] for f in r["desempate"]]
    assert 0 in [f["trial"] for f in r["desempate"]]                 # la receta de hoy, siempre
    assert vistos and all(comparar.MES_TEST not in ms for ms in vistos)  # 201910 no se usa
    for f in r["desempate"]:
        for s in o.SEMILLAS_DESEMPATE:
            assert mundo_t8.al.datos.existe(f"{o.CARPETA}desempate/trial={f['trial']}/seed={s}.parquet")
    assert mundo_t8.al.datos.existe(o.CARPETA + "trials.csv")
    # Ya terminada: no entrena nada y devuelve el mismo resumen.
    monkeypatch.setattr(o, "entrenar_trial", lambda *a, **k: pytest.fail("reentrenó"))
    monkeypatch.setattr(o.comparar, "entrenar", lambda *a, **k: pytest.fail("reentrenó"))
    assert o.optuna_multiclase(mundo_t8.al, n_trials=3, rondas_max=5) == r


def test_si_la_receta_de_hoy_falla_se_vuelve_a_correr(mundo_t8, datos_chicos, tmp_path, monkeypatch):
    """Si el trial con la receta de hoy falla (queda FAIL en el bucket), al retomar se vuelve a
    encolar: el desempate necesita esa referencia terminada."""
    _sin_estudio(mundo_t8.al)
    original = o.entrenar_trial
    monkeypatch.setattr(o, "entrenar_trial", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("spot")))
    with pytest.raises(RuntimeError):
        o.buscar(mundo_t8.al, datos_chicos, ref_s=1.0, tmp=tmp_path / "a", n_trials=2, rondas_max=5)
    monkeypatch.setattr(o, "entrenar_trial", original)
    s = o.buscar(mundo_t8.al, datos_chicos, ref_s=1.0, tmp=tmp_path / "b", n_trials=2, rondas_max=5)
    actual = [t for t in _completos(s) if t.params == o.valores_actuales()]
    assert len(actual) == 1 and actual[0].user_attrs["receta_actual"]
    assert actual[0].number in o.candidatos(s, n=1)
