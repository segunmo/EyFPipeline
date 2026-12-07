"""FE del equipo v2 (ADR 0019), portado de experimentos/base/fe_base.py (el baseline de Pedro).

Por qué un solo módulo: los 9 LightGBM del equipo se entrenaron con la salida de ese FE, y
producción tiene que calcular EXACTAMENTE las mismas columnas (las 1.514 de
experimentos/base/ensamble.json, en el mismo orden) con el mismo código que la fábrica.

Qué hace (como el original, en una sola consulta):
1. Correcciones: anula ceros y valores rotos en los meses de 2019 que la cátedra señaló y
   cambia el signo de mactivos_margen en TODOS los meses (incluido 2020). Iguales al v1.
2. Negocio: seis variables nuevas (sumas y ratios de payroll, préstamos y saldos), sobre los
   valores ya corregidos.
3. Macro: diez indicadores por mes (comun/macro.py), unidos por el mismo foto_mes.
4. Por cada predictor numérico (original, negocio y macro), en este orden:
   - _lag_1, _delta_1, _lag_2, _delta_2: el valor del MISMO cliente en el mes calendario m−n
     (si falta la fila, NULL); el delta es actual − lag en DOUBLE y propaga NULL.
   - _hist_max, _hist_min, _hist_media, _hist_pendiente: sobre TODA la historia del cliente
     hasta el mes actual inclusive (nunca meses futuros), ignorando nulos. La pendiente es la
     de una OLS del valor contra el índice de mes, y es NULL con menos de dos valores.

Por eso un mes m necesita la historia completa desde 201901 (no solo m−2 y m−1), y el FE falla
si falta un mes del medio: los hist_* saldrían distintos sin avisar.

Qué NO se porta: la auditoría y las exportaciones del original (integridad.json, CSV, PKL) y el
manejo de la clase (producción no la tiene).
"""
import hashlib

import duckdb
import numpy as np
import pandas as pd

from comun import config
from comun.macro import MACRO_COLUMNS, MACRO_DATA
from comun.meses import PRIMER_MES, sumar_meses

FE_VERSION = "equipo-v2"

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
# Original: BUSINESS_INPUTS y BUSINESS_COLUMNS (el nombre c_payrroll, con doble r, es el del modelo).
BUSINESS_INPUTS = (
    'cpayroll_trx', 'cpayroll2_trx', 'mpayroll', 'mpayroll2',
    'mprestamos_personales', 'mprestamos_prendarios', 'mprestamos_hipotecarios',
    'mpasivos_margen', 'mactivos_margen', 'mcuentas_saldo',
)
BUSINESS_COLUMNS = ('c_payrroll', 'm_payroll', 'm_prestamos', 'balance_net',
                    'ratio_prestamos_payroll', 'ratio_saldo_payroll')
# Original: NUMERIC_TYPES (+ DECIMAL). Solo estos tipos reciben las transformaciones temporales.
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


def nullable_sum(columns, alias='c') -> str:
    """Suma de lo que haya; NULL solo si todos los componentes son NULL (original: nullable_sum)."""
    values = [f'CAST({field(alias, c)} AS DOUBLE)' for c in columns]
    all_null = ' AND '.join(f'{v} IS NULL' for v in values)
    total = ' + '.join(f'COALESCE({v}, 0.0)' for v in values)
    return f'CASE WHEN {all_null} THEN NULL ELSE {total} END'


def business_expressions(alias='c') -> dict[str, str]:
    """Las cuatro variables de negocio que no son ratios (original: business_expressions)."""
    return {
        'c_payrroll': nullable_sum(('cpayroll_trx', 'cpayroll2_trx'), alias),
        'm_payroll': nullable_sum(('mpayroll', 'mpayroll2'), alias),
        'm_prestamos': nullable_sum(('mprestamos_personales', 'mprestamos_prendarios', 'mprestamos_hipotecarios'), alias),
        'balance_net': f'CAST({field(alias, "mpasivos_margen")} AS DOUBLE) - CAST({field(alias, "mactivos_margen")} AS DOUBLE)',
    }


def ratio_expressions(alias='n') -> dict[str, str]:
    """Ratios sobre m_payroll; NULL si el payroll es 0 o NULL (original: ratio_expressions)."""
    return {name: f'CAST({field(alias, numerator)} AS DOUBLE) / NULLIF({field(alias, "m_payroll")}, 0.0)'
            for name, numerator in (('ratio_prestamos_payroll', 'm_prestamos'),
                                    ('ratio_saldo_payroll', 'mcuentas_saldo'))}


def lag_name(col, n) -> str:
    return f'{col}_lag_{n}'  # original: lag_name


def delta_name(col, n) -> str:
    return f'{col}_delta_{n}'  # original: delta_name


def history_name(col, statistic) -> str:
    return f'{col}_hist_{statistic}'  # original: history_name


def _fuente(con, tabla) -> tuple[str, list[tuple[str, str]]]:
    """Relación SQL a leer y sus (columna, tipo) en orden; un VARCHAR todo nulo pasa a DOUBLE.

    Original (import_and_validate): un predictor vacío no permite inferir tipo y se trata como
    numérico. Sin esto, un CSV con una columna toda vacía la dejaría sin transformaciones.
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
    """Predictores originales que reciben transformaciones; verifica lo que el FE necesita."""
    nombres = [c for c, _ in cols]
    faltan = sorted({*KEYS, *CORRECTION_COLUMNS, *BUSINESS_INPUTS} - set(nombres))
    if faltan:
        raise ValueError(f'faltan columnas requeridas por el FE: {faltan}')
    numeric = [c for c, t in cols if c not in KEYS and _es_numerica(t)]
    no_numericas = sorted({*CORRECTION_COLUMNS, *BUSINESS_INPUTS} - set(numeric))
    if no_numericas:
        raise ValueError(f'columnas de corrección o de negocio no numéricas: {no_numericas}')
    return numeric


def _verificar_historia(con, tabla, meses) -> list[int]:
    """Devuelve los meses que hay que leer (de 201901 al último pedido) y falla si falta alguno.

    Los hist_* usan toda la historia: sin un mes del medio saldrían distintos para todos sin
    avisar, y el modelo puntuaría con features que no son las del entrenamiento. Tampoco puede
    faltar el macro de ningún mes que se lea.
    """
    necesarios, m = [], PRIMER_MES
    while m <= max(meses):
        necesarios.append(m)
        m = sumar_meses(m, 1)
    hay = {r[0] for r in con.execute(f'SELECT DISTINCT foto_mes FROM {qi(tabla)}').fetchall()}
    faltan = [m for m in necesarios if m not in hay]
    if faltan:
        raise ValueError(f'la historia no tiene los meses {faltan} (se pidieron {list(meses)}; '
                         f'los hist_* necesitan todo desde {PRIMER_MES})')
    con_macro = {fila[0] for fila in MACRO_DATA}
    sin_macro = [m for m in necesarios if m not in con_macro]
    if sin_macro:
        raise ValueError(f'no hay datos macro para {sin_macro} (comun/macro.py cubre '
                         f'{MACRO_DATA[0][0]}–{MACRO_DATA[-1][0]})')
    return necesarios


def _sql_macro() -> str:
    """La tabla macro como VALUES, en DOUBLE (el original la crea con columnas DOUBLE)."""
    filas = ', '.join('(' + ', '.join(map(str, fila)) + ')' for fila in MACRO_DATA)
    columnas = ', '.join(qi(c) for c in ('foto_mes', *MACRO_COLUMNS))
    casts = ', '.join(f'CAST({qi(c)} AS DOUBLE) AS {qi(c)}' for c in MACRO_COLUMNS)
    return f'SELECT CAST(foto_mes AS INTEGER) AS foto_mes, {casts} FROM (VALUES {filas}) AS t({columnas})'


def _temporales(col) -> list[str]:
    """Las 8 transformaciones de un predictor, en el orden del original (create_features)."""
    actual = field('c', col)
    expresiones = []
    for n in (1, 2):
        past = field(f'p{n}', col)
        expresiones += [f'{past} AS {qi(lag_name(col, n))}',
                        f'CAST({actual} AS DOUBLE) - CAST({past} AS DOUBLE) AS {qi(delta_name(col, n))}']
    for stat, func in (('max', 'MAX'), ('min', 'MIN'), ('media', 'AVG')):
        expresiones.append(f'{func}({actual}) OVER hist AS {qi(history_name(col, stat))}')
    # Restar una constante al índice de mes no cambia la pendiente (como el original).
    expresiones.append(f'CASE WHEN COUNT({actual}) OVER hist >= 2 THEN '
                       f'REGR_SLOPE(CAST({actual} AS DOUBLE), {month_index("c")} - 24000) OVER hist '
                       f'END AS {qi(history_name(col, "pendiente"))}')
    return expresiones


def marca_name(col) -> str:
    """Marca de faltante del FE Bayesian Ridge (comun/features_br.py): 1 si `col` es NULL."""
    return f'{col}_missing'


def derivadas(numeric) -> list[str]:
    """Columnas que agrega el FE sobre las originales, en orden: negocio, macro y temporales."""
    nombres = [*BUSINESS_COLUMNS, *MACRO_COLUMNS]
    for col in [*numeric, *BUSINESS_COLUMNS, *MACRO_COLUMNS]:
        nombres += [lag_name(col, 1), delta_name(col, 1), lag_name(col, 2), delta_name(col, 2),
                    *(history_name(col, s) for s in ('max', 'min', 'media', 'pendiente'))]
    return nombres


def _sql_features(fuente, cols, numeric, necesarios, meses, corregir=True, marcas=False) -> str:
    """El SELECT del original (correct → enrich → create_features) en una sola consulta.

    Orden de columnas (el de ensamble.json): las originales, las 6 de negocio, las 10 macro y,
    por cada predictor numérico en ese orden, sus 8 transformaciones. La ventana `hist` va de la
    primera fila del cliente hasta la actual: nunca ve meses futuros.

    Para el FE Bayesian Ridge (ADR 0023), que usa esta misma lógica sobre la historia imputada:
    `corregir=False` porque esa historia ya viene corregida (corregir dos veces daría vuelta dos
    veces el signo de mactivos_margen) y `marcas=True` agrega al final una marca de faltante por
    cada columna derivada (flag_derived_and_keep_all del original).
    """
    if corregir:
        corregido = ', '.join(f'{corrected_expression(c)} AS {qi(c)}' for c, _ in cols)
    else:
        corregido = ', '.join(field('r', c) for c, _ in cols)
    negocio = ', '.join(f'{e} AS {qi(n)}' for n, e in business_expressions('c').items())
    ratios = ', '.join(f'{e} AS {qi(n)}' for n, e in ratio_expressions('n').items())
    macro = ', '.join(field('m', c) for c in MACRO_COLUMNS)  # DESVÍO D10: ver docs/DESVIOS_BASELINE.md
    lista = ', '.join(map(str, necesarios))  # son int validados por sumar_meses
    base = [c for c, _ in cols] + [*BUSINESS_COLUMNS, *MACRO_COLUMNS]
    expresiones = [field('c', c) for c in base]
    for col in [*numeric, *BUSINESS_COLUMNS, *MACRO_COLUMNS]:
        expresiones += _temporales(col)  # DESVÍO D10: 8 transformaciones, con hist_* (ver DESVIOS)
    joins = ' '.join(f'LEFT JOIN base p{n} ON c.numero_de_cliente = p{n}.numero_de_cliente '
                     f'AND {month_index(f"p{n}")} = {month_index("c")} - {n}' for n in (1, 2))
    extra = ''
    if marcas:
        extra = ''.join(f', CAST({qi(c)} IS NULL AS UTINYINT) AS {qi(marca_name(c))}'
                        for c in derivadas(numeric))
    return (f'WITH corregido AS (SELECT {corregido} FROM {fuente} r WHERE r.foto_mes IN ({lista})), '
            f'n AS (SELECT c.*, {negocio} FROM corregido c), '
            f'macro AS ({_sql_macro()}), '
            f'base AS (SELECT n.*, {ratios}, {macro} FROM n LEFT JOIN macro m USING (foto_mes)), '
            f'todo AS (SELECT {", ".join(expresiones)} FROM base c {joins} '
            f'WINDOW hist AS (PARTITION BY c.numero_de_cliente ORDER BY c.foto_mes '
            f'ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)) '
            f'SELECT *{extra} FROM todo WHERE foto_mes IN ({", ".join(map(str, meses))}) '
            f'ORDER BY foto_mes, numero_de_cliente')


def calcular_features(con: duckdb.DuckDBPyConnection, tabla: str, meses: list[int]) -> pd.DataFrame:
    """Features del equipo para `meses`, ordenadas por (foto_mes, numero_de_cliente).

    `tabla`: tabla o vista de DuckDB con claves + predictores crudos (sin clase), con TODOS los
    meses desde 201901 hasta el último pedido (los hist_* los necesitan). No excluye 2020 y no
    toca ninguna clase.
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


def huellas_columnas(df: pd.DataFrame) -> dict[str, str]:
    """sha256 de cada columna, como float64 (los NaN, todos iguales). Dos corridas con el mismo
    FE y los mismos datos tienen que dar las mismas huellas: si una difiere, ahí está la diferencia."""
    huellas = {}
    for c in df.columns:
        x = np.array(df[c].to_numpy(dtype="float64", na_value=np.nan))  # copia: se modifica abajo
        x[np.isnan(x)] = np.nan  # un solo patrón de bits para NaN
        huellas[c] = hashlib.sha256(x.tobytes()).hexdigest()
    return huellas
