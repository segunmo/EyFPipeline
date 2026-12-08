"""Etapa `optuna_multiclase` (T8): busca con Optuna los hiperparámetros y la forma de entrenar de la
multiclase (`mc_9s`, ADR 0026). Diseño: docs/superpowers/specs/2026-12-08-t8-optuna-multiclase-design.md.

Por qué: la multiclase usa los hiperparámetros del base binario (los eligió el Optuna de Pedro para
otra tarea) y el peso de las BAJA_1 (0,5) y la fracción de CONTINUA (20 %) se copiaron de Emmanuel
Valdez sin probar otros valores. Acá se buscan los ocho juntos.

Cómo (el enfoque C del diseño):
1. Búsqueda: cada trial entrena UNA vez (semilla SEMILLA_BUSQUEDA) con 201903–08 y corta cuando la
   ganancia en 201909 deja de mejorar (corte temprano de LightGBM). El trial 0 es la receta de hoy.
2. Desempate: con una sola semilla el ruido es de ±3 M por mes, así que el mejor trial puede ser
   el que tuvo suerte. Los N_DESEMPATE mejores (más el trial 0) se re-entrenan con otras 3
   semillas y gana el mejor promedio de los 3 modelos en 201909.
3. Límite de tiempo: cada trial mide cuánto tarda su modelo en puntuar 201909 y lo divide por lo
   que tarda un modelo de mc_lgbm@v1 en la MISMA VM. Si pasa de LIMITE_TIEMPO, Optuna lo trata
   como una restricción incumplida y no va al desempate: un modelo más grande haría `puntuar`
   más lento en producción (ADR 0018).
201910 NO entra a esta etapa: queda limpio para la comparación final con `comparar_2019`.

Salida en <datos>/fabrica/optuna_multiclase/: estudio.db (Optuna, se sube después de cada trial:
un corte del spot no pierde nada), trials.csv, desempate/ y resumen.json, con la receta ganadora
lista para copiar a referencia/recetas_2019.json (a mano, con commit: la etapa no toca el repo).

Correr: python -m fabrica optuna_multiclase [--trials N] [--rondas-max N]   (los dos, para pruebas)
"""
import json

import numpy as np
import optuna
import pandas as pd

from comun import config
from comun.ganancia import ganancia_acumulada
from fabrica import comparar_2019 as comparar
from pipeline.estrategias.multiclase_lgbm import a_probabilidad

N_TRIALS = 60
N_DESEMPATE = 5
LIMITE_TIEMPO = 1.3          # veces el tiempo de puntuar de un modelo de mc_lgbm@v1
RONDAS_MAX = 5000
PARADA = 300                 # rondas sin mejorar la ganancia en 201909 antes de cortar
SEMILLA_BUSQUEDA = config.SEMILLAS_BASE[0]
SEMILLAS_DESEMPATE = config.SEMILLAS_BASE[1:4]  # distintas de la de búsqueda: no premian la suerte
CARPETA = "fabrica/optuna_multiclase/"
RECETA_BASE = "multiclase"

# Los rangos del diseño. Los de LightGBM salen del Optuna de Pedro, con dos cambios: el hessiano
# mínimo se abre hacia abajo (en multiclase los hessianos por clase son más chicos) y el bagging no
# baja de 0,3 (el submuestreo ya deja pocas filas). La fracción de CONTINUA llega hasta 0,5: con
# todas las filas un trial puede pasar la hora (3 árboles por ronda).
ESPACIO = {
    "learning_rate": (0.01, 0.05, True),
    "num_leaves": (16, 128, True),
    "feature_fraction": (0.2, 0.5, False),
    "bagging_fraction": (0.3, 1.0, False),
    "min_gain_to_split": (0.01, 0.85, False),
    "min_sum_hessian_in_leaf": (0.1, 150.0, True),
    "peso_baja1": (0.1, 1.0, False),
    "continua_conservada": (0.05, 0.5, True),
}
ENTRENAMIENTO = ("peso_baja1", "continua_conservada")  # van a `entrenamiento`, no a los params


def _receta_base() -> dict:
    return json.loads(comparar.RECETAS.read_text())["recetas"][RECETA_BASE]


def receta_del_trial(trial: optuna.Trial) -> dict:
    """La receta (forma de recetas_2019.json, sin `rondas`) con los valores que propone el trial.
    Lo que no está en ESPACIO queda como en la receta multiclase de hoy."""
    base = _receta_base()
    v = {}
    for nombre, (bajo, alto, log) in ESPACIO.items():
        sugerir = trial.suggest_int if isinstance(bajo, int) else trial.suggest_float
        v[nombre] = sugerir(nombre, bajo, alto, log=log)
        # Optuna solo avisa si un valor fijado a mano (trial encolado o FixedTrial) cae fuera del
        # rango: acá falla, para que ningún trial salga del espacio del diseño.
        if not bajo <= v[nombre] <= alto:
            raise ValueError(f"{nombre}={v[nombre]} fuera del rango [{bajo}, {alto}]")
    params = base["params"] | {k: x for k, x in v.items() if k not in ENTRENAMIENTO} \
        | {"objective": "multiclass", "num_class": 3}
    entrenamiento = base["entrenamiento"] | {k: v[k] for k in ENTRENAMIENTO}
    return {"modelo": base["modelo"], "params": params, "entrenamiento": entrenamiento}


def valores_actuales() -> dict[str, float]:
    """Los valores de la receta multiclase de hoy, con los nombres de ESPACIO (para el trial 0)."""
    base = _receta_base()
    return {k: (base["entrenamiento"][k] if k in ENTRENAMIENTO else base["params"][k]) for k in ESPACIO}


def feval_ganancia(clase: pd.Series, q: float):
    """`feval` de LightGBM: la ganancia máxima de 201909 con el puntaje de producción
    (P(BAJA_1) + P(BAJA_2) corregida por el submuestreo `q`, la misma `a_probabilidad`)."""
    clase = clase.to_numpy()

    def feval(preds, _datos):
        return "ganancia", float(ganancia_acumulada(clase, a_probabilidad(preds, q)).max()), True
    return feval
