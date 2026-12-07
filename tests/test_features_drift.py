"""FE equipo-v2-drift (experimento A de T7): el FE base con percentil por mes y cierres menos la moda."""
import json

import duckdb
import numpy as np
import pandas as pd
import pytest

from comun import config, features
from comun.features_drift import (CIERRE_MODA, PERCENTIL_MES, calcular_features_drift,
                                  historia_drift)
from tests.conftest import crudo_df


@pytest.fixture(scope="module")
def crudo():
    df = crudo_df(desde=201901, hasta=201912, clientes=40)
    # Montos con signo y con ceros, para ver que el percentil respeta los dos.
    rng = np.random.default_rng(config.SEMILLA)
    df["mpayroll"] = rng.normal(0, 1000, len(df)).round(2)
    df.loc[df.index[::7], "mpayroll"] = 0.0
    df.loc[df.index[::11], "mpayroll"] = np.nan
    return df


def _con(df):
    con = duckdb.connect()
    con.register("df", df)
    con.execute("CREATE TABLE t AS SELECT * FROM df")
    return con


def _tratada(df):
    con = _con(df)
    historia_drift(con, "t", "h")
    return con, con.execute("SELECT * FROM h ORDER BY foto_mes, numero_de_cliente").fetchdf()


def test_mismas_columnas_que_el_base(crudo):
    """Las 1.514 columnas del ensamble base, en el mismo orden: solo cambian los valores."""
    con, _ = _tratada(crudo)
    X = calcular_features_drift(con, "h", [201912])
    esperado = json.loads((config.BASE_EQUIPO / "ensamble.json").read_text())["columnas"]
    assert list(X.columns) == esperado
    assert set(X[config.MES]) == {201912}


def test_percentil_conserva_signo_cero_y_nulos(crudo):
    _, h = _tratada(crudo)
    orig = crudo.sort_values([config.MES, config.ID]).reset_index(drop=True)
    v, p = orig["mpayroll"], h["mpayroll"]
    assert (p[v > 0] > 0).all() and (p[v > 0] <= 100).all()
    assert (p[v < 0] < 0).all() and (p[v < 0] >= -100).all()
    assert (p[v == 0] == 0).all() and p[v.isna()].isna().all()
    # Dentro de un mes, el orden de los positivos se conserva y el más grande queda en 100.
    mes = orig[config.MES] == 201906
    pos = mes & (v > 0)
    assert p[pos].max() == 100
    assert (np.argsort(v[pos].to_numpy(), kind="stable") == np.argsort(p[pos].to_numpy(), kind="stable")).all()


def test_percentil_solo_mira_su_mes(crudo):
    """Agregar o sacar otros meses no cambia el valor de un mes: no mira ni adelante ni atrás."""
    _, toda = _tratada(crudo)
    _, solo = _tratada(crudo[crudo[config.MES] == 201906])
    a = toda[toda[config.MES] == 201906].reset_index(drop=True)
    pd.testing.assert_frame_equal(a, solo.reset_index(drop=True))


def test_cierre_menos_la_moda(crudo):
    df = crudo.copy()
    # 201904: el grupo mayoritario cierra en -1 (como en el crudo real). El base lo anulaba.
    abril = df[config.MES] == 201904
    df.loc[abril, "Visa_fultimo_cierre"] = -1.0
    df.loc[df.index[abril][:3], "Visa_fultimo_cierre"] = 6.0
    _, h = _tratada(df)
    h_abril = h[h[config.MES] == 201904]["Visa_fultimo_cierre"]
    assert (h_abril == 0).sum() == abril.sum() - 3 and (h_abril == 7).sum() == 3
    assert not h_abril.isna().any()


def test_moda_con_empate_es_determinista():
    """mode() no fija el desempate: acá gana siempre el valor más chico."""
    df = crudo_df(desde=201901, hasta=201901, clientes=4)
    df["Visa_fultimo_cierre"] = [5.0, 5.0, 2.0, 2.0][:len(df)]
    _, h = _tratada(df)
    assert sorted(h["Visa_fultimo_cierre"].tolist()) == sorted((df["Visa_fultimo_cierre"] - 2).tolist())


def test_el_resto_es_el_fe_base(crudo):
    """Las columnas que no se tratan dan lo mismo que el FE base (ceteris paribus)."""
    con, _ = _tratada(crudo)
    X = calcular_features_drift(con, "h", [201912])
    B = features.calcular_features(_con(crudo), "t", [201912])
    tratadas = set(PERCENTIL_MES) | set(CIERRE_MODA)
    # Las de negocio usan montos tratados (mpayroll entra en c_payrroll y compañía): se excluyen.
    intactas = [c for c in B.columns if not any(c == t or c.startswith(f"{t}_") for t in tratadas)
                and not c.startswith(features.BUSINESS_COLUMNS)]
    assert len(intactas) > 1000
    pd.testing.assert_frame_equal(X[intactas], B[intactas])
