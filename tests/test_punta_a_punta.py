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
    assert set(maduras["estrategia"]) == {"baseline_6s", "baseline_1s"}
    html = mundo.ruta_reporte("index.html").read_text()
    assert "Resultados con clase" in html and "202003" in html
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
