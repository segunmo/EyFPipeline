"""Tests del FE del equipo portado a comun/features.py.

Correr: .venv/bin/python -m pytest tests/test_features.py -q
El test de paridad (marca `datos`) lee el crudo .gz entero (~3 min) y se saltea si falta data/.
"""
import time

import duckdb
import numpy as np
import pandas as pd
import pytest

from comun import config
from comun.datos import leer_meses
from comun.features import CORRECTION_COLUMNS, calcular_features, opciones_csv

CRUDO = config.DATA / "competencia_02_crudo.csv.gz"


def _historia(filas):
    """Tabla DuckDB con claves + todas las columnas de corrección (1.0 salvo lo que diga `filas`)."""
    df = pd.DataFrame(filas)
    for c in CORRECTION_COLUMNS:
        if c not in df:
            df[c] = 1.0
    df = df[["numero_de_cliente", "foto_mes", *[c for c in df if c not in ("numero_de_cliente", "foto_mes")]]]
    con = duckdb.connect()
    con.register("df", df)
    con.execute("CREATE TABLE historia AS SELECT * FROM df")
    return con


def _fila(r, cliente, mes):
    return r[(r.numero_de_cliente == cliente) & (r.foto_mes == mes)].iloc[0]


def test_lags_por_mes_calendario_y_correcciones():
    # El cliente 2 falta en 201905: su lag_1 de 201906 es NULL y su lag_2 (201904) no.
    con = _historia({
        "numero_de_cliente": [1, 2, 1, 1, 2],
        "foto_mes": [201904, 201904, 201905, 201906, 201906],
        "mrentabilidad": [5.0, 7.0, 0.0, 9.0, 11.0],
        "mactivos_margen": [2.0, 3.0, -4.0, 6.0, 8.0],
        "chomebanking_transacciones": [10.0, 20.0, 30.0, 40.0, 50.0],
    })
    r = calcular_features(con, "historia", [201906])
    assert r[["foto_mes", "numero_de_cliente"]].values.tolist() == [[201906, 1], [201906, 2]]

    c1, c2 = _fila(r, 1, 201906), _fila(r, 2, 201906)
    # Los lags usan los valores ya corregidos de 201905:
    assert pd.isna(c1["mrentabilidad_lag_1"])                # 0 en 201905 → NULL (ZERO_MONTHS)
    assert pd.isna(c1["mrentabilidad_delta_1"])              # el delta propaga NULL
    assert c1["mactivos_margen_lag_1"] == 4.0                # cambio de signo
    assert c1["mactivos_margen"] == -6.0
    assert pd.isna(c1["chomebanking_transacciones_lag_1"])   # 201905–201909 → NULL
    assert pd.isna(c1["chomebanking_transacciones"])
    assert c1["mrentabilidad_delta_2"] == 9.0 - 5.0
    # El cliente 2 no tiene 201905: lag_1 NULL; el lag_2 es 201904 (mes calendario, no "fila previa").
    assert pd.isna(c2["mrentabilidad_lag_1"]) and pd.isna(c2["mrentabilidad_delta_1"])
    assert c2["mrentabilidad_lag_2"] == 7.0
    assert c2["mrentabilidad_delta_2"] == 11.0 - 7.0

    # Orden de columnas del FE: originales y, por predictor, lag_1, delta_1, lag_2, delta_2.
    originales = list(con.execute("SELECT * FROM historia LIMIT 0").df().columns)
    assert list(r.columns[:len(originales)]) == originales
    assert list(r.columns[len(originales):len(originales) + 4]) == [
        "mrentabilidad_lag_1", "mrentabilidad_delta_1", "mrentabilidad_lag_2", "mrentabilidad_delta_2"]


def test_2020_no_se_excluye_y_las_reglas_por_mes_son_de_2019():
    # Cruza de año: el lag_2 de 202001 es 201911, por mes calendario.
    con = _historia({
        "numero_de_cliente": [1, 1, 1, 1],
        "foto_mes": [201911, 201912, 202001, 202005],
        "mrentabilidad": [1.0, 2.0, 3.0, 0.0],
        "mactivos_margen": [1.0, 1.0, 1.0, 5.0],
        "chomebanking_transacciones": [1.0, 1.0, 1.0, 7.0],
    })
    with pytest.raises(ValueError, match="202004"):   # falta m−1 de 202005
        calcular_features(con, "historia", [202005])
    r = calcular_features(con, "historia", [202001])
    assert r["mrentabilidad_lag_2"].tolist() == [1.0]
    con.execute("INSERT INTO historia SELECT * REPLACE (202003 AS foto_mes) FROM historia WHERE foto_mes = 202001")
    con.execute("INSERT INTO historia SELECT * REPLACE (202004 AS foto_mes) FROM historia WHERE foto_mes = 202001")
    r = calcular_features(con, "historia", [202005])
    assert r["mrentabilidad"].tolist() == [0.0]               # 0 en 202005 se conserva
    assert r["mactivos_margen"].tolist() == [-5.0]            # el signo cambia también en 2020
    assert r["chomebanking_transacciones"].tolist() == [7.0]


def test_columnas_de_correccion_obligatorias():
    con = _historia({"numero_de_cliente": [1], "foto_mes": [201904], "mrentabilidad": [1.0]})
    con.execute("ALTER TABLE historia DROP COLUMN mcomisiones")
    with pytest.raises(ValueError, match="mcomisiones"):
        calcular_features(con, "historia", [201904])


@pytest.mark.datos
def test_paridad_con_el_parquet_del_equipo():
    if not CRUDO.exists() or not config.PARQUET_FE.exists():
        pytest.skip("faltan el crudo o el parquet del equipo en data/")
    inicio = time.monotonic()
    con = duckdb.connect()
    con.execute("SET enable_progress_bar = false")
    con.execute(f"CREATE TABLE historia AS SELECT * FROM read_csv('{CRUDO.as_posix()}', {opciones_csv()}) "
                "WHERE foto_mes BETWEEN 201904 AND 201906")
    obtenido = calcular_features(con, "historia", [201906])
    esperado = leer_meses([201906], "ajuste").drop(columns=[config.CLASE])
    print(f"paridad 201906: {time.monotonic() - inicio:.0f} s")

    assert list(obtenido.columns) == list(esperado.columns)
    assert len(obtenido) == len(esperado)
    for clave in (config.MES, config.ID):
        assert obtenido[clave].dtype == esperado[clave].dtype
        assert (obtenido[clave].to_numpy() == esperado[clave].to_numpy()).all()
    distintas = {}
    for c in esperado.columns:
        a = obtenido[c].to_numpy(dtype="float64")
        b = esperado[c].to_numpy(dtype="float64")
        mal = ~((a == b) | (np.isnan(a) & np.isnan(b)))   # igualdad exacta, NaN == NaN
        if mal.any():
            i = np.flatnonzero(mal)[0]
            distintas[c] = (int(mal.sum()), int(obtenido[config.ID].iloc[i]), a[i], b[i])
    assert not distintas, distintas
