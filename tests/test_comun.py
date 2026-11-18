"""Tests de las utilidades comunes con datos sintéticos (no necesitan el parquet).

Correr: .venv/bin/python -m pytest -q
"""
import numpy as np
import pytest

from comun import config, ganancia, metricas
from comun.meses import verificar_meses


# --- Guarda de meses ---------------------------------------------------------

def test_meses_validos():
    assert verificar_meses([201903, 201904], "ajuste") == [201903, 201904]
    assert verificar_meses([201908], "seleccion") == [201908]
    assert verificar_meses([201910], "test") == [201910]


@pytest.mark.parametrize("meses,uso", [
    ([201910], "ajuste"),          # el test no se usa para entrenar
    ([201910], "seleccion"),       # ni para elegir
    ([201911], "ajuste"),          # dashboard
    ([201912], "seleccion"),       # dashboard
    ([202001], "ajuste"),          # 2020 prohibido
    ([201908], "test"),            # el test es solo 201910
    ([201812], "ajuste"),          # antes del dataset
    ([201913], "ajuste"),          # no es un mes
    ([201903], "entrenar"),        # uso desconocido
])
def test_meses_prohibidos(meses, uso):
    with pytest.raises(ValueError):
        verificar_meses(meses, uso)


# --- Ganancia ----------------------------------------------------------------

def test_curva_ganancia_a_mano():
    clase = np.array(["CONTINUA", "BAJA_2", "BAJA_1", "BAJA_2"])
    score = np.array([0.9, 0.8, 0.7, 0.1])
    g = ganancia.ganancia_acumulada(clase, score)
    a, c = config.GANANCIA_ACIERTO, config.COSTO_ESTIMULO
    # orden por score: CONTINUA, BAJA_2, BAJA_1 (cuenta como costo: no paga), BAJA_2
    assert list(g) == [0, -c, -c + a, -2 * c + a, -2 * c + 2 * a]


def test_empates_usan_el_orden_de_filas():
    clase = np.array(["CONTINUA", "BAJA_2"])
    score = np.array([0.5, 0.5])
    # Empate: gana la primera fila (orden estable), así que el primer envío es CONTINUA.
    assert ganancia.ganancia_acumulada(clase, score)[1] == -config.COSTO_ESTIMULO


def test_elegir_corte_primer_maximo():
    cortes = np.array([0, 500, 1000, 1500])
    assert ganancia.elegir_corte(cortes, np.array([0, 10, 10, 5])) == (500, 10.0)


# --- Métricas ----------------------------------------------------------------

def test_ne_del_modelo_tonto_es_uno():
    y = np.array([0] * 90 + [1] * 10)
    p = np.full(100, 0.1)
    assert metricas.normalized_entropy(y, p) == pytest.approx(1.0)
    assert metricas.calibracion(y, p) == pytest.approx(1.0)


def test_calibracion_detecta_sobreestimacion():
    y = np.array([0] * 90 + [1] * 10)
    assert metricas.calibracion(y, np.full(100, 0.2)) == pytest.approx(2.0)


def test_ne_premia_la_calibracion_y_el_auc_no():
    # Mismo orden, distinta escala: el AUC no cambia, la NE sí (el ejemplo del paper).
    rng = np.random.default_rng(config.SEMILLA)  # hasta en los tests, la semilla sale de la config
    y = rng.binomial(1, 0.05, 5000)
    p = np.clip(0.05 + 0.1 * (y - 0.05) + rng.normal(0, 0.02, 5000), 0.001, 0.999)
    inflada = np.clip(p * 3, 0, 0.999)
    assert metricas.auc(y, p) == pytest.approx(metricas.auc(y, inflada))
    assert metricas.normalized_entropy(y, p) < metricas.normalized_entropy(y, inflada)
