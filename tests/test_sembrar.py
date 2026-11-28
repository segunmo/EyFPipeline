"""Siembra de 2019 y CSV simulados de 2020 (con un crudo sintético chico)."""
import io
import json

import pandas as pd
import pytest

from comun import config
from pipeline.sembrar import generar_simulados, sembrar_historia


def _meses(almacen, prefijo):
    return sorted({int(r.split("foto_mes=")[1][:6]) for r in almacen.listar(prefijo)})


def _leer(almacen, rel):
    return pd.read_parquet(io.BytesIO(almacen.leer_bytes(rel)))


def test_sembrar_solo_2019(almacenes_tmp, crudo_sintetico):
    sembrar_historia(crudo_sintetico, almacenes_tmp)
    # el crudo sintético trae 201911–202008: solo entran 201911 y 201912
    assert _meses(almacenes_tmp.datos, "historia/crudo/") == [201911, 201912]
    assert _meses(almacenes_tmp.datos, "historia/reparado/") == [201911, 201912]
    assert _meses(almacenes_tmp.datos, "historia/clase/") == [201911, 201912]


def test_reparado_igual_al_crudo_y_ordenado(almacenes_tmp, crudo_sintetico):
    sembrar_historia(crudo_sintetico, almacenes_tmp)
    crudo = _leer(almacenes_tmp.datos, "historia/crudo/foto_mes=201912/data.parquet")
    reparado = _leer(almacenes_tmp.datos, "historia/reparado/foto_mes=201912/data.parquet")
    pd.testing.assert_frame_equal(crudo, reparado)
    assert crudo[config.ID].is_monotonic_increasing


def test_clase_de_2019_con_ultimo_mes_201912(almacenes_tmp, crudo_sintetico):
    sembrar_historia(crudo_sintetico, almacenes_tmp)
    c11 = _leer(almacenes_tmp.datos, "historia/clase/foto_mes=201911/data.parquet")
    c12 = _leer(almacenes_tmp.datos, "historia/clase/foto_mes=201912/data.parquet")
    # en 201911 solo se puede saber BAJA_1; 201912 no tiene clase
    assert set(c11[config.CLASE].dropna()) <= {"BAJA_1"}
    assert c12[config.CLASE].isna().all()


def test_esquema_json(almacenes_tmp, crudo_sintetico):
    sembrar_historia(crudo_sintetico, almacenes_tmp)
    esquema = json.loads(almacenes_tmp.datos.leer_bytes("historia/esquema.json"))
    esperado = pd.read_csv(config.ESQUEMA_ENTRADA)
    esperado = esperado[esperado["variable"] != config.CLASE]
    assert list(esquema) == list(esperado["variable"])
    assert list(esquema.values()) == list(esperado["tipo_duckdb"])


def test_simulados_hasta_202006_y_sin_clase(tmp_path, crudo_sintetico):
    rutas = generar_simulados(crudo_sintetico, tmp_path / "sim")
    assert [p.name for p in rutas] == [f"2020{m:02d}.csv" for m in range(1, 7)]
    df = pd.read_csv(rutas[0])
    assert "clase_ternaria" not in df.columns
    assert set(df[config.MES]) == {202001}
    assert list(df.columns) == list(pd.read_csv(rutas[5]).columns)


def test_historia_no_acepta_2020():
    from pipeline.sembrar import _meses_de_historia
    with pytest.raises(ValueError):
        _meses_de_historia([201912, 202001])
