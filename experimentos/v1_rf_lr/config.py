"""Configuración de la variante 1: hojas de RF → one-hot → regresión logística (He et al. 2014).

Calendario de DESARROLLO (HANDOFF §4.2):
- el RF se ajusta con 201903–201905;
- la LR se ajusta sobre las hojas de 201906, un mes que el RF no vio. Así la LR aprende
  pesos de hojas con filas que no se usaron para construir esas hojas, sin necesitar OOB;
- se elige (C, configuración del RF, corte) por AUC y ganancia en 201908.
El calendario del FINAL (201910) todavía no está confirmado: no está acá a propósito.
"""
MESES_RF = [201903, 201904, 201905]
MES_LR = 201906
MES_SELECCION = 201908

# RF de la MEDICIÓN de costo (paso 3). Es el punto de partida del compañero de otro equipo
# (../EyF/research/Baseline y features RF.html): 300 árboles, profundidad 10, ≥200 filas por hoja.
# - max_depth=10 acota las hojas a ≤ 2^10 = 1024 por árbol; min_samples_leaf=200 lo baja más.
#   Eso fija el ancho del one-hot (≈ árboles × hojas por árbol).
# - max_features="sqrt" (≈ 27 de 762 variables por split) es el default de sklearn para
#   clasificación: decorrelaciona los árboles, que es lo que hace a un RF un RF.
# - Faltantes: se dejan como NaN. sklearn ≥ 1.4 los maneja en el split (manda los NaN al lado
#   que más mejora el criterio), parecido a LightGBM. Así no hay que inventar una imputación.
RF_MEDICION = {
    "n_estimators": 300,
    "max_depth": 10,
    "min_samples_leaf": 200,
    "max_features": "sqrt",
    "criterion": "gini",
    "bootstrap": True,
}

# Regresión logística sobre las hojas:
# - L2 (l1_ratio=0): con one-hot hay miles de columnas muy correlacionadas (hojas hermanas de
#   árboles parecidos) y L2 reparte el peso entre ellas de forma estable.
# - lbfgs: acepta matrices sparse, no usa azar (no necesita semilla) y es determinista.
# - class_weight=None: la LR queda calibrada para la tasa real de bajas. Eso es lo que miden
#   NE y calibración. El ranking (AUC, ganancia) casi no depende del peso de clases.
# - max_iter alto: con cientos de miles de columnas, las 100 iteraciones por defecto pueden no
#   alcanzar. Se informa cuántas usó (n_iter_) para ver si convergió.
LR_FIJOS = {"l1_ratio": 0.0, "solver": "lbfgs", "max_iter": 2000, "tol": 1e-4, "class_weight": None}
C_MEDICION = 1.0  # solo para medir el costo; la grilla de C se propone después de medir
