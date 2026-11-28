"""Ledger de una sola vez, validación mínima y reparar (Task 6)."""
import json

import numpy as np
import pandas as pd
import pytest

from comun import config
from pipeline import ledger
from pipeline.reparar import detectar, reparar
from pipeline.sembrar import esquema_equipo
from pipeline.validar import EntradaInvalida, leer_entrada, validar_entrada
from tests.conftest import crudo_df


@pytest.fixture
def df_entrada_202001():
    df = crudo_df()
    return df[df[config.MES] == 202001].reset_index(drop=True)


@pytest.fixture
def previo():
    df = crudo_df()
    return df[df[config.MES] == 201912].reset_index(drop=True)


@pytest.fixture
def esquema():
    return esquema_equipo()


# --- ledger ------------------------------------------------------------------

def test_reclamar_dos_veces(almacenes_tmp):
    assert ledger.reclamar(almacenes_tmp.datos, 202001, "input/202001.csv")
    assert not ledger.reclamar(almacenes_tmp.datos, 202001, "input/202001.csv")


def test_marcar_y_meses_ok(almacenes_tmp):
    d = almacenes_tmp.datos
    ledger.reclamar(d, 202001, "input/202001.csv")
    ledger.marcar(d, 202001, "ok", total=12.5)
    ledger.reclamar(d, 202002, "input/202002.csv")
    ledger.marcar(d, 202002, "fallido", error="boom")
    assert ledger.meses_ok(d) == [202001]
    registro = json.loads(d.leer_bytes("ledger/202002.json"))
    assert registro["estado"] == "fallido" and registro["error"] == "boom"
    assert registro["objeto"] == "input/202002.csv"


def test_ultimo_ok_arranca_en_201912(almacenes_tmp):
    assert ledger.ultimo_ok(almacenes_tmp.datos) == 201912


def test_ultimo_ok_antes_de_un_mes(almacenes_tmp):
    # reprocesar 202002 cuando 202003 ya está ok: lo que importa es que 202001 esté ok
    d = almacenes_tmp.datos
    for m in (202001, 202003):
        ledger.reclamar(d, m, f"input/{m}.csv")
        ledger.marcar(d, m, "ok")
    assert ledger.ultimo_ok(d, antes_de=202002) == 202001


def test_liberar(almacenes_tmp):
    d = almacenes_tmp.datos
    ledger.reclamar(d, 202001, "x")
    ledger.liberar(d, 202001)
    assert ledger.reclamar(d, 202001, "x")


# --- validar -----------------------------------------------------------------

def _romper(df, cambio):
    df = df.copy()
    if cambio == "id_duplicado":
        df.loc[1, config.ID] = df.loc[0, config.ID]
    elif cambio == "id_nulo":
        df[config.ID] = df[config.ID].astype("Float64")
        df.loc[0, config.ID] = pd.NA
    elif cambio == "foto_mes_distinto":
        df.loc[0, config.MES] = 202002
    elif cambio == "con_clase":
        df[config.CLASE] = "CONTINUA"
    return df


@pytest.mark.parametrize("cambio", ["id_duplicado", "id_nulo", "foto_mes_distinto", "con_clase"])
def test_validar_rechaza(cambio, df_entrada_202001):
    with pytest.raises(EntradaInvalida):
        validar_entrada(_romper(df_entrada_202001, cambio), 202001, 201912)


def test_validar_rechaza_mes_salteado(df_entrada_202001):
    with pytest.raises(EntradaInvalida, match="201912"):
        validar_entrada(df_entrada_202001.assign(foto_mes=202002), 202002, 201912)


def test_validar_rechaza_sin_id(df_entrada_202001):
    with pytest.raises(EntradaInvalida):
        validar_entrada(df_entrada_202001.drop(columns=config.ID), 202001, 201912)


def test_validar_completa_foto_mes(df_entrada_202001):
    df = validar_entrada(df_entrada_202001.drop(columns="foto_mes"), 202001, 201912)
    assert (df["foto_mes"] == 202001).all()


def test_leer_entrada_ordena_por_cliente(tmp_path, df_entrada_202001):
    ruta = tmp_path / "202001.csv"
    df_entrada_202001.iloc[::-1].to_csv(ruta, index=False)
    df = leer_entrada(ruta)
    assert df[config.ID].is_monotonic_increasing and len(df) == len(df_entrada_202001)


# --- reparar -----------------------------------------------------------------

def test_reparar_no_falla_y_anota(df_entrada_202001, esquema, previo):
    roto = df_entrada_202001.drop(columns=["mcomisiones"]).assign(mrentabilidad=0, columna_nueva=1)
    df, registro = reparar(roto, esquema, previo)
    assert list(df.columns) == list(esquema)
    assert df["mcomisiones"].isna().all() and df["mrentabilidad"].isna().all()
    assert {(r["columna"], r["tipo"]) for r in registro} == {
        ("mcomisiones", "faltante"), ("mrentabilidad", "toda_cero"), ("columna_nueva", "extra")}
    assert all(r["regla"] for r in registro)


def test_reparar_archivo_sano_no_toca_nada(df_entrada_202001, esquema, previo):
    df, registro = reparar(df_entrada_202001, esquema, previo)
    assert registro == []
    np.testing.assert_array_equal(df["mpasivos_margen"].to_numpy(dtype=float),
                                  df_entrada_202001["mpasivos_margen"].to_numpy(dtype=float))


def test_toda_cero_no_se_marca_si_el_mes_anterior_tambien(df_entrada_202001, esquema, previo):
    anomalias = detectar(df_entrada_202001.assign(cliente_vip=0), esquema, previo.assign(cliente_vip=0))
    assert ("cliente_vip", "toda_cero") not in {(a.columna, a.tipo) for a in anomalias}


def test_tipo_no_convertible(df_entrada_202001, esquema, previo):
    roto = df_entrada_202001.astype({"mactivos_margen": object})
    roto.loc[0, "mactivos_margen"] = "abc"
    df, registro = reparar(roto, esquema, previo)
    assert ("mactivos_margen", "tipo_no_convertible") in {(r["columna"], r["tipo"]) for r in registro}
    assert df["mactivos_margen"].isna().all()


def test_toda_nula(df_entrada_202001, esquema, previo):
    anomalias = detectar(df_entrada_202001.assign(mcuentas_saldo=np.nan), esquema, previo)
    assert ("mcuentas_saldo", "toda_nula") in {(a.columna, a.tipo) for a in anomalias}
