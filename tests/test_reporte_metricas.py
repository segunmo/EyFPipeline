"""Reglas de lectura del reporte: artefactos, recurrentes, alertas, comparación y tendencias."""
import numpy as np
import pandas as pd
import pytest

from pipeline import reporte_metricas as rm
from pipeline.config_produccion import Tiempo
from pipeline.drift import psi
from pipeline.reporte import generar_reporte

TIEMPO = Tiempo(limite_s=900, margen_s=720, objetivo_uso_s=600)


def _drift(filas):
    return pd.DataFrame(filas, columns=["foto_mes", "contra", "variable", "psi"])


def _reparaciones(filas):
    return pd.DataFrame([(m, c, "toda_cero", "a_nulo") for m, c in filas],
                        columns=["foto_mes", "columna", "tipo", "regla"])


# --- drift -------------------------------------------------------------------

def test_tope_psi_es_el_de_una_variable_que_pasa_entera_a_nulo():
    ref = np.ones(1000)               # sin nulos, todo en un bin
    actual = np.full(1000, np.nan)    # reparada a nulo
    assert psi(ref, actual) == pytest.approx(rm.TOPE_PSI)


def test_artefactos_del_mes_y_del_mes_anterior():
    d = _drift([(202002, "201912", "x", 18.4), (202003, "mes_anterior", "x", 13.6),
                (202003, "201912", "x", 0.01), (202003, "201912", "y", 7.0)])
    m = rm.marcar_artefactos(d, _reparaciones([(202002, "x")]))
    # x se reparó en 202002: su PSI de ese mes y el de 202003 contra 202002 son artefactos
    assert m["artefacto"].tolist() == [True, True, False, False]
    # y tiene PSI alto pero nadie la reparó: es drift real, aunque el valor sea grande.
    # capeado solo mira el valor (18,4 está en el tope; 13,6 es artefacto sin estarlo)
    assert m["capeado"].tolist() == [True, False, False, False]


def test_recurrentes_no_se_alertan():
    filas = [(m, "201912", "v", 6.8) for m in (202001, 202002, 202003)] + [(202003, "201912", "w", 0.9)]
    m = rm.marcar_recurrentes(rm.marcar_artefactos(_drift(filas), _reparaciones([])))
    rec = m.set_index(["foto_mes", "variable"])["recurrente"]
    assert not rec[(202001, "v")] and rec[(202002, "v")] and rec[(202003, "v")]
    assert not rec[(202003, "w")]
    a = rm.alertas(pd.DataFrame(columns=["foto_mes", "paso", "segundos"]), _reparaciones([]), m,
                   pd.DataFrame(columns=["foto_mes", "estrategia", "p50"]), pd.DataFrame(), "s", TIEMPO)
    drift = a[a["tipo"] == "drift"].set_index("foto_mes")["mensaje"]
    assert "v" in drift[202001] and 202002 not in drift.index and "w (0.90)" in drift[202003]


# --- alertas -----------------------------------------------------------------

def _mundo_202006():
    """Cinco meses normales y uno con 20 columnas rotas, sus PSI artefacto y el score corrido."""
    meses = [202001, 202002, 202003, 202004, 202005, 202006]
    rotas = [f"c{i}" for i in range(20)]
    drift = _drift([(m, "201912", c, 0.01) for m in meses for c in rotas]
                   + [(202006, "mes_anterior", c, 18.4) for c in rotas])
    reparaciones = _reparaciones([(202006, c) for c in rotas])
    scores = pd.DataFrame({"foto_mes": meses, "estrategia": "s", "p50": [0.012] * 5 + [0.064],
                           "p90": 0.2, "p99": 0.9, "envios": 4500})
    corridas = pd.DataFrame({"foto_mes": meses, "paso": "total", "segundos": 100.0})
    return corridas, reparaciones, drift, scores


def test_calidad_de_datos_no_drift_del_modelo():
    corridas, reparaciones, drift, scores = _mundo_202006()
    marcado = rm.marcar_recurrentes(rm.marcar_artefactos(drift, reparaciones))
    a = rm.alertas(corridas, reparaciones, marcado, scores, pd.DataFrame(), "s", TIEMPO)
    junio = a[a["foto_mes"] == 202006]
    assert junio["tipo"].tolist() == ["calidad_datos"]  # una sola alerta, no tres sueltas
    assert junio["nivel"].iloc[0] == "rojo" and "no drift del modelo" in junio["mensaje"].iloc[0]
    assert rm.semaforo(a, 202006) == "rojo" and rm.semaforo(a, 202005) == "verde"


def test_alertas_de_tiempo_segun_el_limite():
    corridas = pd.DataFrame({"foto_mes": [202001, 202002, 202003], "paso": "total",
                             "segundos": [100.0, 721.0, 901.0]})
    vacia = _drift([])
    a = rm.alertas(corridas, _reparaciones([]), rm.marcar_recurrentes(rm.marcar_artefactos(vacia, _reparaciones([]))),
                   pd.DataFrame(columns=["foto_mes", "estrategia", "p50"]), pd.DataFrame(), "s", TIEMPO)
    assert a[["foto_mes", "nivel"]].values.tolist() == [[202002, "amarillo"], [202003, "rojo"]]
    assert a["etiqueta"].tolist() == ["SIN MARGEN", "SUPERA 15 MIN"]


# --- resultados --------------------------------------------------------------

def _maduras(real_a, real_b, optima=300e6):
    meses = list(range(202001, 202001 + len(real_a)))
    filas = [(m, "a", 4500, r, 0.95, 3000, optima) for m, r in zip(meses, real_a)]
    filas += [(m, "b", 4500, r, 0.95, 3000, optima) for m, r in zip(meses, real_b)]
    return pd.DataFrame(filas, columns=["foto_mes", "estrategia", "envios", "ganancia_real", "auc",
                                        "envios_optimo", "ganancia_optima"])


def test_recomendacion_solo_con_evidencia():
    _, texto = rm.comparar_estrategias(_maduras([200e6] * 4, [150e6] * 4))
    assert texto.startswith("Conviene a")
    # gana 3 de 4 pero por 2 %: no alcanza
    _, texto = rm.comparar_estrategias(_maduras([102e6, 102e6, 102e6, 100e6], [100e6, 100e6, 100e6, 102e6]))
    assert texto.startswith("Sin evidencia suficiente")
    # con 2 meses no se recomienda, gane por lo que gane
    _, texto = rm.comparar_estrategias(_maduras([200e6] * 2, [100e6] * 2))
    assert texto.startswith("Sin evidencia suficiente: hay 2 meses")
    assert "produccion.yaml" in texto  # el reporte informa, no decide


def test_perdida_por_corte_fijo():
    m = _maduras([250e6], [250e6]).assign(envios_optimo=1500)
    p = rm.perdida_corte(m)
    assert p["gap_ganancia"].iloc[0] == 50e6 and p["gap_envios"].iloc[0] == 3000
    assert p["lectura"].iloc[0] == "sobre-envío"
    corridas = pd.DataFrame(columns=["foto_mes", "paso", "segundos"])
    vacia = rm.marcar_recurrentes(rm.marcar_artefactos(_drift([]), _reparaciones([])))
    a = rm.alertas(corridas, _reparaciones([]), vacia, pd.DataFrame(columns=["foto_mes", "estrategia", "p50"]),
                   m, "a", TIEMPO)
    assert a["tipo"].tolist() == ["corte"] and "50,00M" in a["mensaje"].iloc[0]


# --- operación ---------------------------------------------------------------

def test_tendencia_proyecta_cuando_se_llega_al_limite():
    meses = [202001, 202002, 202003, 202004]
    corridas = pd.concat([
        pd.DataFrame({"foto_mes": meses, "paso": "madurar", "segundos": [0.0, 10.0, 20.0, 30.0]}),
        pd.DataFrame({"foto_mes": meses, "paso": "puntuar", "segundos": 80.0}),
        pd.DataFrame({"foto_mes": meses, "paso": "total", "segundos": [80.0, 90.0, 100.0, 110.0]})])
    t = rm.tendencia_pasos(corridas, 300).set_index("paso")
    assert t.loc["total", "pendiente_s_mes"] == pytest.approx(10)
    assert t.loc["total", "meses_hasta_limite"] == pytest.approx(19)  # (300 − 110) / 10
    assert t.loc["madurar", "meses_hasta_limite"] == pytest.approx(19)
    assert np.isinf(t.loc["puntuar", "meses_hasta_limite"])  # no crece
    # con el límite ya superado faltan 0 meses, no un número negativo
    pasado = rm.tendencia_pasos(corridas, 100).set_index("paso")
    assert pasado.loc["total", "meses_hasta_limite"] == 0


# --- el reporte entero -------------------------------------------------------

def test_reporte_completo_marca_el_mes_roto(tmp_path):
    corridas, reparaciones, drift, scores = _mundo_202006()
    drift = drift.assign(nulos_ref=0.0, nulos_actual=np.where(drift["psi"] > 18, 1.0, 0.0))
    maduras = _maduras([250e6, 20e6, 150e6, 160e6], [240e6, 15e6, 150e6, 165e6])
    curvas = pd.DataFrame([(m, e, k, 1e5 * k) for m in range(202001, 202005) for e in "ab"
                           for k in (0, 500, 1000)], columns=["foto_mes", "estrategia", "envios", "ganancia"])
    tablas = {"corridas": corridas, "reparaciones": reparaciones, "drift": drift,
              "scores": pd.concat([scores, scores.assign(estrategia="b")]).replace({"s": "a"}),
              "solapamiento": pd.DataFrame({"foto_mes": [202005, 202006], "estrategia_a": "a",
                                            "estrategia_b": "b", "jaccard_top": [0.93, 0.86]}),
              "maduras": maduras, "curvas": curvas,
              "estrategias": pd.DataFrame({"estrategia": ["a", "b"], "campeona": [True, False]})}
    html = generar_reporte(tablas, tmp_path, TIEMPO).read_text(encoding="utf-8")
    assert "202006: ROJO" in html and "CALIDAD DE DATOS" in html
    assert "campeona: <b>a</b>" in html
    assert "cae 7.0 puntos" in html
    assert "Pérdida por el corte fijo" in html
    assert (tmp_path / "alertas.csv").exists()
    assert "1:40 de 15:00" in html  # el presupuesto llega de produccion.yaml (ADR 0018)
