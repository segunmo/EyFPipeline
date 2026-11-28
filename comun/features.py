"""FE del equipo (ADR 0009), portado de referencia/fe_duckdb/feature_engineering_duckdb.py.

Por qué un solo módulo: los 6 LightGBM del equipo se entrenaron con la salida de ese FE, y
producción tiene que calcular EXACTAMENTE las mismas columnas con el mismo código que la siembra.
El test de paridad (tests/test_features.py) compara esta salida con el parquet del equipo.

Qué hace, en dos pasos (como el original):
1. Correcciones: anula ceros y valores rotos en los meses de 2019 que la cátedra señaló y
   cambia el signo de mactivos_margen en TODOS los meses (incluido 2020).
2. Por cada predictor numérico: _lag_1, _delta_1, _lag_2, _delta_2. El lag es el valor ya
   corregido del MISMO cliente en el mes calendario exacto m−n (si falta la fila, NULL). El
   delta es actual − lag en DOUBLE y propaga NULL.

Qué NO se porta: la exclusión de 2020 (`retained`), porque producción puntúa meses de 2020;
el ajuste del target (acá no hay clase); y la maquinaria de auditoría/exportación.
"""
import duckdb
import pandas as pd

from comun import config
from comun.meses import PRIMER_MES, sumar_meses

FE_VERSION = "equipo-v1"

KEYS = (config.ID, config.MES)  # original: KEYS

# Original: ZERO_MONTHS. En estos meses un 0 es un dato roto (la cátedra lo avisó): pasa a NULL.
ZERO_MONTHS = {
    'mrentabilidad': (201905, 201910),
    'mrentabilidad_annual': (201905, 201910),
    'mcomisiones': (201905, 201910),
    'mpasivos_margen': (201905, 201910),
    'ctarjeta_visa_debitos_automaticos': (201904,),
    'mttarjeta_visa_debitos_automaticos': (201904,),
    'ccomisiones_otras': (201905, 201910),
    'mcomisiones_otras': (201905, 201910),
}
# Original: CLOSING_COLUMNS. Fechas de cierre <= 0 en 201904 y 201907 pasan a NULL.
CLOSING_COLUMNS = ('Master_fultimo_cierre', 'Visa_fultimo_cierre')
# Original: CORRECTION_COLUMNS. Tienen que existir y ser numéricas, o el FE no es el del equipo.
CORRECTION_COLUMNS = (*ZERO_MONTHS, 'mactivos_margen', 'chomebanking_transacciones', *CLOSING_COLUMNS)
# Original: NUMERIC_TYPES (+ DECIMAL). Solo estos tipos reciben lags y deltas.
NUMERIC_TYPES = {'TINYINT', 'SMALLINT', 'INTEGER', 'BIGINT', 'HUGEINT',
                 'UTINYINT', 'USMALLINT', 'UINTEGER', 'UBIGINT', 'UHUGEINT',
                 'FLOAT', 'DOUBLE', 'REAL'}


def opciones_csv(tipos: dict[str, str] | None = None, inferir: bool | None = None) -> str:
    """Opciones de read_csv del FE original (import_and_validate), sin el tipo de la clase.

    La siembra y la entrada mensual leen con esto para que los tipos sean los del equipo.
    Sin `tipos`: sample_size=-1 infiere el tipo mirando TODO el archivo (más lento, pero no
    adivina); sobre el crudo .gz completo reproduce esquema_entrada.csv columna por columna.
    Con `tipos` (columna → tipo DuckDB): se fijan todos y no se infiere nada. La siembra lo
    usa para no escanear el .gz dos veces y para que un mes suelto no cambie un tipo.
    Con `tipos` e `inferir=True`: se fijan esas columnas e infiere el resto (la entrada mensual,
    que puede traer columnas de menos o de más).
    """
    if inferir is None:
        inferir = tipos is None
    if tipos is None:
        tipos = {'numero_de_cliente': 'BIGINT', 'foto_mes': 'INTEGER'}
    muestreo = "sample_size=-1, auto_type_candidates=['BIGINT', 'DOUBLE', 'VARCHAR'], " if inferir else ""
    literal = "{" + ", ".join(f"'{c}': '{t}'" for c, t in tipos.items()) + "}"
    return (f"header=true, delim=',', {muestreo}types={literal}, "
            "nullstr=['', 'NA', 'NaN', 'nan', 'NULL', 'null'], ignore_errors=false")


def qi(name) -> str:
    """Identificador SQL entre comillas (original: qi)."""
    return '"' + str(name).replace('"', '""') + '"'


def field(alias, name) -> str:
    return f'{alias}.{qi(name)}'  # original: field


def month_index(alias) -> str:
    """yyyymm → meses consecutivos, para que m−1 de 202001 sea 201912 (original: month_index)."""
    m = field(alias, 'foto_mes')
    return f'(({m} // 100) * 12 + ({m} % 100))'


def correction_condition(col, alias='r') -> str:
    """Cuándo se anula `col` (original: correction_condition, copiada tal cual)."""
    v, m = field(alias, col), field(alias, 'foto_mes')
    if col in ZERO_MONTHS:
        months = ', '.join(map(str, ZERO_MONTHS[col]))
        return f'{m} IN ({months}) AND {v} = 0'
    if col == 'chomebanking_transacciones':
        return f'{m} BETWEEN 201905 AND 201909'
    if col in CLOSING_COLUMNS:
        return f'{m} IN (201904, 201907) AND {v} <= 0'
    if col == 'mactivos_margen':
        return f'{v} IS NOT NULL'
    raise KeyError(col)


def corrected_expression(col, alias='r') -> str:
    """Valor corregido de `col` (original: corrected_expression, copiada tal cual)."""
    v = field(alias, col)
    if col == 'mactivos_margen':
        return f'-CAST({v} AS DOUBLE)'  # el signo cambia en todos los meses
    if col in CORRECTION_COLUMNS:
        return f'CASE WHEN {correction_condition(col, alias)} THEN NULL ELSE {v} END'
    return v


def lag_name(col, n) -> str:
    return f'{col}_lag_{n}'  # original: lag_name


def delta_name(col, n) -> str:
    return f'{col}_delta_{n}'  # original: delta_name


def _fuente(con, tabla) -> tuple[str, list[tuple[str, str]]]:
    """Relación SQL a leer y sus (columna, tipo) en orden; un VARCHAR todo nulo pasa a DOUBLE.

    Original (import_and_validate): un predictor vacío no permite inferir tipo y se trata como
    numérico. Sin esto, un CSV con una columna toda vacía la dejaría sin lags.
    """
    cols, vacias = [], []
    for col, tipo, *_ in con.execute(f'DESCRIBE {qi(tabla)}').fetchall():
        if col not in KEYS and tipo == 'VARCHAR':
            if con.execute(f'SELECT count({qi(col)}) FROM {qi(tabla)}').fetchone()[0] == 0:
                tipo = 'DOUBLE'
                vacias.append(col)
        cols.append((col, tipo))
    if not vacias:
        return qi(tabla), cols
    casts = ', '.join(f'CAST({qi(c)} AS DOUBLE) AS {qi(c)}' for c in vacias)
    return f'(SELECT * REPLACE ({casts}) FROM {qi(tabla)})', cols


def _es_numerica(tipo) -> bool:
    return tipo in NUMERIC_TYPES or tipo.startswith('DECIMAL(')


def _numericas(cols) -> list[str]:
    """Predictores que reciben lags; verifica lo que el FE necesita (original: audit.check)."""
    nombres = [c for c, _ in cols]
    faltan = sorted({*KEYS, *CORRECTION_COLUMNS} - set(nombres))
    if faltan:
        raise ValueError(f'faltan columnas requeridas por el FE: {faltan}')
    numeric = [c for c, t in cols if c not in KEYS and _es_numerica(t)]
    no_numericas = sorted(set(CORRECTION_COLUMNS) - set(numeric))
    if no_numericas:
        raise ValueError(f'columnas de corrección no numéricas: {no_numericas}')
    return numeric


def _verificar_historia(con, tabla, meses) -> list[int]:
    """Devuelve los meses que hay que leer (m, m−1, m−2) y falla si falta alguno.

    Sin m−1 o m−2 los lags saldrían NULL en silencio para todos y el modelo puntuaría basura.
    Los meses anteriores a 201901 no existen en el dataset: ahí el NULL es el del original.
    """
    necesarios = sorted({sumar_meses(m, -n) for m in meses for n in (0, 1, 2)})
    hay = {r[0] for r in con.execute(f'SELECT DISTINCT foto_mes FROM {qi(tabla)}').fetchall()}
    faltan = [m for m in necesarios if m not in hay and (m in meses or m >= PRIMER_MES)]
    if faltan:
        raise ValueError(f'la historia no tiene los meses {faltan} (se pidieron {list(meses)})')
    return necesarios


def _sql_features(fuente, cols, numeric, necesarios, meses) -> str:
    """El SELECT de create_features del original, sin `retained` ni target.

    Orden de columnas (el del parquet del equipo): las originales y después, por cada
    predictor numérico en su orden, lag_1, delta_1, lag_2, delta_2 (`for n in (1, 2)`).
    """
    corregido = ', '.join(f'{corrected_expression(c)} AS {qi(c)}' for c, _ in cols)
    lista = ', '.join(map(str, necesarios))  # son int validados por sumar_meses
    expresiones = [field('c', c) for c, _ in cols]
    for col in numeric:
        for n in (1, 2):
            past = field(f'p{n}', col)
            expresiones += [f'{past} AS {qi(lag_name(col, n))}',
                            f'CAST({field("c", col)} AS DOUBLE) - CAST({past} AS DOUBLE) '
                            f'AS {qi(delta_name(col, n))}']
    joins = ' '.join(f'LEFT JOIN corregido p{n} ON c.numero_de_cliente = p{n}.numero_de_cliente '
                     f'AND {month_index(f"p{n}")} = {month_index("c")} - {n}' for n in (1, 2))
    return (f'WITH corregido AS (SELECT {corregido} FROM {fuente} r WHERE r.foto_mes IN ({lista})) '
            f'SELECT {", ".join(expresiones)} FROM corregido c {joins} '
            f'WHERE c.foto_mes IN ({", ".join(map(str, meses))}) '
            f'ORDER BY c.foto_mes, c.numero_de_cliente')


def calcular_features(con: duckdb.DuckDBPyConnection, tabla: str, meses: list[int]) -> pd.DataFrame:
    """Features del equipo para `meses`, ordenadas por (foto_mes, numero_de_cliente).

    `tabla`: tabla o vista de DuckDB con claves + predictores crudos (sin clase), que trae
    también m−1 y m−2 de cada mes pedido. No excluye 2020 y no toca ninguna clase.
    """
    meses = sorted({sumar_meses(m, 0) for m in meses})  # valida yyyymm
    fuente, cols = _fuente(con, tabla)
    numeric = _numericas(cols)
    necesarios = _verificar_historia(con, tabla, meses)
    sql = _sql_features(fuente, cols, numeric, necesarios, meses)
    # Arrow → pandas: la misma conversión que comun.datos.leer_meses usa para el parquet.
    df = con.execute(sql).to_arrow_table().to_pandas()
    if df.duplicated(list(KEYS)).any():
        raise ValueError('clave (numero_de_cliente, foto_mes) duplicada en la historia')
    return df
