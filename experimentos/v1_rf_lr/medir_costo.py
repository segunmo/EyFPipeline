"""Paso 3 de la Fase A: cuánto cuesta UN RF y UNA LR sobre sus hojas, antes de correr los brazos.

Calendario de desarrollo: RF con 201903–05 → LR con las hojas de 201906 → evaluación en 201908.
Mide, por etapa, los segundos y la memoria (RSS actual y pico del proceso), y el tamaño del
one-hot. Como subproducto da AUC, NE, calibración y ganancia en 201908 del RF solo y del
híbrido con la configuración de medición: NO es un resultado del experimento (C no se eligió).

Correr solo, sin otros procesos pesados, para que los tiempos sean representativos:
    .venv/bin/python -m experimentos.v1_rf_lr.medir_costo
"""
import gc
import pickle
import resource
import sys
import time

import numpy as np
import pandas as pd
import psutil

from comun import config, ganancia, metricas
from comun.datos import leer_meses, target_binario
from comun.huellas import huella_arreglo
from experimentos.v1_rf_lr import config as cfg
from experimentos.v1_rf_lr import hibrido

SALIDA = config.RESULTADOS / "v1_rf_lr"
GB = 1024 ** 3


class Medidor:
    """Anota cuánto tardó cada etapa y cuánta memoria usaba el proceso al terminarla."""

    def __init__(self):
        self.filas = []
        self._t = time.perf_counter()

    def etapa(self, nombre: str, **extra) -> None:
        gc.collect()  # para que el RSS "actual" no cuente basura pendiente de liberar
        ahora = time.perf_counter()
        fila = {"etapa": nombre, "segundos": round(ahora - self._t, 1),
                "rss_actual_gb": round(psutil.Process().memory_info().rss / GB, 2),
                # En macOS ru_maxrss viene en bytes (en Linux, en KB).
                "rss_pico_gb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                                     / (GB if sys.platform == "darwin" else 1024 ** 2), 2),
                **extra}
        self.filas.append(fila)
        print(fila, flush=True)
        self._t = time.perf_counter()


def evaluar(nombre: str, df_eval: pd.DataFrame, p: np.ndarray) -> dict:
    y = target_binario(df_eval)
    cortes = ganancia.cortes_envios()
    envios, gan = ganancia.elegir_corte(cortes, ganancia.curva_ganancia(df_eval[config.CLASE], p, cortes))
    return {"modelo": nombre, **metricas.resumen(y, p), "corte_agosto": envios,
            "ganancia_max_agosto": gan, "sha256_prediccion": huella_arreglo(p)}


def main() -> None:
    m = Medidor()
    print(f"RF: {cfg.RF_MEDICION} | semilla {config.SEMILLA} | núcleos {psutil.cpu_count()}")

    # 1. RF con 201903–05
    df = leer_meses(cfg.REPARTOS["separado"]["generador"], "ajuste")
    X, y = hibrido.matriz(df), target_binario(df)
    del df
    m.etapa("leer RF 201903-05", filas=X.shape[0], columnas=X.shape[1], x_gb=round(X.nbytes / GB, 2))
    rf = hibrido.entrenar_rf(X, y, cfg.RF_MEDICION, config.SEMILLA)
    del X, y
    hojas_arbol = hibrido.hojas_por_arbol(rf)
    m.etapa("ajustar RF", hojas_total=int(hojas_arbol.sum()), hojas_media=round(float(hojas_arbol.mean()), 1),
            hojas_min=int(hojas_arbol.min()), hojas_max=int(hojas_arbol.max()),
            rf_pickle_mb=round(len(pickle.dumps(rf)) / 1024 ** 2, 1))

    # 2. Hojas de 201906 → one-hot → LR
    df = leer_meses(cfg.REPARTOS["separado"]["lr"], "ajuste")
    y_lr = target_binario(df)
    H = hibrido.hojas(rf, hibrido.matriz(df))
    del df
    m.etapa("leer 201906 + hojas", filas=H.shape[0])
    cod = hibrido.ajustar_codificador(H)
    X_lr = cod.transform(H)
    del H
    m.etapa("one-hot 201906", columnas=X_lr.shape[1], no_nulos=X_lr.nnz,
            sparse_gb=round((X_lr.data.nbytes + X_lr.indices.nbytes + X_lr.indptr.nbytes) / GB, 2))
    lr = hibrido.entrenar_lr(X_lr, y_lr, cfg.C_MEDICION, cfg.LR_FIJOS)
    del X_lr
    m.etapa("ajustar LR", C=cfg.C_MEDICION, iteraciones=int(lr.n_iter_[0]),
            convergio=bool(lr.n_iter_[0] < cfg.LR_FIJOS["max_iter"]))

    # 3. Evaluación en 201908
    df = leer_meses([cfg.MES_SELECCION], "seleccion")
    X8 = hibrido.matriz(df)
    p_rf = hibrido.score_rf(rf, X8)
    X8_hojas = cod.transform(hibrido.hojas(rf, X8))
    p_lr = lr.predict_proba(X8_hojas)[:, 1]
    m.etapa("predecir 201908 (RF solo + híbrido)")

    resultados = pd.DataFrame([evaluar("RF solo", df, p_rf), evaluar("RF hojas + LR", df, p_lr)])
    SALIDA.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(m.filas).to_csv(SALIDA / "medicion_costo.csv", index=False)
    comparar_huellas(resultados[["modelo", "sha256_prediccion"]])
    resultados.to_csv(SALIDA / "medicion_metricas_201908.csv", index=False)
    print(resultados.drop(columns="sha256_prediccion").to_string())


def comparar_huellas(nuevas: pd.DataFrame) -> None:
    """Determinismo: una segunda corrida tiene que dar las mismas predicciones, byte a byte."""
    ruta = SALIDA / "medicion_metricas_201908.csv"
    if ruta.exists():
        viejas = pd.read_csv(ruta)[["modelo", "sha256_prediccion"]]
        print("Huellas iguales a la corrida anterior." if viejas.equals(nuevas)
              else "ATENCIÓN: las huellas cambiaron respecto de la corrida anterior.")


if __name__ == "__main__":
    main()
