"""Métricas de los meses cuya clase ya se conoce ("maduró" dos meses después).

La clase de un mes m se completa recién cuando llega m+2 (BAJA_2 = está en m+1 y no en m+2).
Para esos meses se calcula, por estrategia, lo que de verdad hubiera ganado la campaña, y la
curva de ganancia completa (para ver en el reporte cuánto se pierde con el corte fijo).
"""
import numpy as np
import pandas as pd

from comun import config, ganancia, metricas

COLUMNAS = ["foto_mes", "estrategia", "envios", "ganancia_real", "auc", "envios_optimo", "ganancia_optima",
            "clientes", "bajas_2", "aciertos"]
COLUMNAS_CURVA = ["foto_mes", "estrategia", "envios", "ganancia"]


def metricas_y_curvas(scores: pd.DataFrame, clase: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(métricas por mes y estrategia, curva de ganancia en la grilla de 500 envíos).

    Las dos salen del mismo recorrido: la curva acumulada ya se calcula para el óptimo, así
    que muestrearla en la grilla no agrega casi nada al tiempo del paso.
    """
    completos = clase.groupby(config.MES)[config.CLASE].apply(lambda s: s.notna().all())
    meses = sorted(int(m) for m in completos[completos].index)
    filas, curvas = [], []
    for (mes, estrategia), s in scores[scores[config.MES].isin(meses)].groupby([config.MES, "estrategia"]):
        df = s.merge(clase, on=[config.ID, config.MES], how="left", validate="one_to_one")
        df = df.sort_values(config.ID, kind="stable")  # orden fijo para el desempate de la curva
        acumulada = ganancia.ganancia_acumulada(df[config.CLASE], df["probabilidad"])
        es_baja2 = (df[config.CLASE] == config.POSITIVO_GANANCIA).to_numpy()
        enviado = df["enviar"].to_numpy() == 1
        valor = np.where(es_baja2, config.GANANCIA_ACIERTO, -config.COSTO_ESTIMULO)
        y = df[config.CLASE].isin(config.POSITIVOS_MODELO).to_numpy().astype(int)
        filas.append((int(mes), estrategia, int(enviado.sum()),
                      float(valor[enviado].sum()),
                      metricas.auc(y, df["probabilidad"]) if 0 < y.sum() < len(y) else float("nan"),
                      int(np.argmax(acumulada)), float(acumulada.max()),
                      # para precisión, captación y lift: cuántas BAJA_2 había y a cuántas se les envió
                      len(df), int(es_baja2.sum()), int((es_baja2 & enviado).sum())))
        # La grilla del notebook baseline (0..15.000 cada 500), recortada a los clientes del mes
        cortes = ganancia.cortes_envios()
        cortes = cortes[cortes < len(acumulada)]
        curvas += [(int(mes), estrategia, int(k), float(acumulada[k])) for k in cortes]
    return pd.DataFrame(filas, columns=COLUMNAS), pd.DataFrame(curvas, columns=COLUMNAS_CURVA)


def metricas_maduras(scores: pd.DataFrame, clase: pd.DataFrame) -> pd.DataFrame:
    """Solo las métricas (sin la curva)."""
    return metricas_y_curvas(scores, clase)[0]
