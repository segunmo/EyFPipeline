"""FE Bayesian Ridge (ADR 0023): el port aplica el imputador de Pedro sin reajustarlo y da sus columnas."""
import json

import duckdb
import joblib
import numpy as np
import pandas as pd
import pytest

from comun import config
from comun.features_br import (ARCHIVO_IMPUTADOR, calcular_features_br, cargar_imputador,
                               imputar_mes)
from tests.conftest import crudo_df


@pytest.fixture(scope="module")
def art():
    return cargar_imputador(config.BR_EQUIPO / ARCHIVO_IMPUTADOR)


@pytest.fixture(scope="module")
def crudo():
    df = crudo_df(desde=201901, hasta=201912, clientes=30)
    # Un vencimiento con el código inválido del original: tiene que tratarse como faltante.
    df.loc[0, "Visa_Fvencimiento"] = -2914909
    return df


def _con(df):
    con = duckdb.connect()
    con.register("df", df)
    con.execute("CREATE TABLE t AS SELECT * FROM df")
    return con


def _imputar_todo(crudo, art):
    con = _con(crudo)
    return pd.concat([imputar_mes(con, "t", m, art) for m in sorted(crudo[config.MES].unique())],
                     ignore_index=True)


def test_columnas_de_ensamble(crudo, art):
    """Las 3.026 columnas de experimentos/bayesian_ridge/ensamble.json, en el mismo orden."""
    X = calcular_features_br(_con(_imputar_todo(crudo, art)), "t", [201912])
    esperado = json.loads((config.BR_EQUIPO / "ensamble.json").read_text())["columnas"]
    assert list(X.columns) == esperado
    assert set(X[config.MES]) == {201912}


def test_imputar_conserva_observados_y_marca_faltantes(crudo, art):
    mes = 201905
    original = crudo[crudo[config.MES] == mes].sort_values(config.ID).reset_index(drop=True)
    imp = imputar_mes(_con(crudo), "t", mes, art)
    assert imp[config.ID].tolist() == original[config.ID].tolist()
    # mcomisiones tiene nulos (el mundo sintético los pone); en 201905 los ceros también son
    # nulos (ZERO_MONTHS): la marca es 1 exactamente donde el valor corregido era NULL.
    corregido_nulo = original["mcomisiones"].isna() | (original["mcomisiones"] == 0)
    assert (imp["mcomisiones_missing"] == corregido_nulo.astype(int)).all()
    observado = ~corregido_nulo
    assert np.allclose(imp.loc[observado, "mcomisiones"], original.loc[observado, "mcomisiones"])
    predictores = [c for c in original.columns if c not in (config.ID, config.MES)]
    assert not imp[predictores].isna().any().any()                     # no queda ningún nulo
    assert all(f"{c}_missing" in imp.columns for c in predictores)


def test_signo_de_mactivos_margen_una_sola_vez(crudo, art):
    """La historia imputada ya viene corregida: las features no vuelven a dar vuelta el signo."""
    X = calcular_features_br(_con(_imputar_todo(crudo, art)), "t", [201912])
    orig = crudo[crudo[config.MES] == 201912].sort_values(config.ID).reset_index(drop=True)
    assert np.allclose(X["mactivos_margen"], -orig["mactivos_margen"])


def test_vencimiento_invalido_se_imputa(crudo, art):
    imp = imputar_mes(_con(crudo), "t", 201901, art)
    fila = imp[imp[config.ID] == crudo.loc[0, config.ID]].iloc[0]
    assert fila["Visa_Fvencimiento_missing"] == 1
    assert fila["Visa_Fvencimiento"] == art["rellenos_constantes_y_categorias"]["Visa_Fvencimiento"]


def test_imputar_un_mes_solo_es_lo_mismo(crudo, art):
    """El imputador trabaja fila por fila: por eso producción guarda cada mes imputado (ADR 0023)."""
    mes = 201907
    con_toda = imputar_mes(_con(crudo), "t", mes, art)
    solo = imputar_mes(_con(crudo[crudo[config.MES] == mes]), "t", mes, art)
    pd.testing.assert_frame_equal(con_toda, solo)
    pd.testing.assert_frame_equal(con_toda, imputar_mes(_con(crudo), "t", mes, art))  # determinista


def test_rechaza_una_politica_no_portada(art, tmp_path):
    ruta = tmp_path / "otro.joblib"
    joblib.dump(dict(art, inicio_mora_policy="preserve"), ruta)
    with pytest.raises(ValueError, match="política"):
        cargar_imputador(ruta)
