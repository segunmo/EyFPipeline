"""Reparar: detecta lo que llegó distinto de lo esperado y lo corrige SIN fallar (ADR 0008).

Esto no es el FE. Las correcciones de 2019 del equipo viven en comun/features.py y definen
las features (ADR 0009). Acá se tratan los problemas de los ARCHIVOS nuevos: una columna que
falta, que viene toda en cero, que trae texto donde había números, o columnas de más.

Cómo se extiende: cada tipo de anomalía apunta a una regla (REGLA_POR_TIPO), y cada regla es
una función en REGLAS. Para cambiar el tratamiento de "toda_cero", por ejemplo rellenar con el
mes anterior, se escribe la función, se registra en REGLAS y se cambia una línea de
REGLA_POR_TIPO. La regla por defecto es dejar la columna en nulo: LightGBM sabe tratar nulos,
y un cero falso lo engañaría.

Todo lo que se encuentra y lo que se hizo vuelve en el registro, que va al reporte.
"""
from dataclasses import dataclass
from typing import Callable

import duckdb
import numpy as np
import pandas as pd

from comun import config
from comun.features import qi

CLAVES = (config.ID, config.MES)
TIPOS_ENTEROS = {"TINYINT", "SMALLINT", "INTEGER", "BIGINT", "HUGEINT"}


@dataclass(frozen=True)
class Anomalia:
    columna: str
    tipo: str      # faltante | toda_cero | toda_nula | tipo_no_convertible | extra
    detalle: str


def _no_convertibles(serie: pd.Series, tipo: str) -> int:
    """Cuántos valores no nulos no entran en el tipo numérico esperado."""
    numeros = pd.to_numeric(serie, errors="coerce")
    malos = int(numeros.isna().sum() - serie.isna().sum())
    if tipo in TIPOS_ENTEROS:  # 2.5 en una columna entera también es un cambio de tipo
        validos = numeros.dropna()
        malos += int((validos != np.floor(validos)).sum())
    return malos


def _toda(serie: pd.Series, que: str) -> bool:
    if que == "nula":
        return bool(serie.isna().all())
    numeros = pd.to_numeric(serie, errors="coerce")
    return bool(numeros.notna().any() and (numeros.dropna() == 0).all())


def detectar(df: pd.DataFrame, esquema: dict[str, str], previo: pd.DataFrame | None) -> list[Anomalia]:
    """Compara el mes contra el esquema de la historia y contra el mes anterior (`previo`).

    "toda_cero" / "toda_nula" solo cuentan si el mes anterior NO estaba igual: una variable que
    siempre fue cero no es una anomalía de este archivo.
    """
    anomalias = []
    for col, tipo in esquema.items():
        if col in CLAVES:
            continue
        if col not in df.columns:
            anomalias.append(Anomalia(col, "faltante", "no vino en el archivo"))
            continue
        malos = _no_convertibles(df[col], tipo)
        if malos:
            anomalias.append(Anomalia(col, "tipo_no_convertible", f"{malos} valores no son {tipo}"))
            continue
        for que in ("cero", "nula"):
            antes = previo is not None and col in previo.columns and _toda(previo[col], que)
            if _toda(df[col], que) and not antes:
                anomalias.append(Anomalia(col, f"toda_{que}", "el mes anterior tenía valores"))
    for col in df.columns:
        if col not in esquema:
            anomalias.append(Anomalia(col, "extra", "no está en la historia"))
    return anomalias


# --- Reglas ------------------------------------------------------------------

def a_nulo(df: pd.DataFrame, anomalia: Anomalia, previo) -> pd.DataFrame:
    return df.assign(**{anomalia.columna: np.nan})


def descartar(df: pd.DataFrame, anomalia: Anomalia, previo) -> pd.DataFrame:
    return df.drop(columns=[anomalia.columna])


REGLAS: dict[str, Callable[[pd.DataFrame, Anomalia, pd.DataFrame], pd.DataFrame]] = {
    "a_nulo": a_nulo,
    "descartar": descartar,
}

REGLA_POR_TIPO: dict[str, str] = {
    "faltante": "a_nulo",
    "toda_cero": "a_nulo",
    "toda_nula": "a_nulo",
    "tipo_no_convertible": "a_nulo",
    "extra": "descartar",
}


def _al_esquema(df: pd.DataFrame, esquema: dict[str, str]) -> pd.DataFrame:
    """Columnas y tipos exactos de la historia, en su orden, vía DuckDB.

    Se castea con DuckDB (no con pandas) para que los dtypes salgan por el mismo camino que la
    siembra (tabla DuckDB → .df()): así un mes nuevo y uno de 2019 se leen igual en el FE.
    """
    con = duckdb.connect()
    try:
        con.register("entrada", df)
        columnas = ", ".join(f"TRY_CAST({qi(c)} AS {t}) AS {qi(c)}" for c, t in esquema.items())
        return con.execute(f"SELECT {columnas} FROM entrada ORDER BY {qi(config.ID)}").df()
    finally:
        con.close()


def reparar(df: pd.DataFrame, esquema: dict[str, str],
            previo: pd.DataFrame | None) -> tuple[pd.DataFrame, list[dict]]:
    """Aplica una regla a cada anomalía y devuelve (df con el esquema exacto, registro)."""
    registro = []
    for anomalia in detectar(df, esquema, previo):
        regla = REGLA_POR_TIPO[anomalia.tipo]
        if anomalia.tipo == "faltante":
            df = df.assign(**{anomalia.columna: np.nan})  # primero existe, después se trata
        df = REGLAS[regla](df, anomalia, previo)
        registro.append({"columna": anomalia.columna, "tipo": anomalia.tipo,
                         "detalle": anomalia.detalle, "regla": regla})
    return _al_esquema(df, esquema), registro
