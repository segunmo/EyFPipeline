"""Estrategias, cortes (top-N y proporción) y produccion.yaml (Task 8, ADR 0025)."""
import numpy as np
import pandas as pd
import pytest

from comun import config
from comun.catalogo import Manifiesto
from comun.huellas import huella_archivo
from pipeline.config_produccion import Tiempo, leer_config
from pipeline.estrategias import cargar_estrategia, cortar, describir, envios
from tests.conftest import entrenar_modelo_chico


def test_top_n_con_empates():
    p = np.array([0.9, 0.5, 0.5, 0.5, 0.1])
    assert cortar(p, {"tipo": "top_n", "n": 2}).tolist() == [1, 1, 0, 0, 0]


def test_top_n_mayor_que_filas():
    assert cortar(np.array([0.2, 0.1]), {"tipo": "top_n", "n": 4500}).sum() == 2


def test_top_n_exacto():
    p = np.random.default_rng(config.SEMILLA).random(10_000)
    enviar = cortar(p, {"tipo": "top_n", "n": 4500})
    assert enviar.sum() == 4500 and enviar.dtype == np.int8
    assert p[enviar == 1].min() >= p[enviar == 0].max()


def test_proporcion_sigue_a_los_clientes():
    corte = {"tipo": "proporcion", "fraccion": 0.035}
    assert envios(corte, 135_633) == 4747 and envios(corte, 145_000) == 5075
    p = np.random.default_rng(config.SEMILLA).random(10_000)
    enviar = cortar(p, corte)
    assert enviar.sum() == 350 and p[enviar == 1].min() >= p[enviar == 0].max()
    assert describir(corte) == "proporcion 3.5%" and describir({"tipo": "top_n", "n": 4500}) == "top_n 4500"


@pytest.mark.parametrize("fraccion", [0, 1, 1.5, -0.1])
def test_proporcion_fuera_de_rango(fraccion):
    with pytest.raises(ValueError, match="fracción"):
        envios({"tipo": "proporcion", "fraccion": fraccion}, 1000)


def test_config_rechaza_fraccion_invalida(tmp_path):
    ruta = tmp_path / "p.yaml"
    ruta.write_text("campeona: a\nestrategias:\n  a: {modulo: promedio_lgbm, modelos: [x@v1], "
                    "corte: {tipo: proporcion, fraccion: 3.5}}\n"
                    "tiempo: {limite_s: 900, margen_s: 720, objetivo_uso_s: 600}\n")
    with pytest.raises(ValueError, match="fracción"):
        leer_config(ruta)


def test_corte_desconocido():
    with pytest.raises(ValueError):
        cortar(np.array([0.1]), {"tipo": "umbral", "valor": 0.5})


def test_config_real():
    """produccion.yaml después de la comparación de 2019 (ADR 0025, cierra Q3) y de T7 (ADR 0026)."""
    c = leer_config()
    assert c.campeona == "base_9s"
    assert set(c.estrategias) == {"base_9s", "base_9s_prop", "br_9s", "mc_9s"}
    assert c.estrategias["base_9s"].corte == {"tipo": "top_n", "n": 4500}
    assert c.estrategias["base_9s_prop"].corte == {"tipo": "proporcion", "fraccion": 0.035}
    # base_9s_prop cambia un solo eje: mismo modelo y parámetros que base_9s, otro corte.
    assert c.estrategias["base_9s"].modelos == c.estrategias["base_9s_prop"].modelos == ["base_lgbm@v1"]
    assert c.estrategias["base_9s"].params == c.estrategias["base_9s_prop"].params == {}
    assert c.estrategias["br_9s"].modelos == ["br_lgbm@v1"]  # ADR 0023: retadora, con su FE
    assert c.estrategias["br_9s"].corte == {"tipo": "top_n", "n": 4500}
    # ADR 0026: la multiclase es una alternativa más (no la campeona), con el corte de la campeona.
    assert c.estrategias["mc_9s"].modulo == "multiclase_lgbm" and c.estrategias["mc_9s"].modelos == ["mc_lgbm@v2"]
    assert c.estrategias["mc_9s"].corte == c.estrategias["base_9s"].corte
    assert not any(e.corte.get("provisorio") for e in c.estrategias.values())  # Q3 cerrada
    assert c.tiempo == Tiempo(limite_s=900, margen_s=720, objetivo_uso_s=600)  # ADR 0018


def test_config_tiempo_incoherente(tmp_path):
    """El margen no puede pasar del límite, ni el piso de uso del margen."""
    ruta = tmp_path / "p.yaml"
    ruta.write_text("campeona: a\nestrategias:\n  a: {modulo: promedio_lgbm, modelos: [x@v1], "
                    "corte: {tipo: top_n, n: 1}}\ntiempo: {limite_s: 900, margen_s: 960, objetivo_uso_s: 600}\n")
    with pytest.raises(ValueError, match="tiempo"):
        leer_config(ruta)


def test_config_campeona_inexistente(tmp_path):
    ruta = tmp_path / "p.yaml"
    ruta.write_text("campeona: otra\nestrategias:\n  a: {modulo: promedio_lgbm, modelos: [x@v1], "
                    "corte: {tipo: top_n, n: 1}}\n")
    with pytest.raises(ValueError, match="campeona"):
        leer_config(ruta)


@pytest.fixture
def modelo_chico_2_semillas(tmp_path):
    rng = np.random.default_rng(config.SEMILLA)
    X = pd.DataFrame({"a": rng.normal(size=400), "b": rng.normal(size=400)})
    y = (X["a"] + rng.normal(scale=0.5, size=400) > 0).astype(int)
    rutas = {r.name: r for r in (entrenar_modelo_chico(X, y, s, tmp_path) for s in (1977, 1978))}
    m = Manifiesto(modelo_id="chico", version="v1", fe_version="x", meses_ajuste=[201903],
                   semillas=[1977, 1978], features=["a", "b"],
                   archivos={n: huella_archivo(r) for n, r in rutas.items()}, params={},
                   commit="x", creado="x")
    return {"chico@v1": (m, rutas)}, X


def test_promedio_lgbm_filtra_semillas(modelo_chico_2_semillas):
    artefactos, X = modelo_chico_2_semillas
    estrategia = cargar_estrategia("promedio_lgbm")
    p_todas = estrategia.puntuar(X, artefactos, {})
    p_una = estrategia.puntuar(X, artefactos, {"semillas": [1977]})
    p_otra = estrategia.puntuar(X, artefactos, {"semillas": [1978]})
    np.testing.assert_allclose(p_todas, (p_una + p_otra) / 2)
    assert p_todas.shape == (len(X),) and ((p_todas > 0) & (p_todas < 1)).all()


def test_promedio_lgbm_falta_columna(modelo_chico_2_semillas):
    artefactos, X = modelo_chico_2_semillas
    with pytest.raises(KeyError, match="b"):
        cargar_estrategia("promedio_lgbm").puntuar(X.drop(columns="b"), artefactos, {})


def test_promedio_lgbm_semilla_inexistente(modelo_chico_2_semillas):
    artefactos, X = modelo_chico_2_semillas
    with pytest.raises(ValueError, match="2007"):
        cargar_estrategia("promedio_lgbm").puntuar(X, artefactos, {"semillas": [2007]})


def test_promedio_lgbm_usa_todos_los_nucleos_y_da_lo_mismo(modelo_chico_2_semillas, monkeypatch):
    """Predecir en paralelo es determinista (cada fila se puntúa sola) y hace falta por tiempo:
    6 modelos de 2.689 árboles sobre 160k filas en un solo hilo se comen el presupuesto del mes."""
    import lightgbm as lgb
    artefactos, X = modelo_chico_2_semillas
    hilos = []
    original = lgb.Booster.predict
    monkeypatch.setattr(lgb.Booster, "predict",
                        lambda self, data, **kw: hilos.append(kw.get("num_threads")) or original(self, data, **kw))
    p = cargar_estrategia("promedio_lgbm").puntuar(X, artefactos, {})
    assert hilos and all(h in (None, 0) for h in hilos)
    monkeypatch.undo()
    esperado = np.mean([lgb.Booster(model_file=str(r)).predict(X, num_threads=1)
                        for r in artefactos["chico@v1"][1].values()], axis=0)
    np.testing.assert_array_equal(p, esperado)


def test_multiclase_a_probabilidad():
    """P(BAJA_1) + P(BAJA_2), deshaciendo el submuestreo de los CONTINUA (ADR 0026)."""
    from pipeline.estrategias.multiclase_lgbm import a_probabilidad
    p = np.array([[0.5, 0.25, 0.25], [0.9, 0.05, 0.05], [1.0, 0.0, 0.0]])
    # q = 1: sin submuestreo, es la suma. q = 0.2: odds × 0.2 (0.5 → 1/6, 0.1 → 0.02/0.92).
    assert np.allclose(a_probabilidad(p, 1.0), [0.5, 0.1, 0.0])
    assert np.allclose(a_probabilidad(p, 0.2), [1 / 6, 0.02 / 0.92, 0.0])
    with pytest.raises(ValueError, match="3 clases"):
        a_probabilidad(np.array([0.1, 0.2]), 0.2)


def test_multiclase_lgbm_puntua(tmp_path):
    import lightgbm as lgb
    rng = np.random.default_rng(config.SEMILLA)
    X = pd.DataFrame(rng.normal(size=(300, 4)), columns=list("abcd"))
    y = rng.integers(0, 3, 300)
    rutas = {}
    for s in (1977, 1978):
        params = dict(objective="multiclass", num_class=3, num_leaves=4, min_data_in_leaf=5, seed=s,
                      deterministic=True, force_row_wise=True, verbose=-1, num_threads=1)
        ruta = tmp_path / f"multiclase_seed{s}.txt"
        lgb.train(params, lgb.Dataset(X, label=y), num_boost_round=5).save_model(str(ruta))
        rutas[ruta.name] = ruta
    m = Manifiesto(modelo_id="mc", version="v1", fe_version="x", meses_ajuste=[201903],
                   semillas=[1977, 1978], features=list("abcd"),
                   archivos={n: huella_archivo(r) for n, r in rutas.items()},
                   params={"continua_conservada": 0.2}, commit="t", creado="t")
    p = cargar_estrategia("multiclase_lgbm").puntuar(X, {"mc@v1": (m, rutas)}, {})
    assert p.shape == (300,) and ((p > 0) & (p < 1)).all()
    from pipeline.estrategias.multiclase_lgbm import a_probabilidad
    esperado = np.mean([a_probabilidad(lgb.Booster(model_file=str(r)).predict(X), 0.2) for r in rutas.values()], axis=0)
    assert np.allclose(p, esperado)
