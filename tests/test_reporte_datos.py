"""Tablas que el reporte calcula leyendo lo que el pipeline ya guardó."""
import numpy as np
import pandas as pd
import pytest

from comun import config
from comun.features import BUSINESS_COLUMNS, BUSINESS_INPUTS, CORRECTION_COLUMNS
from pipeline import reporte_datos as rd
from pipeline import reporte_metricas as rm


def _reparaciones(filas):
    return pd.DataFrame(filas, columns=["foto_mes", "columna", "tipo", "regla"])


def _info(**cambios):
    return {"importancia": {}, "nulo_como_cero": {}, "estimadas": [], "rellenos": {}} | cambios


def test_auc_de_baja2_no_premia_a_las_baja1():
    scores = pd.DataFrame({"foto_mes": 202001, "estrategia": "a", "numero_de_cliente": [1, 2, 3, 4],
                           "probabilidad": [0.9, 0.8, 0.2, 0.1], "enviar": 0})
    clase = pd.DataFrame({"foto_mes": 202001, "numero_de_cliente": [4, 3, 2, 1],
                          "clase_ternaria": ["CONTINUA", "CONTINUA", "BAJA_2", "BAJA_1"]})
    t = rd.auc_baja2(scores, clase)
    assert t["auc_baja2"].tolist() == [pytest.approx(2 / 3)]  # la BAJA_1 quedó arriba de la BAJA_2
    sin_madurar = clase.assign(clase_ternaria=[None, "CONTINUA", "BAJA_2", "BAJA_1"])
    assert rd.auc_baja2(scores, sin_madurar).empty


def test_una_tabla_que_falla_no_frena_el_mes():
    maduras = pd.DataFrame({"foto_mes": [202001], "estrategia": ["a"], "auc": [0.9]})
    scores = pd.DataFrame({"foto_mes": [202001], "estrategia": ["a"]})
    vacia = pd.DataFrame(columns=["foto_mes", "columna", "tipo", "detalle", "regla"])
    t = rd.tablas_del_reporte(None, None, 202001, None, scores, maduras, vacia)  # sin almacenes: no puede leer nada
    pd.testing.assert_frame_equal(t["maduras"], maduras)
    assert "AUC de BAJA+2" in t["no_disponible"]["tabla"].tolist()


# --- modelos -----------------------------------------------------------------

def test_origen_de_una_feature():
    assert rd.origen("mpayroll") == (("mpayroll",), "")
    assert rd.origen("ctrx_quarter_hist_media") == (("ctrx_quarter",), "hist_media")
    assert rd.origen("mpayroll_lag_1_missing") == (("mpayroll",), "lag_1")
    assert rd.origen("balance_net_delta_2") == (("mpasivos_margen", "mactivos_margen"), "delta_2")


def test_las_variables_de_negocio_son_las_del_fe():
    assert set(rd.NEGOCIO) == set(BUSINESS_COLUMNS)
    assert {c for cols in rd.NEGOCIO.values() for c in cols} == set(BUSINESS_INPUTS)


def test_leer_arboles_dice_quien_lee_el_nulo_como_cero(tmp_path):
    """Contra un LightGBM de verdad: la columna sin nulos al entrenar lee un nulo como 0; la otra, no."""
    import lightgbm as lgb
    rng = np.random.default_rng(config.SEMILLA)
    X = pd.DataFrame({"sin_nulos": rng.normal(size=600), "con_nulos": rng.normal(size=600)})
    y = (X["sin_nulos"] + X["con_nulos"] > 0).astype(int)
    X.loc[:200, "con_nulos"] = np.nan
    modelo = lgb.train({"objective": "binary", "verbose": -1, "min_data_in_leaf": 5}, lgb.Dataset(X, y), 5)
    modelo.save_model(str(tmp_path / "m.txt"))
    with open(tmp_path / "m.txt", encoding="utf-8") as f:
        gain, cero = rd.leer_arboles(f)
    assert cero == {"sin_nulos": True, "con_nulos": False}
    real = dict(zip(modelo.feature_name(), modelo.feature_importance("gain")))
    assert gain == {k: pytest.approx(v, rel=1e-4) for k, v in real.items()}
    nulo, en_cero = X.assign(sin_nulos=np.nan), X.assign(sin_nulos=0.0)
    np.testing.assert_array_equal(modelo.predict(nulo), modelo.predict(en_cero))


# --- tratamiento y arrastre ----------------------------------------------------

def test_cada_estrategia_muestra_su_tratamiento():
    rep = _reparaciones([(202002, "a", "toda_cero", "a_nulo"), (202002, "b", "toda_cero", "a_nulo"),
                         (202002, "c", "faltante", "a_nulo"), (202002, "z", "extra", "descartar")])
    infos = {"base": _info(nulo_como_cero={"a": 1.0, "b": 0.0}),
             "imputa": _info(estimadas=["a", "c"], rellenos={"b": 0.0}, nulo_como_cero={"a": 1.0}),
             "mezcla": _info(nulo_como_cero={"a": 0.5})}
    t = rd.tratamiento(rep, infos, {202002: 100})
    que = t.pivot(index="columna", columns="estrategia", values="tratamiento")
    assert que["base"].to_dict() == {"a": "nulo_como_cero", "b": "nulo", "c": "sin_uso", "z": "descartada"}
    assert que["imputa"].to_dict() == {"a": "estimada", "b": "relleno_fijo", "c": "estimada", "z": "descartada"}
    assert que.loc["a", "mezcla"] == "nulo_mixto" and (t["filas_afectadas"] == 100).all()
    assert set(t["tratamiento"]) == set(rm.TRATAMIENTOS)  # todos se explican
    psi = pd.DataFrame({"foto_mes": [202002], "estrategia": ["base"], "psi_mes_anterior": [0.4]})
    r = rm.resumen_tratamiento(t, psi).set_index("estrategia")
    assert len(r.loc["base", "que_hizo"]) == 4 and r.loc["base", "psi_mes_anterior"] == 0.4


def test_arrastre_de_un_mes_roto():
    rep = _reparaciones([(202002, "mpayroll", "toda_cero", "a_nulo"), (202002, "z", "extra", "descartar")])
    usa = {"mpayroll": 0.4, "mpayroll_lag_1": 0.2, "m_payroll_delta_2": 0.1, "mpayroll_hist_max": 0.05, "otra_lag_1": 0.25}
    t = rd.contagio(rep, {"s": _info(importancia=usa)}, [202002, 202003, 202004, 202005]).set_index("foto_mes")
    assert 202002 not in t.index  # el mes roto no se contagia a sí mismo
    assert t["features"].to_dict() == {202003: 2, 202004: 2, 202005: 1}  # lag_1 + hist; delta_2 + hist; solo hist
    assert t["recientes"].to_dict() == {202003: 1, 202004: 1, 202005: 0}
    assert t.loc[202003, "importancia"] == pytest.approx(0.25) and t.loc[202003, "columnas_rotas"] == 1


# --- salud del archivo -----------------------------------------------------------

def test_deteccion_de_saltos():
    n = 1000
    antes = pd.DataFrame({"normal": np.arange(1, n + 1.0), "fija": np.arange(n), "ceros": np.arange(1, n + 1.0),
                          "escala": np.arange(1, n + 1.0), "Visa_fultimo_cierre": 1.0 + np.arange(n) % 2,
                          "rota": np.arange(n), "vacia": np.nan})
    ahora = antes.assign(fija=7, ceros=np.where(np.arange(n) < 400, 0, antes["ceros"]), escala=antes["escala"] * 100,
                         Visa_fultimo_cierre=antes["Visa_fultimo_cierre"] * 100, rota=0, vacia=1.0)
    s = rd.saltos(rd.perfil(antes), rd.perfil(ahora), {"rota"})
    assert dict(zip(s["columna"], s["tipo_rotura"])) == {"fija": "constante", "ceros": "salto_ceros",
                                                         "escala": "cambio_escala"}
    assert s.set_index("columna").loc["ceros", "valor"] == pytest.approx(0.4)
    assert s.set_index("columna").loc["escala", "valor"] == pytest.approx(100)
    assert rd.saltos(rd.perfil(antes), rd.perfil(antes), set()).empty


def test_salud_del_archivo_es_un_semaforo():
    archivo = pd.DataFrame([{"foto_mes": 202006, "filas": 1100, "clientes": 1099, "duplicados": 1, "columnas": 5,
                             "filas_mes_anterior": 1000, "clientes_nuevos": 10, "clientes_que_no_estan": 10}])
    rep = _reparaciones([(202006, f"c{i}", "toda_cero", "a_nulo") for i in range(12)]).assign(detalle="")
    saltos = pd.DataFrame([("x", "salto_ceros", "suba de ceros", 0.5, 0.3, 202006)],
                          columns=["columna", "tipo_rotura", "metrica", "valor", "umbral", "foto_mes"])
    drift = rm.marcar_artefactos(pd.DataFrame(columns=["foto_mes", "contra", "variable", "psi"]), rep)
    roturas = rm.roturas(rep, drift, saltos)
    assert roturas["tratada"].sum() == 12 and len(roturas) == 13
    s = rm.salud_archivo(archivo, roturas).set_index("chequeo")["nivel"]
    assert s["Clientes contra el mes anterior"] == "amarillo" and s["Clientes nuevos"] == "verde"
    assert s["Clientes repetidos"] == "rojo" and s["Columnas enteras en cero o vacías"] == "rojo"
    assert s["Saltos de ceros o de nulos"] == "amarillo" and s["Cambios de escala"] == "verde"


def test_cuanto_se_movio_el_score():
    rng = np.random.default_rng(config.SEMILLA)
    p = rng.random(2000)
    s = pd.concat([pd.DataFrame({"foto_mes": m, "estrategia": "a", "probabilidad": q})
                   for m, q in ((201912, p), (202001, p), (202002, p ** 4))])
    t = rd.psi_score(s).set_index("foto_mes")
    assert t.loc[202001, "psi_mes_anterior"] == pytest.approx(0) and t.loc[202002, "psi_referencia"] > 0.25
    assert np.isnan(t.loc[201912, "psi_referencia"]) and np.isnan(t.loc[201912, "psi_mes_anterior"])


# --- drift -------------------------------------------------------------------

def test_psi_contra_la_referencia_guardada_es_el_de_drift():
    """La referencia se guarda como bins y proporciones: tiene que dar lo mismo que drift.psi con los datos."""
    from pipeline.drift import _proporciones, psi
    rng = np.random.default_rng(config.SEMILLA)
    x, y = rng.normal(size=3000), rng.normal(0.5, size=3000)
    x[:100], y[:400] = np.nan, np.nan
    bordes = np.unique(np.quantile(x[~np.isnan(x)], np.linspace(0, 1, 11)[1:-1]))
    ref = {"v": {"bordes": bordes.tolist(), "proporciones": _proporciones(x, bordes).tolist(), "nulos": 100 / 3000}}
    t = rd.drift_ajuste(pd.DataFrame({"v": y}), ref).iloc[0]
    assert t["psi"] == pytest.approx(psi(x, y)) and t["nulos_actual"] == pytest.approx(400 / 3000)


def test_la_referencia_saltea_los_meses_que_el_fe_anula(almacenes_tmp):
    """mrentabilidad llegó en cero en 201905 y el FE la anula: ese mes no puede sumarle nulos a la referencia."""
    al = almacenes_tmp
    columnas = [*CORRECTION_COLUMNS]
    for mes in (201904, 201905):
        df = pd.DataFrame({c: np.arange(1.0, 101.0) for c in columnas}).assign(numero_de_cliente=range(100), foto_mes=mes)
        if mes == 201905:
            df["mrentabilidad"] = 0.0
        rd._escribir(al.datos, f"historia/reparado/foto_mes={mes}/data.parquet", df)
    ref = rd.referencia_ajuste(al, [201904, 201905])
    assert ref["mrentabilidad"]["nulos"] == 0 and len(ref["mrentabilidad"]["bordes"]) == 9
    assert max(ref["mactivos_margen"]["bordes"]) < 0  # con el signo que ve el modelo


def test_la_importancia_se_suma_por_columna_de_origen():
    info = _info(importancia={"a": 0.3, "a_lag_1": 0.2, "balance_net": 0.5})
    t = rd.importancia({"s": info}).set_index("variable")["importancia"]
    assert t.to_dict() == {"a": pytest.approx(0.5), "mpasivos_margen": 0.25, "mactivos_margen": 0.25}


# --- esperado contra real --------------------------------------------------------

def test_esperado_contra_real():
    scores = pd.DataFrame({"foto_mes": [202001] * 3 + [202002] * 3, "estrategia": "a", "numero_de_cliente": [1, 2, 3] * 2,
                           "probabilidad": [0.5, 0.25, 0.25] * 2, "enviar": [1, 1, 0] * 2})
    clase = pd.DataFrame({"foto_mes": [202001] * 3 + [202002] * 3, "numero_de_cliente": [1, 2, 3] * 2,
                          "clase_ternaria": ["BAJA_2", "BAJA_1", "CONTINUA", None, None, "BAJA_1"]})
    t = rd.esperado_y_real(scores, clase).set_index("foto_mes")
    f = t.loc[202001]
    assert f["bajas_esperadas"] == 1.0 and f["bajas_esperadas_enviados"] == 0.75
    assert f["ganancia_esperada"] == pytest.approx(0.75 * 1_072_500 - 1.25 * 27_500)
    assert f["bajas_reales"] == 2 and f["desvio_bajas"] == pytest.approx(-0.5)  # las dos bajas, no solo BAJA_2
    assert f["bajas_2_enviados"] == 1 and f["ganancia_real"] == 1_072_500 - 27_500
    assert np.isnan(t.loc[202002, "bajas_reales"]) and t.loc[202002, "ganancia_esperada"] == f["ganancia_esperada"]


# --- comparación con la campeona ---------------------------------------------------

def _campania(n=2000, meses=(201912, 202001, 202002), retadoras=("b", "c")):
    """Campeona `a` y retadoras que eligen distinto; la clase se conoce en todos los meses."""
    rng = np.random.default_rng(config.SEMILLA)
    scores, clases = [], []
    for mes in meses:
        clase = rng.choice(["BAJA_2", "CONTINUA"], size=n, p=[0.05, 0.95])
        clases.append(pd.DataFrame({"foto_mes": mes, "numero_de_cliente": np.arange(n), "clase_ternaria": clase}))
        for e in ("a", *retadoras):
            scores.append(pd.DataFrame({"foto_mes": mes, "estrategia": e, "numero_de_cliente": np.arange(n),
                                        "probabilidad": 0.1, "enviar": (rng.random(n) < 0.2).astype(int)}))
    return pd.concat(scores, ignore_index=True), pd.concat(clases, ignore_index=True)


def test_bootstrap_pareado():
    scores, clase = _campania()
    t = rd.comparar_con_campeona(scores, clase, "a")
    pd.testing.assert_frame_equal(t, rd.comparar_con_campeona(scores, clase, "a"))  # reproducible con la semilla
    assert set(t["foto_mes"]) == {0, 202001, 202002} and set(t["retadora"]) == {"b", "c"}  # sin los retroactivos
    df = scores.merge(clase)
    df["ganancia"] = df["enviar"] * np.where(df["clase_ternaria"] == "BAJA_2", 1_072_500, -27_500)
    g = df[df["foto_mes"] >= 202001].groupby("estrategia")["ganancia"].sum()
    acumulado = t[t["foto_mes"] == 0].set_index("retadora")
    assert acumulado.loc["b", "diferencia"] == pytest.approx(g["b"] - g["a"]) and acumulado.loc["b", "meses"] == 2
    assert (t["ic_bajo"] <= t["diferencia"]).all() and (t["diferencia"] <= t["ic_alto"]).all()
    # agregar un mes no cambia el intervalo de los otros
    solo = rd.comparar_con_campeona(scores[scores["foto_mes"] < 202002], clase, "a")
    pd.testing.assert_frame_equal(solo[solo["foto_mes"] == 202001].reset_index(drop=True),
                                  t[t["foto_mes"] == 202001].reset_index(drop=True))


def test_bootstrap_da_lo_mismo_que_sortear_fila_por_fila():
    scores, clase = _campania(meses=(202001,), retadoras=("b",))
    t = rd.comparar_con_campeona(scores, clase, "a", b=4000).iloc[0]
    df = scores.pivot(index="numero_de_cliente", columns="estrategia", values="enviar").join(
        clase.set_index("numero_de_cliente")["clase_ternaria"])
    valor = ((df["b"] - df["a"]) * np.where(df["clase_ternaria"] == "BAJA_2", 1_072_500, -27_500)).to_numpy()
    rng = np.random.default_rng(config.SEMILLA)
    directo = valor[rng.integers(0, len(valor), size=(4000, len(valor)))].sum(axis=1)
    ancho = t["ic_alto"] - t["ic_bajo"]
    assert np.quantile(directo, [0.025, 0.975]) == pytest.approx([t["ic_bajo"], t["ic_alto"]], abs=0.08 * ancho)


def test_una_retadora_igual_a_la_campeona_no_se_distingue():
    scores, clase = _campania(meses=(202001, 202002, 202003), retadoras=())
    t = rd.comparar_con_campeona(pd.concat([scores, scores.assign(estrategia="b")]), clase, "a")
    assert (t[["diferencia", "ic_bajo", "ic_alto"]] == 0).all().all() and (t["jaccard"] == 1).all()
    assert rm.leer_comparacion(t)["lectura"].tolist() == ["no se distinguen"]
    assert rd.comparar_con_campeona(scores, clase, "a").empty  # una sola estrategia: nada que comparar


# --- corridas, perfil y el reporte entero ------------------------------------------

def test_perfil_de_los_enviados():
    reparado = pd.DataFrame({"numero_de_cliente": range(5), "cproductos": [1, 1, 1, 9, 9], "mcuentas_saldo": np.nan})
    scores = pd.DataFrame({"estrategia": "a", "numero_de_cliente": range(5), "enviar": [1, 1, 0, 0, 0]})
    t = rd.perfil_enviados(reparado, scores).set_index("variable")
    assert t.loc["cproductos", ["enviados", "resto"]].tolist() == [1, 9]
    assert np.isnan(t.loc["mcuentas_saldo", "enviados"])  # llegó rota: no se inventa un valor


def test_el_reporte_con_dos_fe_y_meses_rotos(mundo_br):
    """De punta a punta: todas las tablas salen, cada FE muestra su tratamiento y los fallidos se ven."""
    from pipeline import ledger
    from pipeline.produccion import procesar_mes
    m = mundo_br
    procesar_mes(202001, m.al, m.cfg, m.tmp)
    previo = pd.read_parquet(m.raiz / "datos" / "historia" / "reparado" / "foto_mes=202001" / "data.parquet",
                             partitioning=None)
    rota = next(c for c in ("mpayroll", "mcuentas_saldo", "cproductos") if (previo[c] != 0).any())
    m.escribir_csv(202002, m.entrada(202002).assign(**{rota: 0}))
    procesar_mes(202002, m.al, m.cfg, m.tmp)
    assert pd.read_csv(m.ruta_reporte("nueva/no_disponible.csv")).empty
    t = pd.read_csv(m.ruta_reporte("nueva/tratamiento.csv"))
    t = t[t["columna"] == rota].set_index("estrategia")["tratamiento"]
    assert t["br_9s"] == "estimada" and t["base_9s"] in ("nulo", "nulo_como_cero", "nulo_mixto", "sin_uso")
    corridas = pd.read_csv(m.ruta_reporte("nueva/detalle_corridas.csv")).set_index("foto_mes")
    assert corridas["estado"].to_dict() == {202001: "ok", 202002: "ok"} and (corridas["corridas_ok"] == 1).all()
    archivo = pd.read_csv(m.ruta_reporte("nueva/archivo.csv"))
    assert archivo["foto_mes"].tolist() == [202001, 202002] and archivo["huella_entrada"].nunique() == 2

    # 202003 falla (cliente repetido): se ve al volver a armar el reporte
    malo = m.entrada(202003)
    m.escribir_csv(202003, pd.concat([malo, malo.head(1)]))
    with pytest.raises(Exception):
        procesar_mes(202003, m.al, m.cfg, m.tmp)
    ledger.liberar(m.al.datos, 202002)
    procesar_mes(202002, m.al, m.cfg, m.tmp)
    corridas = pd.read_csv(m.ruta_reporte("nueva/detalle_corridas.csv")).set_index("foto_mes")
    assert corridas.loc[202003, "estado"] == "fallido" and "validar_entrada" in corridas.loc[202003, "detalle"]
    assert corridas.loc[202002, "corridas_ok"] == 2
    html = m.ruta_reporte("nueva/index.html").read_text(encoding="utf-8")
    assert "FALLÓ" in html and "REPROCESADO" in html and "&lt;b&gt;" not in html
    # la versión actual se arma al lado, con los mismos datos, hasta que el equipo elija (ADR 0027)
    assert "Pipeline churn" in m.ruta_reporte("index.html").read_text(encoding="utf-8")
