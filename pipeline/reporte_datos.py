"""Tablas que el reporte calcula por su cuenta, leyendo lo que el pipeline ya guardó.

No cambia ningún dato, score ni envío: corre al final del mes, dentro del paso `reporte`. Las
reglas de lectura (umbrales, alertas, textos) están en reporte_metricas.py y el dibujo en
reporte.py; acá solo se leen los almacenes y se arman tablas.

Si una tabla no se puede calcular, el mes no se frena: queda vacía, y el reporte dice cuál falta y
por qué. La salida del mes ya está escrita cuando se llega acá.
"""
import io
from typing import Callable

import pandas as pd

from comun import config, metricas
from comun.almacen import Almacen, Almacenes


def _leer(almacen: Almacen, rel: str, columnas: list[str] | None = None) -> pd.DataFrame:
    return pd.read_parquet(io.BytesIO(almacen.leer_bytes(rel)), columns=columnas)


# --- Resultados con clase ------------------------------------------------------

def auc_baja2(scores: pd.DataFrame, clase: pd.DataFrame) -> pd.DataFrame:
    """AUC con positivos = BAJA_2 (lo que paga la campaña), por mes medido y estrategia.

    El de maduras.parquet usa BAJA_1 y BAJA_2, los positivos con los que se entrenó.
    """
    filas = []
    for mes, c in clase.groupby(config.MES):
        if c[config.CLASE].isna().any():
            continue  # todavía no maduró
        y = c.set_index(config.ID)[config.CLASE] == config.POSITIVO_GANANCIA
        for estrategia, s in scores[scores[config.MES] == mes].groupby("estrategia"):
            real = s[config.ID].map(y).astype(int)
            filas.append((int(mes), estrategia,
                          metricas.auc(real, s["probabilidad"]) if 0 < real.sum() < len(real) else float("nan")))
    return pd.DataFrame(filas, columns=["foto_mes", "estrategia", "auc_baja2"])


# --- Entrada ---------------------------------------------------------------------

def _clases(al: Almacenes, meses) -> pd.DataFrame:
    partes = [_leer(al.datos, f"historia/clase/foto_mes={int(m)}/data.parquet") for m in sorted(set(meses))]
    return pd.concat(partes, ignore_index=True)


def tablas_del_reporte(al: Almacenes, scores: pd.DataFrame, maduras: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Las tablas propias del reporte, por nombre (cada una termina como CSV al lado del HTML)."""
    tablas, faltan = {}, []

    def intentar(nombre: str, calcular: Callable[[], pd.DataFrame], si_falla: pd.DataFrame) -> None:
        try:
            tablas[nombre] = calcular()
        except Exception as e:  # el reporte informa: no puede frenar un mes cuya salida ya está escrita
            print(f"reporte: no se pudo calcular {nombre}: {e!r}", flush=True)
            tablas[nombre] = si_falla
            faltan.append((nombre, repr(e)))

    intentar("maduras", lambda: maduras.merge(auc_baja2(scores, _clases(al, scores[config.MES])),
                                              on=["foto_mes", "estrategia"], how="left"), maduras)
    tablas["no_disponible"] = pd.DataFrame(faltan, columns=["tabla", "motivo"])
    return tablas
