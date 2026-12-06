"""Drift (PSI), métricas de meses con clase madura y reporte acumulativo (Tasks 9 y 10)."""
import numpy as np
import pandas as pd
import pytest

from comun import config
from pipeline.drift import psi, tabla_drift
from pipeline.config_produccion import Tiempo
from pipeline.madurar import COLUMNAS, metricas_maduras, metricas_y_curvas
from pipeline.reporte import generar_reporte

TIEMPO = Tiempo(limite_s=900, margen_s=720, objetivo_uso_s=600)


# --- drift -------------------------------------------------------------------

def test_psi_igual_es_cero():
    x = np.random.default_rng(config.SEMILLA).normal(size=5000)
    assert psi(x, x) == pytest.approx(0, abs=1e-9)


def test_psi_corrido_es_grande():
    rng = np.random.default_rng(config.SEMILLA)
    assert psi(rng.normal(size=5000), rng.normal(1, 1, size=5000)) > 0.25


def test_psi_cuenta_los_nulos():
    rng = np.random.default_rng(config.SEMILLA)
    x = rng.normal(size=5000)
    y = x.copy()
    y[:2500] = np.nan  # mitad nula: la distribución cambió aunque los valores no
    assert psi(x, y) > 0.25


def test_psi_columna_constante():
    assert psi(np.zeros(100), np.zeros(100)) == pytest.approx(0, abs=1e-9)


def test_tabla_drift_ordenada():
    rng = np.random.default_rng(config.SEMILLA)
    ref = pd.DataFrame({"a": rng.normal(size=1000), "b": rng.normal(size=1000)})
    act = pd.DataFrame({"a": rng.normal(size=1000), "b": rng.normal(3, 1, size=1000)})
    t = tabla_drift(ref, act, ["a", "b"])
    assert list(t.columns) == ["variable", "psi", "nulos_ref", "nulos_actual"]
    assert t["variable"].tolist() == ["b", "a"]


# --- madurar -----------------------------------------------------------------

def _scores():
    filas = []
    for mes in (202001, 202002):
        for cli, p, env in [(1, 0.9, 1), (2, 0.8, 1), (3, 0.1, 0)]:
            filas.append((mes, "s1", cli, p, env))
    return pd.DataFrame(filas, columns=["foto_mes", "estrategia", "numero_de_cliente", "probabilidad", "enviar"])


def test_madurar_solo_meses_completos():
    clase = pd.DataFrame({
        "numero_de_cliente": [1, 2, 3, 1, 2, 3], "foto_mes": [202001] * 3 + [202002] * 3,
        "clase_ternaria": ["BAJA_2", "CONTINUA", "BAJA_1", "CONTINUA", None, None]})
    m = metricas_maduras(_scores(), clase)
    assert m["foto_mes"].tolist() == [202001]
    fila = m.iloc[0]
    assert fila["envios"] == 2
    assert fila["ganancia_real"] == 1_072_500 - 27_500
    assert fila["envios_optimo"] == 1 and fila["ganancia_optima"] == 1_072_500
    assert 0 <= fila["auc"] <= 1
    assert (fila["clientes"], fila["bajas_2"], fila["aciertos"]) == (3, 1, 1)


def test_madurar_sin_meses():
    clase = pd.DataFrame({"numero_de_cliente": [1], "foto_mes": [202001], "clase_ternaria": [None]})
    m = metricas_maduras(_scores(), clase)
    assert m.empty and "ganancia_real" in m.columns


def test_curvas_en_la_grilla_y_coherentes_con_las_metricas():
    # 1.200 clientes: la grilla de 500 llega a 0, 500 y 1.000 (no pasa de los clientes del mes)
    rng = np.random.default_rng(config.SEMILLA)
    n = 1200
    scores = pd.DataFrame({"foto_mes": 202001, "estrategia": "s1", "numero_de_cliente": np.arange(n),
                           "probabilidad": rng.random(n), "enviar": 0})
    clase = pd.DataFrame({"numero_de_cliente": np.arange(n), "foto_mes": 202001,
                          "clase_ternaria": rng.choice(["BAJA_2", "CONTINUA"], size=n, p=[0.1, 0.9])})
    m, curvas = metricas_y_curvas(scores, clase)
    assert curvas["envios"].tolist() == [0, 500, 1000]
    assert curvas["ganancia"].iloc[0] == 0
    # el óptimo es el máximo de la curva completa: ningún punto de la grilla lo supera
    assert curvas["ganancia"].max() <= m["ganancia_optima"].iloc[0]
    pd.testing.assert_frame_equal(m, metricas_maduras(scores, clase))


# --- reporte -----------------------------------------------------------------

@pytest.fixture
def tablas_minimas():
    return {
        "corridas": pd.DataFrame({"foto_mes": [202001, 202001], "paso": ["features", "total"],
                                  "segundos": [10.0, 40.0]}),
        "reparaciones": pd.DataFrame({"foto_mes": [202001], "columna": ["mcomisiones"],
                                      "tipo": ["faltante"], "regla": ["a_nulo"]}),
        "drift": pd.DataFrame({"foto_mes": [202001], "contra": ["201912"], "variable": ["a"], "psi": [0.3]}),
        "scores": pd.DataFrame({"foto_mes": [202001], "estrategia": ["s1"], "p50": [0.1], "p90": [0.5],
                                "p99": [0.9], "envios": [4500]}),
        "solapamiento": pd.DataFrame({"foto_mes": [202001], "estrategia_a": ["s1"],
                                      "estrategia_b": ["s2"], "jaccard_top": [0.8]}),
        "maduras": pd.DataFrame(columns=COLUMNAS),
    }


def test_reporte_secciones_y_alertas(tmp_path, tablas_minimas):
    """ADR 0018: pasar el margen (720 s) es SIN MARGEN; pasar el límite (900 s), SUPERA 15 MIN."""
    c = tablas_minimas["corridas"]
    c.loc[len(c)] = [202002, "total", 721.0]
    c.loc[len(c)] = [202003, "total", 901.0]
    html = generar_reporte(tablas_minimas, tmp_path, TIEMPO).read_text(encoding="utf-8")
    for t in ["Resumen", "Resultados por estrategia", "Calidad de datos", "Tiempos", "Anexo", "Drift", "SIN MARGEN",
              "SUPERA 15 MIN", "2 de 3 meses",
              "todavía no hay meses con clase completa"]:
        assert t in html
    assert (tmp_path / "maduras.csv").exists() and (tmp_path / "corridas.csv").exists()


def test_reporte_muestra_lo_pendiente(tmp_path, tablas_minimas):
    html = generar_reporte(tablas_minimas, tmp_path, TIEMPO, ["Corte PROVISORIO en base_9s"]).read_text(encoding="utf-8")
    assert "PENDIENTE" in html and "Corte PROVISORIO en base_9s" in html
    assert "PENDIENTE" not in generar_reporte(tablas_minimas, tmp_path, TIEMPO).read_text(encoding="utf-8")


def test_reporte_uso_del_presupuesto(tmp_path, tablas_minimas):
    """Un mes corto no es un error: se muestra cuánto del presupuesto usó (40 s de 900)."""
    html = generar_reporte(tablas_minimas, tmp_path, TIEMPO).read_text(encoding="utf-8")
    assert "0:40 de 15:00" in html
    assert "SIN MARGEN" not in html and "SUPERA" not in html


def test_el_anexo_queda_cerrado(tmp_path, tablas_minimas):
    """El reporte se explica en 15 min: a la vista, las 4 secciones; el detalle se abre si preguntan."""
    html = generar_reporte(tablas_minimas, tmp_path, TIEMPO).read_text(encoding="utf-8")
    assert html.count("class='anexo'") == 5 and "<details open" not in html


def test_reporte_con_maduras_grafica(tmp_path, tablas_minimas):
    tablas_minimas["maduras"] = pd.DataFrame({
        "foto_mes": [202001, 202001], "estrategia": ["s1", "s2"], "envios": [4500, 4500],
        "ganancia_real": [1e8, 9e7], "auc": [0.9, 0.88], "envios_optimo": [4000, 5000],
        "ganancia_optima": [1.1e8, 9.5e7], "clientes": 150_000, "bajas_2": 900, "aciertos": [200, 190]})
    html = generar_reporte(tablas_minimas, tmp_path, TIEMPO).read_text(encoding="utf-8")
    assert "todavía no hay meses" not in html
    assert html.count("data:image/png;base64,") >= 3
