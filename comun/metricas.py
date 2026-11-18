"""Métricas de calidad de la predicción: AUC, Normalized Entropy y calibración.

AUC mide solo el ranking (igual que la ganancia, que depende del orden). NE y calibración
miden además si la probabilidad es la real. El paper de He et al. (2014) reporta NE y
calibración, y por eso las calculamos: un modelo puede ordenar bien (buen AUC, buena
ganancia) con probabilidades muy infladas. Es el caso del baseline, que usa is_unbalance (D3).

En todas, `y` es el target binario (1 = BAJA_1 o BAJA_2) y `p` la probabilidad predicha.
"""
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

# Recorte de p antes del log, para que una predicción de 0 o 1 exactos no dé log(0) = -inf.
EPS = 1e-15


def auc(y, p) -> float:
    return float(roc_auc_score(y, p))


def log_loss(y, p) -> float:
    y = np.asarray(y, dtype=np.float64)
    p = np.clip(np.asarray(p, dtype=np.float64), EPS, 1 - EPS)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def entropia_base(tasa: float) -> float:
    """Log loss del modelo "tonto" que predice siempre `tasa`."""
    return float(-(tasa * np.log(tasa) + (1 - tasa) * np.log(1 - tasa)))


def normalized_entropy(y, p, tasa_base: float | None = None) -> float:
    """NE = log loss / entropía de la tasa base. Menos es mejor; 1 = no aporta nada.

    Diferencia con el paper: ellos usan como tasa base el CTR medio del TRAIN de cada modelo.
    Acá, por defecto, la tasa base es la del mes EVALUADO. Así todos los modelos evaluados
    en un mismo mes tienen el mismo denominador, y comparar NE es comparar log loss.
    Con la del train, dos modelos entrenados con meses distintos (el baseline final usa
    201903–08 y la LR usa 201906) tendrían denominadores distintos.
    Si hace falta la definición del paper, se pasa `tasa_base` explícita.
    """
    if tasa_base is None:
        tasa_base = float(np.mean(y))
    return log_loss(y, p) / entropia_base(tasa_base)


def calibracion(y, p) -> float:
    """Bajas esperadas / bajas observadas = media(p) / media(y). Ideal: 1.

    Mayor que 1 = el modelo sobreestima la probabilidad de baja.
    """
    return float(np.mean(p) / np.mean(y))


def tabla_calibracion(y, p, n_grupos: int = 20) -> pd.DataFrame:
    """La calibración por grupos de igual tamaño, ordenados por score (el 1 es el de mayor score).

    El cociente global puede dar 1 compensando errores; la tabla muestra dónde se descalibra.
    Con ~0,9% de positivos casi todo pasa en los primeros grupos, que es donde se decide el envío.
    """
    orden = np.argsort(-np.asarray(p, dtype=np.float64), kind="stable")
    grupos = np.array_split(orden, n_grupos)
    y, p = np.asarray(y), np.asarray(p)
    filas = [{"grupo": i + 1, "filas": len(g), "p_media": float(p[g].mean()),
              "tasa_observada": float(y[g].mean())} for i, g in enumerate(grupos)]
    return pd.DataFrame(filas)


def resumen(y, p) -> dict:
    """Las métricas escalares juntas, para armar tablas."""
    return {"auc": auc(y, p), "log_loss": log_loss(y, p),
            "ne": normalized_entropy(y, p), "calibracion": calibracion(y, p)}
