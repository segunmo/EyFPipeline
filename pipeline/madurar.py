"""Métricas de los meses cuya clase ya se conoce ("maduró" dos meses después).

La clase de un mes m se completa recién cuando llega m+2 (BAJA_2 = está en m+1 y no en m+2).
Para esos meses se calcula, por estrategia, lo que de verdad hubiera ganado la campaña.
"""
import numpy as np
import pandas as pd

from comun import config, ganancia, metricas

COLUMNAS = ["foto_mes", "estrategia", "envios", "ganancia_real", "auc", "envios_optimo", "ganancia_optima"]


def metricas_maduras(scores: pd.DataFrame, clase: pd.DataFrame) -> pd.DataFrame:
    completos = clase.groupby(config.MES)[config.CLASE].apply(lambda s: s.notna().all())
    meses = sorted(int(m) for m in completos[completos].index)
    filas = []
    for (mes, estrategia), s in scores[scores[config.MES].isin(meses)].groupby([config.MES, "estrategia"]):
        df = s.merge(clase, on=[config.ID, config.MES], how="left", validate="one_to_one")
        df = df.sort_values(config.ID, kind="stable")  # orden fijo para el desempate de la curva
        acumulada = ganancia.ganancia_acumulada(df[config.CLASE], df["probabilidad"])
        es_baja2 = (df[config.CLASE] == config.POSITIVO_GANANCIA).to_numpy()
        valor = np.where(es_baja2, config.GANANCIA_ACIERTO, -config.COSTO_ESTIMULO)
        y = df[config.CLASE].isin(config.POSITIVOS_MODELO).to_numpy().astype(int)
        filas.append((int(mes), estrategia, int(df["enviar"].sum()),
                      float(valor[df["enviar"].to_numpy() == 1].sum()),
                      metricas.auc(y, df["probabilidad"]) if 0 < y.sum() < len(y) else float("nan"),
                      int(np.argmax(acumulada)), float(acumulada.max())))
    return pd.DataFrame(filas, columns=COLUMNAS)
