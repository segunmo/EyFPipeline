"""Validación MÍNIMA de la entrada (ADR 0008).

Solo se exige lo que, si falta, hace imposible seguir sin dar resultados equivocados:
la clave del cliente, el mes y el orden de los meses. Todo lo demás (columnas faltantes, de
más, en cero, tipos raros) lo trata `reparar`, que nunca falla: los archivos de la clase no
van a venir iguales a los de 2019 y cortar la demo por un detalle de formato es peor.
"""
import csv
from pathlib import Path

import duckdb
import pandas as pd

from comun import config
from comun.features import opciones_csv
from comun.meses import sumar_meses


class EntradaInvalida(Exception):
    """El archivo no se puede procesar: el mes falla y no se escribe salida."""


def leer_entrada(ruta: Path) -> pd.DataFrame:
    """Lee el CSV con las opciones del FE del equipo, ordenado por numero_de_cliente.

    Los tipos se infieren mirando todo el archivo (un mes son segundos); `reparar` después los
    lleva al esquema de la historia. Las claves se fijan solo si vienen en el encabezado.
    """
    with open(ruta, encoding="utf-8-sig", newline="") as f:
        encabezado = next(csv.reader(f), [])
    if config.ID not in encabezado:
        raise EntradaInvalida(f"{ruta.name}: falta la columna {config.ID}")
    claves = {config.ID: "BIGINT"} | ({config.MES: "INTEGER"} if config.MES in encabezado else {})
    con = duckdb.connect()
    try:
        con.execute("SET enable_progress_bar = false")
        return con.execute(
            f"SELECT * FROM read_csv(?, {opciones_csv(claves, inferir=True)}) "
            f"ORDER BY {config.ID}", [str(ruta)]).df()
    finally:
        con.close()


def validar_entrada(df: pd.DataFrame, mes: int, ultimo_ok: int) -> pd.DataFrame:
    """Devuelve `df` (con foto_mes completado si faltaba) o levanta EntradaInvalida."""
    esperado = sumar_meses(ultimo_ok, 1)
    if mes != esperado:
        raise EntradaInvalida(f"{mes}: el último mes procesado es {ultimo_ok}, "
                              f"así que el que sigue es {esperado}")
    if config.ID not in df.columns:
        raise EntradaInvalida(f"falta la columna {config.ID}")
    if df[config.ID].isna().any():
        raise EntradaInvalida(f"{int(df[config.ID].isna().sum())} filas sin {config.ID}")
    if df[config.ID].duplicated().any():
        raise EntradaInvalida(f"{config.ID} repetido: {df[config.ID][df[config.ID].duplicated()].iloc[0]}")
    if config.CLASE in df.columns:
        raise EntradaInvalida(f"la entrada trae {config.CLASE}: un mes nuevo no tiene clase")
    if config.MES not in df.columns:
        df = df.assign(**{config.MES: mes})  # si falta, se toma del nombre del archivo
    distintos = sorted(set(df[config.MES].dropna().astype(int)) - {mes})
    if distintos or df[config.MES].isna().any():
        raise EntradaInvalida(f"foto_mes distinto del nombre del archivo ({mes}): {distintos[:3]}")
    return df
