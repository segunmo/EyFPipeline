"""Tests del FE del equipo v2 (comun/features.py, port de experimentos/base/fe_base.py, ADR 0019).

Sin test de paridad contra el parquet de Pedro (decisión del alumno, 2026-12-05). En su lugar:
- las columnas salen exactamente las de experimentos/base/ensamble.json (las que piden los modelos);
- la semántica de cada familia (correcciones, lags, negocio, macro, hist_*) en tablas chicas.

Correr: .venv/bin/python -m pytest tests/test_features.py -q
"""
import json

import duckdb
import numpy as np
import pandas as pd
import pytest

from comun import config
from comun.features import BUSINESS_INPUTS, CORRECTION_COLUMNS, calcular_features
from comun.macro import MACRO_COLUMNS, MACRO_DATA
from comun.meses import PRIMER_MES, sumar_meses
from tests.conftest import crudo_df

ENSAMBLE = config.RAIZ / "experimentos" / "base" / "ensamble.json"
RELLENO = 999  # un cliente presente en todos los meses: la historia tiene que estar completa desde 201901


def _historia(filas, hasta):
    """Tabla DuckDB con claves + las columnas que el FE exige (1.0 salvo lo que diga `filas`).

    Agrega el cliente RELLENO en cada mes de 201901 a `hasta`, porque el FE falla si falta un
    mes del medio (los hist_* saldrían distintos sin avisar).
    """
    df = pd.DataFrame(filas)
    meses, m = [], PRIMER_MES
    while m <= hasta:
        meses.append(m)
        m = sumar_meses(m, 1)
    df = pd.concat([df, pd.DataFrame({"numero_de_cliente": RELLENO, "foto_mes": meses})], ignore_index=True)
    for c in (*CORRECTION_COLUMNS, *BUSINESS_INPUTS):
        if c not in df:
            df[c] = 1.0
        df[c] = df[c].astype(float)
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
    }, hasta=201906)
    r = calcular_features(con, "historia", [201906])
    assert r[["foto_mes", "numero_de_cliente"]].values.tolist() == [[201906, 1], [201906, 2], [201906, RELLENO]]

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


def test_orden_de_columnas():
    """Originales, negocio, macro y, por predictor numérico, las 8 transformaciones (fe_base.py)."""
    con = _historia({"numero_de_cliente": [1], "foto_mes": [201902], "mrentabilidad": [1.0]}, hasta=201902)
    r = calcular_features(con, "historia", [201902])
    originales = list(con.execute("SELECT * FROM historia LIMIT 0").df().columns)
    nuevas = ["c_payrroll", "m_payroll", "m_prestamos", "balance_net", "ratio_prestamos_payroll",
              "ratio_saldo_payroll", *MACRO_COLUMNS]
    base = originales + nuevas
    assert list(r.columns[:len(base)]) == base
    primera = originales[2]  # la primera variable numérica después de las claves
    assert list(r.columns[len(base):len(base) + 8]) == [
        f"{primera}_{s}" for s in ("lag_1", "delta_1", "lag_2", "delta_2",
                                   "hist_max", "hist_min", "hist_media", "hist_pendiente")]
    assert len(r.columns) == len(base) + 8 * (len(base) - 2)


def test_hist_usa_toda_la_historia_hasta_el_mes_actual():
    # Cliente 1: 201901=2, 201902=NULL, 201903=8, 201904=5 y un 201905 "futuro" enorme que no cuenta.
    con = _historia({
        "numero_de_cliente": [1, 1, 1, 1, 1, 3],
        "foto_mes": [201901, 201902, 201903, 201904, 201905, 201904],
        "mcuentas_saldo": [2.0, None, 8.0, 5.0, 1e9, 4.0],
    }, hasta=201905)
    r = calcular_features(con, "historia", [201904])
    c1, c3 = _fila(r, 1, 201904), _fila(r, 3, 201904)
    assert c1["mcuentas_saldo_hist_max"] == 8.0
    assert c1["mcuentas_saldo_hist_min"] == 2.0
    assert c1["mcuentas_saldo_hist_media"] == pytest.approx(5.0)          # (2 + 8 + 5) / 3, sin el nulo
    x, y = np.array([0, 2, 3]), np.array([2.0, 8.0, 5.0])                 # índice de mes vs valor
    assert c1["mcuentas_saldo_hist_pendiente"] == pytest.approx(np.polyfit(x, y, 1)[0])
    # Un solo valor válido: max = min = media = ese valor; la pendiente es NULL (OLS necesita 2).
    assert c3["mcuentas_saldo_hist_max"] == 4.0 and c3["mcuentas_saldo_hist_media"] == 4.0
    assert pd.isna(c3["mcuentas_saldo_hist_pendiente"])


def test_hist_y_varios_meses_dan_lo_mismo_que_de_a_uno():
    """Siembra/fábrica piden varios meses juntos; producción, de a uno: tiene que dar igual."""
    df = crudo_df(desde=201901, hasta=201906, clientes=15)
    con = duckdb.connect()
    con.register("df", df)
    con.execute("CREATE TABLE historia AS SELECT * FROM df")
    juntos = calcular_features(con, "historia", [201905, 201906])
    solo = calcular_features(con, "historia", [201906])
    pd.testing.assert_frame_equal(juntos[juntos.foto_mes == 201906].reset_index(drop=True), solo)


def test_variables_de_negocio():
    con = _historia({
        "numero_de_cliente": [1, 2, 3],
        "foto_mes": [201904, 201904, 201905],
        "cpayroll_trx": [None, 2.0, 1.0], "cpayroll2_trx": [None, None, 1.0],
        "mpayroll": [0.0, 10.0, 4.0], "mpayroll2": [0.0, 10.0, 0.0],
        "mprestamos_personales": [1.0, 5.0, 1.0], "mprestamos_prendarios": [None, None, 1.0],
        "mprestamos_hipotecarios": [None, None, 2.0],
        "mpasivos_margen": [3.0, 3.0, 0.0], "mactivos_margen": [2.0, 2.0, 2.0],
        "mcuentas_saldo": [7.0, 40.0, 8.0],
    }, hasta=201905)
    r = calcular_features(con, "historia", [201904, 201905])
    c1, c2, c3 = _fila(r, 1, 201904), _fila(r, 2, 201904), _fila(r, 3, 201905)
    assert pd.isna(c1["c_payrroll"])                  # todos los componentes nulos → NULL
    assert c2["c_payrroll"] == 2.0                    # suma lo que hay
    assert c2["m_payroll"] == 20.0 and c2["m_prestamos"] == 5.0
    assert pd.isna(c1["ratio_prestamos_payroll"])     # payroll 0 → NULL, no infinito
    assert c2["ratio_prestamos_payroll"] == 5.0 / 20.0 and c2["ratio_saldo_payroll"] == 40.0 / 20.0
    assert c2["balance_net"] == 3.0 - (-2.0)          # mactivos_margen ya corregido (signo cambiado)
    assert pd.isna(c3["balance_net"])                 # mpasivos_margen = 0 en 201905 → NULL
    assert c3["m_prestamos"] == 4.0


def test_macro_por_mes_y_falla_sin_macro():
    con = _historia({"numero_de_cliente": [1], "foto_mes": [201903]}, hasta=201903)
    r = calcular_features(con, "historia", [201903])
    fila = dict(zip(("foto_mes", *MACRO_COLUMNS), next(f for f in MACRO_DATA if f[0] == 201903)))
    for c in MACRO_COLUMNS:
        assert (r[c] == fila[c]).all()
    ultimo = MACRO_DATA[-1][0]
    con = _historia({"numero_de_cliente": [1], "foto_mes": [sumar_meses(ultimo, 1)]}, hasta=sumar_meses(ultimo, 1))
    with pytest.raises(ValueError, match="macro"):
        calcular_features(con, "historia", [sumar_meses(ultimo, 1)])


def test_2020_no_se_excluye_y_las_reglas_por_mes_son_de_2019():
    con = _historia({
        "numero_de_cliente": [1, 1, 1, 1],
        "foto_mes": [201911, 201912, 202001, 202005],
        "mrentabilidad": [1.0, 2.0, 3.0, 0.0],
        "mactivos_margen": [1.0, 1.0, 1.0, 5.0],
        "chomebanking_transacciones": [1.0, 1.0, 1.0, 7.0],
    }, hasta=202001)
    r = calcular_features(con, "historia", [202001])
    assert _fila(r, 1, 202001)["mrentabilidad_lag_2"] == 1.0   # cruza de año por mes calendario
    with pytest.raises(ValueError, match="202002"):            # faltan meses del medio
        calcular_features(con, "historia", [202005])
    for m in (202002, 202003, 202004):
        con.execute(f"INSERT INTO historia SELECT * REPLACE ({m} AS foto_mes) FROM historia "
                    f"WHERE foto_mes = 202001 AND numero_de_cliente = {RELLENO}")
    c = _fila(calcular_features(con, "historia", [202005]), 1, 202005)
    assert c["mrentabilidad"] == 0.0                # 0 en 202005 se conserva
    assert c["mactivos_margen"] == -5.0             # el signo cambia también en 2020
    assert c["chomebanking_transacciones"] == 7.0


def test_columnas_obligatorias():
    for falta in ("mcomisiones", "mpayroll"):  # una de corrección y una de negocio
        con = _historia({"numero_de_cliente": [1], "foto_mes": [201901]}, hasta=201901)
        con.execute(f"ALTER TABLE historia DROP COLUMN {falta}")
        with pytest.raises(ValueError, match=falta):
            calcular_features(con, "historia", [201901])


def test_columnas_iguales_a_las_del_ensamble():
    """Con el esquema real de 154 columnas, el FE da las 1.514 que piden los 9 modelos, en orden."""
    esperadas = json.loads(ENSAMBLE.read_text())["columnas"]
    df = crudo_df(desde=201901, hasta=201903, clientes=5)
    con = duckdb.connect()
    con.register("df", df)
    con.execute("CREATE TABLE historia AS SELECT * FROM df")
    r = calcular_features(con, "historia", [201903])
    assert list(r.columns) == esperadas
