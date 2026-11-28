"""Fixtures compartidas: un "mundo" sintético chico con el mismo esquema que el crudo real.

Por qué sintético: los tests tienen que correr en segundos y sin data/. Usamos las 154
columnas reales (de esquema_entrada.csv) para que el FE y la siembra vean lo mismo que en
producción, pero con pocos clientes y valores al azar con semilla fija.
"""
import gzip

import numpy as np
import pandas as pd
import pytest

from comun import config
from comun.almacen import Almacen, Almacenes
from comun.meses import sumar_meses


def columnas_crudo() -> list[str]:
    """Las columnas del crudo, en orden: el esquema del equipo sin la clase."""
    esquema = pd.read_csv(config.ESQUEMA_ENTRADA)
    return [c for c in esquema["variable"] if c != config.CLASE]


def crudo_df(desde=201911, hasta=202008, clientes=60) -> pd.DataFrame:
    """Un crudo chico: cada cliente está en cada mes salvo bajas al azar (semilla fija).

    Los valores son enteros chicos: alcanza para que haya ceros, nulos y lags distintos.
    """
    rng = np.random.default_rng(config.SEMILLA)
    meses, m = [], desde
    while m <= hasta:
        meses.append(m)
        m = sumar_meses(m, 1)
    filas = []
    for cliente in range(1, clientes + 1):
        # cada cliente se va en un mes al azar (o nunca): así hay BAJA_1 y BAJA_2
        ultimo = rng.integers(0, len(meses) + 3)
        for i, mes in enumerate(meses):
            if i <= ultimo:
                filas.append((1000 + cliente, mes))
    df = pd.DataFrame(filas, columns=[config.ID, config.MES])
    otras = [c for c in columnas_crudo() if c not in (config.ID, config.MES)]
    valores = {c: rng.integers(0, 5, size=len(df)).astype(float) for c in otras}
    df = pd.concat([df, pd.DataFrame(valores, index=df.index)], axis=1)
    # un poco de nulos para que el CSV los tenga
    df.loc[df.sample(frac=0.05, random_state=config.SEMILLA).index, "mcomisiones"] = np.nan
    return df[columnas_crudo()]


@pytest.fixture
def crudo_sintetico(tmp_path):
    ruta = tmp_path / "crudo.csv.gz"
    with gzip.open(ruta, "wt") as f:
        crudo_df().to_csv(f, index=False)
    return ruta


@pytest.fixture
def almacenes_tmp(tmp_path):
    raiz = tmp_path / "almacenes"
    return Almacenes(*(Almacen(str(raiz / n)) for n in ("entrada", "datos", "modelos", "salidas")))


def entrenar_modelo_chico(X: pd.DataFrame, y, semilla: int, destino) -> "Path":
    """Un LightGBM mínimo y determinista, guardado como `modelo_test_seed_<s>.txt`.

    Los nombres siguen el patrón `*seed_<s>.txt` que promedio_lgbm usa para elegir semillas.
    """
    import lightgbm as lgb
    params = dict(objective="binary", num_leaves=4, min_data_in_leaf=5, learning_rate=0.3,
                  seed=semilla, deterministic=True, force_row_wise=True, verbose=-1, num_threads=1)
    modelo = lgb.train(params, lgb.Dataset(X, label=y), num_boost_round=10)
    ruta = destino / f"modelo_test_seed_{semilla}.txt"
    modelo.save_model(str(ruta))
    return ruta
