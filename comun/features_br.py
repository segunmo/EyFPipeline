"""FE Bayesian Ridge v4 (ADR 0023), portado de experimentos/bayesian_ridge/fe_bayesian_ridge_v4.py.

Por qué un port y no el script de Pedro: el script AJUSTA el imputador (unos 20 min) y arma el
dataset de entrenamiento; producción solo tiene que aplicar el imputador ya ajustado
(`imputador.joblib`, publicado en el catálogo con los modelos) a un mes nuevo, y nunca
reajustarlo: si no, las features dejarían de ser las del entrenamiento.

Qué hace, en dos partes:
1. `imputar_mes` (un mes por vez; el paso `imputar` de producción guarda el resultado):
   - las mismas correcciones que el FE base (comun/features.py) y, además, el código de
     vencimiento -2914909 pasa a NULL (clean_special_dates del original);
   - una marca `<col>_missing` por predictor, calculada ANTES de imputar;
   - imputa: 136 numéricas con el IterativeImputer(BayesianRidge) del artefacto (escaladas con
     su StandardScaler y recortadas al min/max de train), y binarias, fechas y categóricas con
     los rellenos fijos del artefacto. Los valores observados no cambian.
   El imputador trabaja fila por fila con parámetros fijos: imputar un mes solo o con toda la
   historia da lo mismo. Por eso se guarda cada mes imputado y no se recalcula (ADR 0023).
2. `calcular_features_br`: sobre la historia imputada, la MISMA lógica SQL del FE base (negocio,
   macro, lags, deltas, hist_*), sin volver a corregir, más una marca de faltante por cada
   columna derivada. Resultado: las 3.026 columnas de experimentos/bayesian_ridge/ensamble.json,
   en el mismo orden.

Qué NO se porta: el ajuste del imputador, el piloto y la auditoría (integridad.json, CSV).
"""
import duckdb
import joblib
import numpy as np
import pandas as pd

from comun import features as fe
from comun.features import KEYS, field, qi

FE_VERSION = "bayesian-ridge-v4"
# El artefacto que este FE necesita del catálogo (va junto con los modelos de br_lgbm).
ARCHIVO_IMPUTADOR = "imputador.joblib"
# Original: EXPIRY_COLUMNS. Sus códigos inválidos vienen en el artefacto (-2914909).
EXPIRY_COLUMNS = ('Visa_Fvencimiento', 'Master_Fvencimiento')


def cargar_imputador(ruta) -> dict:
    """Carga el artefacto y verifica que sea uno que este port sabe aplicar.

    Ojo: es un pickle, y cargarlo ejecuta código. Producción solo lo carga desde el bucket de
    modelos y después de verificar su sha256 contra el manifiesto (ADR 0023).
    """
    art = joblib.load(ruta)
    if art.get('inicio_mora_policy') != 'median' or art.get('sin_observaciones_train'):
        # Las otras políticas del original (preserve, columnas vacías en train) no están portadas.
        raise ValueError('imputador con una política que el port no implementa')
    if art['imputer'] is None or len(art['columnas_regresion']) != art['imputer'].n_features_in_:
        raise ValueError('imputador sin columnas de regresión coherentes')
    art['imputer'].verbose = 0  # el original lo dejó en 1: una línea por mes en el log, sin datos útiles
    return art


def _corregido(cols, codigos) -> str:
    """Expresiones del mes corregido: correcciones del FE base + vencimientos inválidos a NULL."""
    lista = ', '.join(str(int(c)) for c in codigos)
    expresiones = []
    for c, _ in cols:
        e = fe.corrected_expression(c)
        if c in EXPIRY_COLUMNS and lista:
            e = f'CASE WHEN {field("r", c)} IN ({lista}) THEN NULL ELSE {field("r", c)} END'
        expresiones.append(f'{e} AS {qi(c)}')
    return ', '.join(expresiones)


def imputar_mes(con: duckdb.DuckDBPyConnection, tabla: str, mes: int, art: dict) -> pd.DataFrame:
    """El mes `mes` de `tabla` (claves + predictores crudos), corregido, marcado e imputado.

    Columnas: las de la tabla en su orden y después `<col>_missing` por cada predictor (como
    impute_originals del original). Filas ordenadas por numero_de_cliente.
    """
    fuente, cols = fe._fuente(con, tabla)
    nombres = [c for c, _ in cols]
    tipos = dict(cols)
    regresion = list(art['columnas_regresion'])
    rellenos = art['rellenos_constantes_y_categorias']
    faltan = sorted((set(regresion) | set(rellenos)) - set(nombres))
    if faltan:
        raise ValueError(f'faltan columnas que el imputador necesita: {faltan[:5]}')
    predictores = [c for c in nombres if c not in KEYS]
    con.execute(f'CREATE OR REPLACE TEMP TABLE corregido AS SELECT {_corregido(cols, art["codigos_vencimiento_invalidos"])} '
                f'FROM {fuente} r WHERE r.foto_mes = {int(mes)}')

    # Numéricas: escalar → IterativeImputer → desescalar (lo mismo que el original, mes por mes).
    marco = con.execute(f'SELECT numero_de_cliente, foto_mes, {", ".join(qi(c) for c in regresion)} '
                        f'FROM corregido ORDER BY numero_de_cliente').fetchdf()
    matriz = marco[regresion].to_numpy(dtype=np.float64, na_value=np.nan)
    faltantes = np.isnan(matriz)
    scaler = art['scaler']
    completa = scaler.inverse_transform(art['imputer'].transform(scaler.transform(matriz)))
    bajo, alto = np.asarray(art['limites_min_train']), np.asarray(art['limites_max_train'])
    # Solo se recortan los imputados, nunca los observados (aunque estén fuera del rango de train).
    recortada = np.clip(completa, bajo, alto)
    completa[faltantes] = recortada[faltantes]
    predicciones = pd.concat([marco[list(KEYS)].reset_index(drop=True),
                              pd.DataFrame(completa, columns=regresion)], axis=1)
    if not np.isfinite(completa[faltantes]).all():
        raise ValueError(f'{mes}: el imputador dejó valores no finitos')

    expresiones = []
    for c in nombres:
        if c in regresion:
            e = f'COALESCE({field("r", c)}, {field("p", c)})'
        elif c in rellenos:
            # El relleno viene del artefacto (número): se castea al tipo de la columna.
            e = f'COALESCE({field("r", c)}, CAST({float(rellenos[c])!r} AS {tipos[c]}))'
        else:
            e = field('r', c)
        expresiones.append(f'{e} AS {qi(c)}')
    marcas = [f'CAST({field("r", c)} IS NULL AS UTINYINT) AS {qi(fe.marca_name(c))}' for c in predictores]
    con.register('predicciones_mes', predicciones)
    try:
        df = con.execute(f'SELECT {", ".join(expresiones + marcas)} FROM corregido r '
                         f'JOIN predicciones_mes p USING (numero_de_cliente, foto_mes) '
                         f'ORDER BY numero_de_cliente').to_arrow_table().to_pandas()
    finally:
        con.unregister('predicciones_mes')
        con.execute('DROP TABLE corregido')
    sin_imputar = [c for c in predictores if df[c].isna().any()]
    if sin_imputar:
        raise ValueError(f'{mes}: quedaron nulos sin imputar en {sin_imputar[:5]}')
    return df


def calcular_features_br(con: duckdb.DuckDBPyConnection, tabla: str, meses: list[int]) -> pd.DataFrame:
    """Features Bayesian Ridge de `meses`, ordenadas por (foto_mes, numero_de_cliente).

    `tabla`: la historia IMPUTADA (salida de imputar_mes) con todos los meses desde 201901 hasta
    el último pedido, como en comun.features.calcular_features.
    """
    meses = sorted({fe.sumar_meses(m, 0) for m in meses})  # valida yyyymm
    fuente, cols = fe._fuente(con, tabla)
    marcas = {c for c, _ in cols if c.endswith('_missing')}
    # Las marcas pasan tal cual: no son predictores numéricos que reciban lags ni hist_*.
    numeric = [c for c in fe._numericas(cols) if c not in marcas]
    necesarios = fe._verificar_historia(con, tabla, meses)
    sql = fe._sql_features(fuente, cols, numeric, necesarios, meses, corregir=False, marcas=True)
    df = con.execute(sql).to_arrow_table().to_pandas()
    if df.duplicated(list(KEYS)).any():
        raise ValueError('clave (numero_de_cliente, foto_mes) duplicada en la historia imputada')
    return df
