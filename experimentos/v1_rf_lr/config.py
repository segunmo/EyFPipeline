"""Configuración de la variante 1: hojas de árboles → one-hot → regresión logística (He et al. 2014).

DESARROLLO: todo se evalúa en 201908 (AUC para elegir C, curva de ganancia para el corte).
El calendario del FINAL (201910) todavía no está confirmado: no está acá a propósito.

Hay dos REPARTOS de los meses 201903–06 entre el generador de árboles y la LR. Es un eje del
experimento: se corren los dos y se comparan en agosto.
- "separado": generador 03–05, LR 06. La LR aprende en un mes que el generador no vio, así
  que no hay reuso de filas. Pero la LR tiene ~1.250 bajas.
- "mismos": generador y LR con 03–06, el mismo calendario que el baseline. La LR tiene ~5.000
  bajas, pero aprende sobre hojas armadas con esas mismas filas (reuso del train). Eso NO infla
  la evaluación (agosto no lo ve nadie): si daña, se ve como peor rendimiento en 201908.
Por qué no 201907: al predecir agosto, el último mes con clase conocida es junio (BAJA_2 de
julio se sabe recién en septiembre). Por eso el baseline también salta de 06 a 08.
"""
MES_SELECCION = 201908
REPARTOS = {
    "separado": {"generador": [201903, 201904, 201905], "lr": [201906]},
    "mismos": {"generador": [201903, 201904, 201905, 201906], "lr": [201903, 201904, 201905, 201906]},
}

# --- Generadores RF ---------------------------------------------------------------
# Se cambia UN solo eje, las hojas por árbol; todo lo demás queda igual.
# - 300 árboles: el punto de partida del compañero de otro equipo.
# - max_features="sqrt" (≈27 de 762 por split): el default de sklearn para clasificación;
#   decorrelaciona los árboles.
# - min_samples_leaf=200: ninguna hoja con menos de 200 filas del train del generador.
# - max_leaf_nodes crece el árbol best-first (primero el nodo que más mejora), como
#   num_leaves en LightGBM: es la definición de "12 hojas" del paper.
# - Faltantes: NaN. sklearn ≥ 1.4 los resuelve en cada split; no se imputa.
_RF_COMUN = {"n_estimators": 300, "max_features": "sqrt", "min_samples_leaf": 200,
             "criterion": "gini", "bootstrap": True}
RF_CONFIGS = {
    "RF-12": {**_RF_COMUN, "max_leaf_nodes": 12},
    "RF-32": {**_RF_COMUN, "max_leaf_nodes": 32},
    "RF-109": {**_RF_COMUN, "max_depth": 10},  # la medida en el paso 3: ~109 hojas por árbol
}
RF_MEDICION = RF_CONFIGS["RF-109"]  # la del paso 3 (medir_costo.py)

# --- Generador LightGBM (la versión literal del paper) ------------------------------
# Ver docs/v1_lgbm_hojas_lr.md §4 para el porqué de cada valor.
LGBM_CONFIGS = {
    "LGBM-12": {
        "params": {
            "objective": "binary", "num_leaves": 12, "learning_rate": 0.05,
            "min_data_in_leaf": 200, "feature_fraction": 0.4, "bagging_fraction": 0.5,
            "bagging_freq": 1, "max_bin": 31, "is_unbalance": False,
            "deterministic": True, "force_row_wise": True, "verbose": -1,
        },
        # Rondas fijas: con early stopping en un mes de la LR, el generador vería sus etiquetas.
        "rondas": 500,
    },
}

# --- Regresión logística sobre las hojas --------------------------------------------
# - L2 (l1_ratio=0): reparte el peso entre hojas muy correlacionadas de forma estable.
# - lbfgs: acepta sparse, no usa azar (no necesita semilla), es determinista.
# - class_weight=None: la LR queda calibrada para la tasa real de bajas (lo que miden NE y
#   calibración); el ranking casi no depende del peso de clases.
LR_FIJOS = {"l1_ratio": 0.0, "solver": "lbfgs", "max_iter": 2000, "tol": 1e-4, "class_weight": None}
# sklearn minimiza C·Σ log loss + ½‖w‖²: la pérdida se SUMA sobre las filas, así que con
# >100.000 filas C=1 casi no regulariza. En el paso 3, C=1 sobreajustó (AUC 0,84 en agosto).
GRILLA_C = [1e-4, 3e-4, 1e-3, 3e-3, 1e-2, 3e-2, 1e-1, 1.0]
C_MEDICION = 1.0  # solo para medir costo en el paso 3

# --- Final en 201910 (decisión del alumno, 2026-11-20) --------------------------------
# Dos brazos, elegidos con el desarrollo en 201908, ANTES de mirar 201910:
# - A: el mejor híbrido con generador RF (la variante del equipo). RF-109, "mismos", C=0,003.
# - B: el mejor híbrido de todo el desarrollo por AUC. LGBM-12, "separado", C=0,01 (control:
#   ¿importa el generador?). Cuál va a la matriz común se decide después.
# Los meses son los del desarrollo DESPLAZADOS hasta 201908, como el baseline final (D4):
# al predecir octubre, el último mes con clase conocida es agosto. DESVÍO D9.
# El corte de agosto de cada brazo NO se escribe acá: final.py lo lee de desarrollo_metricas.csv.
MES_TEST = 201910
FINALES = {  # DESVÍO D9: ver docs/DESVIOS_BASELINE.md
    "A": {"generador": "RF-109", "reparto": "mismos", "C": 0.003,
          "generador_meses": [201903, 201904, 201905, 201906, 201907, 201908],
          "lr_meses": [201903, 201904, 201905, 201906, 201907, 201908]},
    "B": {"generador": "LGBM-12", "reparto": "separado", "C": 0.01,
          "generador_meses": [201903, 201904, 201905, 201906, 201907],
          "lr_meses": [201908]},
}
# El corte común de la matriz del equipo (las slides comparan todas las variantes a 4.000).
CORTE_COMUN = 4000
