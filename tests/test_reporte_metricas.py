"""Reglas de lectura del reporte: artefactos, recurrentes, alertas, comparación y tendencias."""
import numpy as np
import pandas as pd
import pytest

from pipeline import reporte_metricas as rm
from pipeline.config_produccion import Tiempo
from pipeline.drift import psi
from pipeline.madurar import COLUMNAS
from pipeline.reparar import REGLA_POR_TIPO, REGLAS
from pipeline.reporte import generar_reporte

TIEMPO = Tiempo(limite_s=900, margen_s=720, objetivo_uso_s=600)


def _drift(filas):
    return pd.DataFrame(filas, columns=["foto_mes", "contra", "variable", "psi"])


def _reparaciones(filas):
    return pd.DataFrame([(m, c, "toda_cero", "el mes anterior tenía valores", "a_nulo") for m, c in filas],
                        columns=["foto_mes", "columna", "tipo", "detalle", "regla"])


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
    assert "v" in drift[202001] and 202002 not in drift.index and "w (PSI 0,90)" in drift[202003]


def test_drift_se_ordena_por_lo_que_pesa_y_saca_las_fechas():
    filas = [(202001, "201912", "vieja", 5.0)] + [(202001, "mes_anterior", v, p) for v, p in
                                                  (("pesa", 0.5), ("casi_nada", 9.0), ("Visa_fultimo_cierre", 6.8))]
    ajuste = _drift([(202001, "ajuste", "pesa", 0.4)])
    importancia = pd.DataFrame({"estrategia": "s", "variable": ["pesa", "casi_nada"], "importancia": [0.10, 0.001]})
    d = rm.preparar_drift(_drift(filas), ajuste, importancia, "s")
    assert set(d["contra"]) == {"mes_anterior", "ajuste"}  # la de los meses de ajuste reemplaza a 201912
    assert set(d["variable"]) == {"pesa", "casi_nada"}
    assert d.sort_values("prioridad")["variable"].iloc[-1] == "pesa"
    m = rm.marcar_parciales(rm.marcar_recurrentes(rm.marcar_artefactos(d, _reparaciones([]))), _reparaciones([]))
    a = rm.alertas(pd.DataFrame(columns=["foto_mes", "paso", "segundos"]), _reparaciones([]), m,
                   pd.DataFrame(columns=["foto_mes", "estrategia", "p50"]), pd.DataFrame(), "s", TIEMPO)
    assert len(a) == 1 and "pesa (PSI 0,50, peso 10,0%)" in a["mensaje"].iloc[0] and "casi_nada" not in a["mensaje"].iloc[0]


def test_una_variable_de_la_familia_rota_no_es_drift_real():
    rotas = _reparaciones([(202006, c) for c in ("catm_trx", "ccajas_consultas", "ccheques_emitidos")])
    d = _drift([(202006, "mes_anterior", "ctrx_quarter", 0.87), (202006, "mes_anterior", "cliente_edad", 0.9),
                (202006, "mes_anterior", "catm_trx", 18.4), (202005, "mes_anterior", "ctrx_quarter", 0.5),
                # ya venía alta contra el ajuste y este mes no saltó: no es una rotura de este archivo
                (202006, "ajuste", "chomebanking_transacciones", 1.1),
                (202006, "mes_anterior", "chomebanking_transacciones", 0.01)])
    m = rm.marcar_parciales(rm.marcar_recurrentes(rm.marcar_artefactos(d, rotas)), rotas)
    assert m["rotura_parcial"].tolist() == [True] + [False] * 5
    a = rm.alertas(pd.DataFrame(columns=["foto_mes", "paso", "segundos"]), rotas, m,
                   pd.DataFrame(columns=["foto_mes", "estrategia", "p50"]), pd.DataFrame(), "s", TIEMPO)
    junio = a[a["foto_mes"] == 202006].set_index("tipo")["mensaje"]
    assert "ctrx_quarter" in junio["rotura_parcial"] and "ctrx_quarter" not in junio["drift"]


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
    filas = [(m, "a", 4500, r, 0.95, 3000, optima, 150_000, 900, 450) for m, r in zip(meses, real_a)]
    filas += [(m, "b", 4500, r, 0.95, 3000, optima, 150_000, 900, 450) for m, r in zip(meses, real_b)]
    return pd.DataFrame(filas, columns=COLUMNAS)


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


def test_comparar_usa_solo_los_meses_en_comun():
    """Una estrategia que arranca más tarde, con otra cantidad de envíos, no queda peor por sumar menos meses."""
    m = _maduras([100e6] * 4, [90e6] * 4)
    tarde = _maduras([150e6] * 4, [0] * 4).query("estrategia == 'a' and foto_mes >= 202003").assign(
        estrategia="c", envios=2000, aciertos=500)
    m = pd.concat([m, tarde], ignore_index=True)
    assert rm.meses_comunes(m) == [202003, 202004]
    t, texto = rm.comparar_estrategias(m)
    assert t["estrategia"].tolist() == ["c", "a", "b"] and t["meses"].tolist() == [2, 2, 2]
    c = t.iloc[0]
    assert c["envios"] == 4000 and c["precision"] == pytest.approx(0.25)
    assert c["ganancia_por_envio"] == pytest.approx(300e6 / 4000)
    assert texto.startswith("Sin evidencia suficiente: hay 2 meses")
    # sin ningún mes en común no se compara nada
    t, texto = rm.comparar_estrategias(m[(m["estrategia"] == "a") & (m["foto_mes"] < 202003) | (m["estrategia"] == "c")])
    assert t.empty and "no se pueden comparar" in texto


def test_la_frase_separa_el_mano_a_mano_de_ser_la_mejor_de_todas():
    """Con 3 estrategias, los meses contra la segunda no son los meses en que la líder es la mejor."""
    m = _maduras([100e6, 100e6, 100e6, 100e6], [90e6, 90e6, 100e6, 105e6])
    c = _maduras([110e6, 0, 0, 0], [0] * 4).query("estrategia == 'a'").assign(estrategia="c")
    _, texto = rm.comparar_estrategias(pd.concat([m, c], ignore_index=True))
    assert "contra b: gana 2, pierde 1 y empata 1." in texto
    assert "Entre las 3 estrategias, es la mejor en 1 de 4 meses." in texto
    _, texto = rm.comparar_estrategias(m)
    assert "Entre las" not in texto  # con dos, sería repetir lo mismo


def test_un_empate_no_es_un_mes_ganado():
    t, _ = rm.comparar_estrategias(_maduras([100e6, 100e6], [100e6, 90e6]))
    assert t.set_index("estrategia")["meses_ganados"].to_dict() == {"a": 1, "b": 0}


def test_ganancia_relativa():
    """Un mes con pocas BAJA_2 no es una falla: se mide contra lo que se podía ganar."""
    m = rm.normalizar(_maduras([300e6], [150e6], optima=300e6).assign(foto_mes=[202001, 201912]))
    assert m["ganancia_oraculo"].tolist() == [900 * 1_072_500] * 2
    assert m["ganancia_relativa_oraculo"].iloc[0] == pytest.approx(300e6 / (900 * 1_072_500))
    assert m["ganancia_relativa_optima"].tolist() == [1.0, 0.5]
    assert m["prevalencia"].iloc[0] == pytest.approx(900 / 150_000)
    assert m["retroactivo"].tolist() == [False, True]
    sin_bajas = rm.normalizar(_maduras([0.0], [0.0], optima=0.0).assign(bajas_2=0))
    assert sin_bajas["ganancia_relativa_oraculo"].isna().all() and sin_bajas["ganancia_relativa_optima"].isna().all()


def test_el_acumulado_no_suma_los_retroactivos(tmp_path):
    corridas, reparaciones, drift, scores = _mundo_202006()
    maduras = pd.concat([_maduras([100e6], [90e6]).assign(foto_mes=201912), _maduras([10e6, 20e6], [5e6, 5e6])],
                        ignore_index=True)
    previo = scores.head(1).assign(foto_mes=201912)
    tablas = {"corridas": corridas, "reparaciones": reparaciones, "drift": drift, "maduras": maduras,
              "scores": pd.concat([previo, scores]).replace({"s": "a"}),
              "solapamiento": pd.DataFrame(columns=["foto_mes", "estrategia_a", "estrategia_b", "jaccard_top"])}
    html = generar_reporte(tablas, tmp_path, TIEMPO).read_text(encoding="utf-8")
    assert "<div class='kpi-valor'>30,00M</div>" in html and "130,00M" not in html
    assert "<b>Producción</b>" in html and "<b>Retroactivos</b>" in html and "<b>100,00M</b>" in html


def test_metricas_de_campania():
    f = rm.metricas_campania(_maduras([1e6], [1e6])).iloc[0]
    assert f["precision"] == pytest.approx(0.1) and f["captacion"] == pytest.approx(0.5)
    assert f["lift"] == pytest.approx(0.1 / (900 / 150_000))


def test_tabla_meses_dice_cuando_se_mide_cada_uno():
    """La clase de m se conoce al cargar m+2. 201911 se puntuó aparte: no tiene tiempo ni reparaciones."""
    meses = [201911, 202001, 202002]
    scores = pd.DataFrame({"foto_mes": meses, "estrategia": "a", "envios": [4500, 4500, 3000]})
    maduras = _maduras([100e6], [0]).assign(foto_mes=201911)
    t = rm.tabla_meses(pd.Series({202001: 100.0, 202002: 200.0}), scores, maduras, _reparaciones([(202002, "x")]),
                       "a").set_index("foto_mes")
    assert t["medido"].to_dict() == {201911: True, 202001: False, 202002: False}
    assert t["se_mide_con"].to_dict() == {201911: 202001, 202001: 202003, 202002: 202004}
    assert t["cargado"].tolist() == [False, True, True] and t["envios"].tolist() == [4500, 4500, 3000]
    assert np.isnan(t.loc[201911, "rotas"]) and t.loc[202001, "rotas"] == 0 and t.loc[202002, "rotas"] == 1


def _leer_reentreno(m, reparaciones, psi=0.01, desvio=0.1):
    psi_score = pd.DataFrame({"foto_mes": [202004], "estrategia": "a", "psi_referencia": psi})
    esperado = pd.DataFrame({"foto_mes": [202004], "estrategia": "a", "desvio_bajas": desvio, "bajas_esperadas": 1100,
                             "bajas_reales": 1000})
    return rm.lectura_reentreno(rm.senales_reentreno(m, reparaciones, "a", psi_score, esperado))


def test_lectura_de_reentreno():
    nada, m = _reparaciones([]), _maduras([1e6] * 4, [1e6] * 4)
    assert "No hay señal" in _leer_reentreno(m, nada)
    # una señal indirecta sola no alcanza; las dos juntas, sí
    assert "Todavía no: " in _leer_reentreno(m, nada, desvio=0.6)
    assert "Todavía no: " in _leer_reentreno(m, nada, psi=0.4)
    assert "Conviene evaluarlo: 2 de 3" in _leer_reentreno(m, nada, psi=0.4, desvio=-0.6)
    # el AUC solo, sí
    m.loc[(m["foto_mes"] == 202004) & (m["estrategia"] == "a"), "auc"] = 0.90
    assert "Conviene evaluarlo: 1 de 3" in _leer_reentreno(m, nada)
    # si ese mes llegó roto, falla el dato: reentrenar no lo arregla
    rotas = _reparaciones([(202004, f"c{i}") for i in range(20)])
    assert "No hay señal" in _leer_reentreno(m, rotas, psi=0.4, desvio=0.6)
    assert "Todavía no se sabe" in _leer_reentreno(_maduras([1e6], [1e6]), nada)


# --- variables rotas ---------------------------------------------------------

def test_toda_anomalia_tiene_su_explicacion():
    assert set(rm.QUE_LLEGO) == set(REGLA_POR_TIPO)
    assert set(rm.QUE_SE_HIZO) == set(REGLAS)


def test_patrones_agrupa_las_que_fallaron_igual():
    p = rm.patrones_rotas(_reparaciones([(202006, "b"), (202006, "a"), (202002, "x"), (202006, "x")]))
    assert p == [(["x"], {202002: "toda_cero", 202006: "toda_cero"}), (["a", "b"], {202006: "toda_cero"})]


def test_sospechosas_son_las_que_reparar_no_toca():
    filas = [("sigue", 1.0, 1.0), ("sube", 0.05, 0.40), ("normal", 0.05, 0.10), ("reparada", 0.0, 1.0),
             ("siempre", 1.0, 1.0)]
    d = pd.DataFrame([(202003, "mes_anterior", v, 1.0, a, b) for v, a, b in filas]
                     + [(202003, "201912", v, 1.0, 1.0 if v == "siempre" else 0.0, b) for v, _, b in filas],
                     columns=["foto_mes", "contra", "variable", "psi", "nulos_ref", "nulos_actual"])
    rep = _reparaciones([(202003, "reparada")])
    s = rm.sospechosas(rm.marcar_artefactos(d, rep), rep)
    assert s["variable"].tolist() == ["sigue", "sube"]
    assert "35 puntos" in s["lectura"].iloc[1]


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
    assert "campeona: <b>a</b>" in html and "Qué hacer:" in html
    assert "se mide al cargar 202008" in html    # 202006 todavía no tiene clase
    assert "&lt;b&gt;" not in html and "&lt;span" not in html  # ninguna celda de HTML sale escapada
    assert "20 variables" in html                # las 20 rotas iguales comparten una fila
    assert "cae 7.0 puntos" in html
    assert "Pérdida por el corte" in html
    assert (tmp_path / "alertas.csv").exists()
    assert "1:40 de 15:00" in html  # el presupuesto llega de produccion.yaml (ADR 0018)


def test_toda_alerta_dice_que_hacer():
    corridas, reparaciones, drift, scores = _mundo_202006()
    corridas = corridas.assign(segundos=1000.0)
    a = rm.alertas(corridas, reparaciones, rm.marcar_recurrentes(rm.marcar_artefactos(drift, reparaciones)),
                   scores.replace({"s": "a"}), _maduras([1e6], [1e6]), "a", TIEMPO)
    assert {"tiempo", "calidad_datos", "corte"} <= set(a["tipo"]) and a["accion"].notna().all()
