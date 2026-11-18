"""Las piezas del híbrido RF hojas + LR. Funciones cortas, una por paso del paper.

    filas ──RF.apply──> ids de hoja (filas × árboles) ──OneHot──> sparse ──LR──> probabilidad

Cada árbol es una variable categórica cuyo valor es la hoja donde cae la fila. One-hot de
esa variable = una columna por (árbol, hoja). Cada fila tiene exactamente un 1 por árbol.
La LR aprende un peso por hoja, o sea un peso por regla (camino raíz→hoja).
"""
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import OneHotEncoder

from comun.datos import columnas_predictoras


def matriz(df: pd.DataFrame) -> np.ndarray:
    """Predictores como float32, en el orden del parquet, con NaN donde falta el dato.

    float32 porque es el tipo con el que sklearn construye los árboles: convertir antes da
    exactamente el mismo RF y ocupa la mitad de memoria que float64.
    """
    return df[columnas_predictoras(df)].to_numpy(dtype=np.float32)


def entrenar_rf(X, y, params: dict, semilla: int) -> RandomForestClassifier:
    # random_state fija el bootstrap y las variables candidatas de cada árbol.
    # n_jobs=-1 paraleliza por árbol; cada árbol recibe su semilla derivada de random_state,
    # así que el resultado no depende de cuántos núcleos haya.
    rf = RandomForestClassifier(**params, random_state=semilla, n_jobs=-1)
    return rf.fit(X, y)


def score_rf(rf: RandomForestClassifier, X) -> np.ndarray:
    """Probabilidad del RF solo, determinista.

    Con n_jobs>1, sklearn suma las probabilidades de los árboles a medida que terminan los
    threads: el orden de la suma cambia y, como la suma en punto flotante no es asociativa,
    el resultado difiere en ~1e-16 entre llamadas (medido: 5 llamadas, 5 huellas distintas).
    Con empates de score eso puede cambiar el desempate y la ganancia. Con un solo thread
    el orden es fijo. Cuesta unos segundos más.
    """
    n_jobs = rf.n_jobs
    rf.n_jobs = 1
    try:
        return rf.predict_proba(X)[:, 1]
    finally:
        rf.n_jobs = n_jobs


def hojas(rf: RandomForestClassifier, X) -> np.ndarray:
    # apply sí es determinista en paralelo: cada árbol escribe su propia columna de enteros.
    """Id de la hoja (nodo) en la que cae cada fila, en cada árbol: matriz filas × árboles."""
    return rf.apply(X)


def ajustar_codificador(hojas_ajuste: np.ndarray) -> OneHotEncoder:
    """One-hot por árbol, aprendido en el mes de ajuste de la LR.

    handle_unknown="ignore": si en otro mes una fila cae en una hoja que no apareció en el
    mes de ajuste, esa columna simplemente no existe para la LR (queda toda en cero). Es
    equivalente a darle peso 0 a una hoja de la que la LR no aprendió nada.
    """
    cod = OneHotEncoder(handle_unknown="ignore", sparse_output=True, dtype=np.float64)
    return cod.fit(hojas_ajuste)


def entrenar_lr(X_hojas, y, C: float, fijos: dict) -> LogisticRegression:
    # C = 1/λ: más chico es más regularización. Sin semilla: lbfgs no usa azar.
    return LogisticRegression(C=C, **fijos).fit(X_hojas, y)


def entrenar_lgbm(X, y, params: dict, rondas: int, semilla: int) -> lgb.Booster:
    """Generador GBDT (la versión del paper). La semilla fija el bagging y el feature_fraction."""
    return lgb.train({**params, "seed": semilla}, lgb.Dataset(X, label=y), num_boost_round=rondas)


def hojas_lgbm(booster: lgb.Booster, X) -> np.ndarray:
    """Índice de hoja (0..num_leaves-1) de cada fila en cada árbol: filas × rondas."""
    return booster.predict(X, pred_leaf=True)


def hojas_por_arbol(rf: RandomForestClassifier) -> np.ndarray:
    """Cantidad de hojas de cada árbol: suma = ancho máximo del one-hot."""
    return np.array([est.tree_.n_leaves for est in rf.estimators_])
