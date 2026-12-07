"""De punta a punta sobre el mundo sintético: tres meses, reintentos, fallas y archivos rotos."""
import json

import pandas as pd
import pytest

from comun import config
from comun.catalogo import ModeloInvalido
from pipeline.produccion import procesar_mes


def _correr(mundo, *meses):
    return [procesar_mes(m, mundo.al, mundo.cfg, mundo.tmp) for m in meses]


def test_tres_meses(mundo):
    assert [r["estado"] for r in _correr(mundo, 202001, 202002, 202003)] == ["ok"] * 3
    out = pd.read_csv(mundo.ruta_salida(202003))
    assert list(out.columns[:3]) == ["numero_de_cliente", "probabilidad", "enviar"]
    assert len(out) == mundo.filas_entrada(202003) and out["enviar"].sum() == 20
    maduras = pd.read_csv(mundo.ruta_reporte("maduras.csv"))
    assert set(maduras["foto_mes"]) == {202001}            # 202001 madura recién con 202003
    assert set(maduras["estrategia"]) == {"base_9s", "base_1s", "base_9s_prop"}
    html = mundo.ruta_reporte("index.html").read_text(encoding="utf-8")
    assert "Resultados por estrategia" in html and "202003" in html
    curvas = pd.read_csv(mundo.ruta_reporte("curvas.csv"))       # dato nuevo del paso madurar
    assert set(curvas["foto_mes"]) == {202001} and curvas["envios"].iloc[0] == 0
    drift = pd.read_csv(mundo.ruta_reporte("drift.csv"))
    assert {"nulos_ref", "nulos_actual"} <= set(drift.columns)   # para separar el dato roto
    assert json.loads(mundo.al.datos.leer_bytes("ledger/202003.json"))["estado"] == "ok"


def test_resubir_no_cambia_nada(mundo):
    _correr(mundo, 202001, 202002)
    antes = mundo.huellas()
    assert _correr(mundo, 202002)[0]["estado"] == "ya_procesado"
    assert mundo.huellas() == antes


def test_mes_salteado_falla(mundo):
    from pipeline.validar import EntradaInvalida
    with pytest.raises(EntradaInvalida):
        _correr(mundo, 202002)
    assert json.loads(mundo.al.datos.leer_bytes("ledger/202002.json"))["paso"] == "validar_entrada"


def test_falla_sin_salida(mundo):
    mundo.romper_un_byte_del_modelo()
    with pytest.raises(ModeloInvalido):
        _correr(mundo, 202001)
    assert not mundo.al.salidas.existe("output/churn_202001.csv")
    registro = json.loads(mundo.al.datos.leer_bytes("ledger/202001.json"))
    assert registro["estado"] == "fallido" and registro["paso"] == "puntuar"


def test_archivo_roto_termina_ok(mundo):
    mundo.romper_csv(202001, quitar="mcomisiones", cero="mrentabilidad", agregar="columna_nueva")
    assert _correr(mundo, 202001)[0]["estado"] == "ok"
    reparaciones = pd.read_csv(mundo.ruta_reporte("reparaciones.csv"))
    assert set(zip(reparaciones["columna"], reparaciones["tipo"])) == {
        ("mcomisiones", "faltante"), ("mrentabilidad", "toda_cero"), ("columna_nueva", "extra")}


def test_cliente_nuevo_se_puntua(mundo):
    df = mundo.entrada(202001)
    nuevo = df.iloc[[0]].assign(**{config.ID: 999_999})
    mundo.escribir_csv(202001, pd.concat([df, nuevo], ignore_index=True))
    _correr(mundo, 202001)
    out = pd.read_csv(mundo.ruta_salida(202001))
    assert 999_999 in set(out[config.ID]) and len(out) == len(df) + 1


def test_reprocesar_un_mes_del_medio(mundo):
    from pipeline import ledger
    _correr(mundo, 202001, 202002, 202003)
    ledger.liberar(mundo.al.datos, 202002)
    assert _correr(mundo, 202002)[0]["estado"] == "ok"   # alcanza con que 202001 esté ok


def test_reprocesar_del_medio_no_borra_la_clase_madura(mundo):
    """I1: reprocesar 202002 con 202003 ya procesado no puede "desmadurar" 202001."""
    from pipeline import ledger
    _correr(mundo, 202001, 202002, 202003)
    ledger.liberar(mundo.al.datos, 202002)
    _correr(mundo, 202002)
    maduras = pd.read_csv(mundo.ruta_reporte("maduras.csv"))
    assert set(maduras["foto_mes"]) == {202001}


def test_falla_por_interrupcion_marca_fallido(mundo, monkeypatch):
    """I2: un Ctrl-C (KeyboardInterrupt no es Exception) no puede dejar el mes en_curso."""
    import pipeline.produccion as produccion

    def cortar(ctx):
        raise KeyboardInterrupt
    monkeypatch.setattr(produccion, "PASOS", [("features", cortar)])
    with pytest.raises(KeyboardInterrupt):
        _correr(mundo, 202001)
    assert json.loads(mundo.al.datos.leer_bytes("ledger/202001.json"))["estado"] == "fallido"


def test_mes_en_curso_se_informa_como_tal(mundo):
    """I2: un ledger en_curso (job muerto) no se reporta como ya procesado."""
    from pipeline import ledger
    ledger.reclamar(mundo.al.datos, 202001, "input/202001.csv")
    assert _correr(mundo, 202001)[0]["estado"] == "en_curso"


def test_reprocesar_no_cuenta_el_tiempo_desde_la_subida_vieja(mundo):
    """I4: el total de un mes reprocesado mide el job, no el día que pasó desde la subida."""
    import os
    import time
    from pipeline import ledger
    ruta = mundo.raiz / "entrada" / "input" / "202001.csv"
    ayer = time.time() - 86_400
    os.utime(ruta, (ayer, ayer))
    resultado = _correr(mundo, 202001)[0]
    assert resultado["total"] < 300 and resultado["espera"] > 80_000
    ledger.liberar(mundo.al.datos, 202001)


def test_desde_el_evento_la_espera_cuenta_aunque_sea_larga(mundo):
    """Bug 1 de T3: en Cloud Run la espera llegó a 144 s y un umbral fijo (120 s) la descartaba.
    Si el job lo lanzó el workflow (--evento), la espera cuenta siempre."""
    import os
    import time
    ruta = mundo.raiz / "entrada" / "input" / "202001.csv"
    hace_rato = time.time() - 200
    os.utime(ruta, (hace_rato, hace_rato))
    resultado = procesar_mes(202001, mundo.al, mundo.cfg, mundo.tmp, desde_evento=True)
    assert resultado["espera"] >= 200 and resultado["total"] >= resultado["job"] + 200


def test_huellas_del_fe_por_columna(mundo):
    """Cada mes deja el sha256 de cada columna de las features: compara corridas y máquinas."""
    _correr(mundo, 202001)
    huellas = json.loads(mundo.al.datos.leer_bytes("metricas/huellas_fe/foto_mes=202001/equipo-v2.json"))
    assert len(huellas["columnas"]) == 1514 and huellas["fe_version"] == "equipo-v2"
    assert all(len(h) == 64 for h in huellas["columnas"].values())
    # Sin estrategias de Bayesian Ridge no se imputa nada (el mes cuesta lo mismo que antes).
    assert not mundo.al.datos.listar("historia/imputado/")


def test_estrategias_que_solo_cambian_el_corte_puntuan_una_vez(mundo, monkeypatch):
    """base_9s_prop reusa la probabilidad de base_9s (ADR 0025): mismo modelo, otro corte."""
    from pipeline.estrategias import promedio_lgbm
    llamadas, original = [], promedio_lgbm.puntuar
    monkeypatch.setattr(promedio_lgbm, "puntuar",
                        lambda f, a, p: llamadas.append(dict(p)) or original(f, a, p))
    assert _correr(mundo, 202001)[0]["estado"] == "ok"
    assert len(llamadas) == 2                                    # base_9s (= _prop) y base_1s
    scores = {e: pd.read_parquet(mundo.raiz / "datos" / "scores" / "foto_mes=202001" / f"estrategia={e}" / "data.parquet")
              for e in ("base_9s", "base_9s_prop")}
    assert (scores["base_9s"]["probabilidad"] == scores["base_9s_prop"]["probabilidad"]).all()
    assert scores["base_9s"]["enviar"].sum() == 20
    assert scores["base_9s_prop"]["enviar"].sum() == round(0.1 * mundo.filas_entrada(202001))
