"""Producción con una estrategia de otro FE, Bayesian Ridge (ADR 0023)."""
import json

import duckdb
import pandas as pd
import pytest

from comun import config, features_br
from comun.catalogo import ModeloInvalido
from pipeline import operar
from pipeline.config_produccion import Estrategia
from pipeline.produccion import procesar_mes


def _correr(mundo, *meses):
    return [procesar_mes(m, mundo.al, mundo.cfg, mundo.tmp) for m in meses]


def _meses_imputados(mundo) -> list[int]:
    return mundo.meses_en("historia/imputado/")


def test_tres_estrategias_dos_fe(mundo_br):
    assert [r["estado"] for r in _correr(mundo_br, 202001, 202002)] == ["ok", "ok"]
    assert mundo_br.meses_en("scores/foto_mes=202002/estrategia=br_9s/") == [202002]
    br = pd.read_parquet(mundo_br.raiz / "datos" / "scores" / "foto_mes=202002" / "estrategia=br_9s" / "data.parquet")
    assert len(br) == mundo_br.filas_entrada(202002) and br["enviar"].sum() == 20
    # Una huella por FE, cada una con sus columnas.
    for fe_version, n in (("equipo-v2", 1514), ("bayesian-ridge-v4", 3026)):
        h = json.loads(mundo_br.al.datos.leer_bytes(f"metricas/huellas_fe/foto_mes=202002/{fe_version}.json"))
        assert h["fe_version"] == fe_version and len(h["columnas"]) == n
    # La historia imputada quedó guardada, de 201901 al último mes, en una sola carpeta
    # (la del imputador).
    assert _meses_imputados(mundo_br) == [*range(201901, 201913), 202001, 202002]
    assert len({r.split("/")[2] for r in mundo_br.al.datos.listar("historia/imputado/")}) == 1


def test_cada_mes_imputa_solo_el_nuevo(mundo_br, monkeypatch):
    _correr(mundo_br, 202001)
    llamados = []
    original = features_br.imputar_mes
    monkeypatch.setattr(features_br, "imputar_mes", lambda con, t, mes, art: llamados.append(mes) or original(con, t, mes, art))
    _correr(mundo_br, 202002)
    assert llamados == [202002]


def test_historia_guardada_igual_a_recalculada(mundo_br):
    """Imputar cada mes una vez y guardarlo da las mismas features que imputar todo de nuevo."""
    _correr(mundo_br, 202001, 202002)
    huellas = json.loads(mundo_br.al.datos.leer_bytes("metricas/huellas_fe/foto_mes=202002/bayesian-ridge-v4.json"))
    art = features_br.cargar_imputador(config.BR_EQUIPO / features_br.ARCHIVO_IMPUTADOR)
    rutas = [mundo_br.al.datos.bajar(f"historia/reparado/foto_mes={m}/data.parquet", mundo_br.raiz / "r" / f"{m}.parquet")
             for m in [*range(201901, 201913), 202001, 202002]]
    con = duckdb.connect()
    lista = ", ".join(f"'{r.as_posix()}'" for r in rutas)
    con.execute(f"CREATE VIEW h AS SELECT * FROM read_parquet([{lista}], union_by_name=true)")
    imputado = pd.concat([features_br.imputar_mes(con, "h", m, art) for m in [*range(201901, 201913), 202001, 202002]])
    con.register("i", imputado)
    con.execute("CREATE TABLE imp AS SELECT * FROM i")
    from comun.features import huellas_columnas
    assert huellas_columnas(features_br.calcular_features_br(con, "imp", [202002])) == huellas["columnas"]


def test_reset_borra_lo_imputado_de_2020(mundo_br):
    _correr(mundo_br, 202001)
    operar.reset(mundo_br.al)
    assert _meses_imputados(mundo_br) == list(range(201901, 201913))  # 2019 se conserva


def test_imputador_cambiado_no_se_usa(mundo_br):
    rel = next(r for r in mundo_br.al.modelos.listar("catalogo/br_lgbm/") if r.endswith(".joblib"))
    datos = bytearray(mundo_br.al.modelos.leer_bytes(rel))
    datos[-2] ^= 1
    mundo_br.al.modelos.escribir_bytes(rel, bytes(datos))
    with pytest.raises(ModeloInvalido, match="imputador.joblib"):
        _correr(mundo_br, 202001)
    assert json.loads(mundo_br.al.datos.leer_bytes("ledger/202001.json"))["paso"] == "imputar"


def test_estrategia_que_mezcla_fe_falla(mundo_br):
    corte = {"tipo": "top_n", "n": 20}
    mundo_br.cfg.estrategias["mezcla"] = Estrategia("mezcla", "promedio_lgbm", ["base_lgbm@v1", "br_lgbm@v1"], corte, {})
    with pytest.raises(ValueError, match="mezcla modelos de FE distintos"):
        _correr(mundo_br, 202001)


def test_retroactivo_tambien_puntua_bayesian_ridge(mundo_br):
    """El retroactivo de 201911 (ADR 0022) pasa por `imputar` cuando hay una estrategia de BR (ADR 0023)."""
    from pipeline.produccion import puntuar_retroactivo
    puntuar_retroactivo(201911, mundo_br.al, mundo_br.cfg, mundo_br.tmp)
    assert mundo_br.meses_en("scores/foto_mes=201911/estrategia=br_9s/") == [201911]
    assert _meses_imputados(mundo_br) == list(range(201901, 201912))
