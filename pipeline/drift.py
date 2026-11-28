"""Drift: ¿los datos del mes se parecen a los de entrenamiento? (PSI, Population Stability Index).

PSI = Σ (actual% − ref%) · ln(actual% / ref%) sobre bins de cuantiles de la referencia.
Regla de uso habitual: < 0,1 estable; 0,1–0,25 cambio moderado; > 0,25 cambio fuerte.
Los nulos van a un bin propio: que una variable pase a venir vacía también es drift.
Se puede calcular apenas llega el mes, sin esperar la clase.
"""
import numpy as np
import pandas as pd

SUAVIZADO = 1e-4  # evita ln(0) cuando un bin queda vacío en uno de los dos lados


def _proporciones(x: np.ndarray, bordes: np.ndarray) -> np.ndarray:
    nulos = np.isnan(x)
    conteos = np.bincount(np.searchsorted(bordes, x[~nulos], side="right"), minlength=len(bordes) + 1)
    total = np.r_[conteos, nulos.sum()] / max(len(x), 1)
    return np.maximum(total, SUAVIZADO)


def psi(referencia: np.ndarray, actual: np.ndarray, n_bins: int = 10) -> float:
    ref = np.asarray(referencia, dtype=np.float64)
    act = np.asarray(actual, dtype=np.float64)
    validos = ref[~np.isnan(ref)]
    # bordes internos = cuantiles de la referencia (sin repetidos: variables con pocos valores)
    bordes = np.unique(np.quantile(validos, np.linspace(0, 1, n_bins + 1)[1:-1])) if len(validos) else np.array([])
    p_ref, p_act = _proporciones(ref, bordes), _proporciones(act, bordes)
    return float(np.sum((p_act - p_ref) * np.log(p_act / p_ref)))


def tabla_drift(referencia: pd.DataFrame, actual: pd.DataFrame, columnas: list[str]) -> pd.DataFrame:
    filas = [(c, psi(referencia[c].to_numpy(dtype=float), actual[c].to_numpy(dtype=float)),
              float(referencia[c].isna().mean()), float(actual[c].isna().mean())) for c in columnas]
    t = pd.DataFrame(filas, columns=["variable", "psi", "nulos_ref", "nulos_actual"])
    return t.sort_values("psi", ascending=False, kind="stable").reset_index(drop=True)
