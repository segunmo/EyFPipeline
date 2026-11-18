"""Lectura del parquet de features del equipo, con orden de filas fijo.

Por qué ordenar: el FE del equipo no garantiza el orden de filas. Sin un orden fijo,
el bootstrap del RF, el desempate de scores iguales en la curva de ganancia y cualquier
muestreo cambian entre corridas aunque la semilla sea la misma. Con ORDER BY por la clave
(foto_mes, numero_de_cliente), que es única, el orden es siempre el mismo.

Por qué leer solo los meses pedidos: el parquet entero en memoria son ~9,5 GB (1,56M filas ×
763 columnas en float64). Filtrar por mes en la consulta evita cargar lo que no se usa.
"""
import duckdb
import numpy as np
import pandas as pd

from comun import config
from comun.meses import verificar_meses


def leer_meses(meses, uso: str, ruta=None) -> pd.DataFrame:
    """Lee `meses` del parquet (validados para `uso`), ordenados por (foto_mes, numero_de_cliente)."""
    meses = verificar_meses(meses, uso)
    ruta = str(ruta or config.PARQUET_FE)
    lista = ", ".join(str(m) for m in meses)  # son int validados: no hay riesgo de inyección
    sql = (f"SELECT * FROM read_parquet(?) WHERE {config.MES} IN ({lista}) "
           f"ORDER BY {config.MES}, {config.ID}")
    con = duckdb.connect()
    try:
        con.execute("SET enable_progress_bar = false")  # la barra ensucia los logs
        # Paso por Arrow → pandas, que es la misma conversión que hace pd.read_parquet
        # (lo que usó el notebook): mismos dtypes, mismos NaN.
        df = con.execute(sql, [ruta]).fetch_arrow_table().to_pandas()
    finally:
        con.close()

    # Chequeos baratos que atrapan errores silenciosos:
    faltan = sorted(set(meses) - set(df[config.MES].unique()))
    if faltan:
        raise ValueError(f"el parquet no tiene los meses {faltan}")
    if df.duplicated([config.MES, config.ID]).any():
        raise ValueError("clave (foto_mes, numero_de_cliente) duplicada: el orden no sería único")
    return df


def columnas_predictoras(df: pd.DataFrame) -> list[str]:
    """Todas las columnas menos la clase, en el orden del parquet.

    DESVÍO D5: ver docs/DESVIOS_BASELINE.md. numero_de_cliente y foto_mes quedan como
    predictores porque así se entrenó el baseline (ceteris paribus).
    """
    return [c for c in df.columns if c != config.CLASE]  # DESVÍO D5


def target_binario(df: pd.DataFrame) -> np.ndarray:
    """1 si BAJA_1 o BAJA_2, 0 si CONTINUA (clase_binaria2 del notebook)."""
    clase = df[config.CLASE]
    if clase.isna().any():
        raise ValueError("hay filas sin clase: ¿se coló 201911/201912?")
    return clase.isin(config.POSITIVOS_MODELO).to_numpy().astype(np.int8)
