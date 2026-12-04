#!/usr/bin/env python3
"""Negocio, macroeconomia e historial hasta el mes actual de Competencia 2 con DuckDB.

En JupyterLab (subir este archivo junto al notebook):
    %pip install duckdb "pandas>=2.0" pyarrow
    %run ./feature_engineering_duckdb.py

Entrada: /home/ds/buckets/b1/C2/datasets/competencia_02_202006.csv
Salidas: /home/ds/buckets/b1/C2/Pipeline/FE/

Cada predictor numerico (original, negocio y macro) recibe _lag_1, _lag_2,
_delta_1, _delta_2, _hist_max, _hist_min, _hist_media y _hist_pendiente.
Los lags buscan el mes calendario exacto del MISMO cliente. Los deltas son
actual - lag, en DOUBLE, y propagan NULL. Se usan valores ya corregidos.
Los agregados usan TODO el historial del cliente HASTA el mes actual INCLUSIVE,
sin meses futuros; la pendiente es OLS del valor contra el indice de mes calendario.
Se conservan todos los meses y el target intacto. Se excluyen ID, mes y target
de las transformaciones. Los indicadores estan hardcodeados: no se lee ningun
CSV macro ni Excel al ejecutar. Se asocian por el mismo foto_mes.

DuckDB trabaja en disco local temporal; no se coloca su base en el bucket.
--memory-limit limita el buffer manager de DuckDB, no toda la RAM del proceso.
El .pkl es un DataFrame de pandas convencional: su exportacion Y verificacion
requieren que el resultado completo quepa en RAM, una copia a la vez.
No usar --work-dir sobre un bucket; elegir disco local con espacio suficiente.

Referencias de API:
https://duckdb.org/docs/stable/data/csv/overview.html
https://duckdb.org/docs/stable/sql/statements/copy.html
https://duckdb.org/docs/stable/guides/performance/how_to_tune_workloads.html
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import gc
import hashlib
import importlib
import json
from pathlib import Path
import tempfile
import time


BASE_PATH = Path('/home/ds/buckets/b1/C2')
DEFAULT_INPUT = BASE_PATH / 'datasets' / 'competencia_02_202006.csv'
KEYS = ('numero_de_cliente', 'foto_mes')
TARGET = 'clase_ternaria'
BUSINESS_INPUTS = (
    'cpayroll_trx', 'cpayroll2_trx', 'mpayroll', 'mpayroll2',
    'mprestamos_personales', 'mprestamos_prendarios', 'mprestamos_hipotecarios',
    'mpasivos_margen', 'mactivos_margen', 'mcuentas_saldo',
)
BUSINESS_COLUMNS = ('c_payrroll', 'm_payroll', 'm_prestamos', 'balance_net',
                    'ratio_prestamos_payroll', 'ratio_saldo_payroll')
MACRO_COLUMNS = ('Riesgo_Pais', 'Empleo_Piv', 'IPC', 'PIB', 'Emae', 'TC',
                 'Consumo_Piv', 'RIPTE', 'Desempleo', 'Badlar')
# Fuente: Indicadores_Economicos_ARG.csv. Orden: foto_mes, seguido de MACRO_COLUMNS.
# Se conserva la escala y la precision del CSV, sin reinterpretar unidades.
# Filas futuras en esta constante NO participan en el historial de una fila.
MACRO_DATA = (
    (201901, 6.76, 6179.23, 189.61, 674386.65, 134.54, 37.04, 468973.98, 35362.23, 9.43, 44.56),
    (201902, 6.97, 6187.63, 196.75, 670117.68, 132.27, 39.00, 486682.74, 36733.68, 9.77, 37.13),
    (201903, 7.74, 6177.31, 205.96, 665848.72, 144.96, 43.35, 504391.51, 38884.43, 10.10, 45.69),
    (201904, 9.50, 6126.45, 213.05, 694493.96, 149.92, 44.01, 519820.10, 39658.15, 10.27, 53.38),
    (201905, 9.85, 6097.03, 219.57, 723139.21, 164.14, 44.87, 535248.69, 40911.09, 10.43, 53.00),
    (201906, 8.35, 6070.26, 225.54, 751784.46, 150.86, 42.45, 550677.29, 41584.20, 10.60, 47.50),
    (201907, 7.81, 6079.69, 230.49, 729156.61, 146.78, 43.87, 527256.73, 43290.96, 10.30, 49.63),
    (201908, 25.32, 6071.15, 239.61, 706528.75, 141.28, 59.08, 503836.17, 44092.81, 10.00, 58.06),
    (201909, 21.43, 6041.85, 253.71, 683900.90, 134.88, 57.56, 480415.61, 45485.23, 9.70, 58.88),
    (201910, 22.78, 6039.44, 262.07, 679720.98, 141.64, 59.73, 467422.42, 47834.32, 9.43, 48.69),
    (201911, 22.62, 6033.14, 273.22, 675541.06, 137.77, 59.86, 454429.24, 48591.60, 9.17, 44.19),
    (201912, 17.38, 6020.70, 283.44, 671361.14, 135.77, 59.90, 441436.05, 49574.33, 8.90, 39.44),
    (202001, 20.68, 6021.94, 289.83, 658370.54, 133.89, 60.33, 451253.18, 53070.21, 9.40, 34.00),
    (202002, 22.83, 6028.39, 295.67, 645379.95, 128.97, 62.21, 461070.31, 56386.47, 9.90, 31.81),
    (202003, 38.03, 5994.42, 305.55, 632389.35, 128.21, 64.47, 470887.43, 56872.86, 10.40, 27.56),
    (202004, 34.72, 5836.87, 310.12, 624719.57, 113.30, 66.84, 458688.70, 56955.63, 11.30, 18.44),
    (202005, 26.27, 5787.44, 314.91, 617049.78, 131.03, 68.54, 446489.96, 57057.90, 12.20, 26.56),
    (202006, 24.95, 5776.56, 321.97, 609379.99, 132.52, 70.46, 434291.22, 58361.93, 13.10, 29.69),
    (202007, 22.63, 5768.55, 328.20, 610984.15, 127.46, 72.32, 425851.24, 60440.53, 12.63, 29.19),
    (202008, 21.47, 5770.02, 337.06, 612588.32, 125.18, 74.18, 417411.25, 60767.23, 12.17, 29.63),
    (202009, 13.00, 5780.89, 346.62, 614192.48, 127.18, 76.18, 408971.26, 61909.95, 11.70, 29.69),
    (202010, 14.82, 5795.06, 359.66, 623596.09, 131.35, 78.33, 413364.95, 64756.23, 11.47, 31.75),
    (202011, 14.10, 5816.82, 371.02, 632999.71, 132.07, 81.30, 417758.63, 65571.77, 11.23, 33.75),
    (202012, 13.68, 5826.01, 385.88, 642403.32, 133.85, 84.15, 422152.32, 66869.88, 11.00, 34.25),
)
HISTORY_STATS = ('max', 'min', 'media', 'pendiente')
FEATURE_BATCH_SIZE = 20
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
CLOSING_COLUMNS = ('Master_fultimo_cierre', 'Visa_fultimo_cierre')
CORRECTION_COLUMNS = (*ZERO_MONTHS, 'mactivos_margen', 'chomebanking_transacciones', *CLOSING_COLUMNS)
NUMERIC_TYPES = {'TINYINT', 'SMALLINT', 'INTEGER', 'BIGINT', 'HUGEINT',
                 'UTINYINT', 'USMALLINT', 'UINTEGER', 'UBIGINT', 'UHUGEINT',
                 'FLOAT', 'DOUBLE', 'REAL'}


def qi(name):
    """Identificador SQL, incluyendo nombres que contengan comillas."""
    return '"' + str(name).replace('"', '""') + '"'


def qs(value):
    """Literal SQL; nunca interpolar rutas sin escapar."""
    return "'" + str(value).replace("'", "''") + "'"


def field(alias, name):
    return f'{alias}.{qi(name)}'


def month_index(alias):
    m = field(alias, 'foto_mes')
    return f'(({m} // 100) * 12 + ({m} % 100))'


def correction_condition(col, alias='r'):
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


def corrected_expression(col, alias='r'):
    v = field(alias, col)
    if col == 'mactivos_margen':
        return f'-CAST({v} AS DOUBLE)'
    if col in CORRECTION_COLUMNS:
        return f'CASE WHEN {correction_condition(col, alias)} THEN NULL ELSE {v} END'
    return v


def lag_name(col, n):
    return f'{col}_lag_{n}'


def delta_name(col, n):
    return f'{col}_delta_{n}'


def history_name(col, statistic):
    return f'{col}_hist_{statistic}'


def temporal_names(numeric):
    return [name for c in numeric for name in (
        *(f(c, n) for n in (1, 2) for f in (lag_name, delta_name)),
        *(history_name(c, stat) for stat in HISTORY_STATS))]


def nullable_sum(columns, alias='c'):
    values = [f'CAST({field(alias, c)} AS DOUBLE)' for c in columns]
    all_null = ' AND '.join(f'{v} IS NULL' for v in values)
    total = ' + '.join(f'COALESCE({v}, 0.0)' for v in values)
    return f'CASE WHEN {all_null} THEN NULL ELSE {total} END'


def business_expressions(alias='c'):
    return {
        'c_payrroll': nullable_sum(('cpayroll_trx', 'cpayroll2_trx'), alias),
        'm_payroll': nullable_sum(('mpayroll', 'mpayroll2'), alias),
        'm_prestamos': nullable_sum(('mprestamos_personales', 'mprestamos_prendarios', 'mprestamos_hipotecarios'), alias),
        'balance_net': f'CAST({field(alias, "mpasivos_margen")} AS DOUBLE) - CAST({field(alias, "mactivos_margen")} AS DOUBLE)',
    }


def ratio_expressions(alias='n'):
    return {name: f'CAST({field(alias, numerator)} AS DOUBLE) / NULLIF({field(alias, "m_payroll")}, 0.0)'
            for name, numerator in (('ratio_prestamos_payroll', 'm_prestamos'),
                                    ('ratio_saldo_payroll', 'mcuentas_saldo'))}


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--input', type=Path, default=DEFAULT_INPUT)
    p.add_argument('--output-dir', type=Path, default=BASE_PATH / 'Pipeline' / 'FE', help='Carpeta padre; cada ejecucion crea una subcarpeta propia.')
    p.add_argument('--work-dir', type=Path, help='Carpeta temporal en disco LOCAL; por defecto la del sistema.')
    p.add_argument('--memory-limit', default='128GB', help='Limite de buffers DuckDB; no limita pandas.')
    p.add_argument('--threads', type=int, default=2)
    p.add_argument('--sep', default=',')
    args = p.parse_args(argv)
    if args.threads < 1:
        p.error('--threads debe ser positivo')
    if len(args.sep) != 1:
        p.error('--sep debe ser un caracter')
    return args


class Audit:
    def __init__(self, directory, args):
        self.directory = directory
        self.data = {
            'estado': 'EN_PROCESO', 'inicio_utc': datetime.now(timezone.utc).isoformat(),
            'parametros': {k: str(v) if isinstance(v, Path) else v for k, v in vars(args).items()},
            'controles': [], 'advertencias': [],
            'criterios': {
                'lags': 'Mes calendario exacto, mismo cliente, valores ya corregidos.',
                'deltas': 'CAST(actual AS DOUBLE) - CAST(lag AS DOUBLE); NULL se propaga.',
                'historial': 'Todo el historial del cliente con foto_mes <= mes actual; incluye el actual e ignora nulos.',
                'pendiente': 'OLS valor vs indice calendario mensual; NULL con menos de dos valores validos.',
                'sumas': 'Suma componentes disponibles; NULL si todos son nulos. Calculada en DOUBLE.',
                'ratios': 'NULL si denominador cero/nulo o numerador nulo.',
                'macro': 'Valores hardcodeados del CSV, unidos por el mismo mes; sin desfase de publicacion.',
                'exclusion': 'Ninguna fila ni mes excluido. Target intacto.',
                'auditoria_historial': 'Referencia por join a meses anteriores y actual: hasta 100 clientes por mes; tolerancia 1e-8.',
                'pkl': 'DataFrame completo en memoria, exportado y vuelto a leer.',
                'exportaciones': 'CSV y Parquet: firma de contenido por mes; PKL: SHA256 de hashes pandas y esquema.',
            },
        }
        self.save()

    def save(self):
        (self.directory / 'integridad.json').write_text(
            json.dumps(self.data, ensure_ascii=False, indent=2, default=str), encoding='utf-8')

    def check(self, name, condition, detail=None):
        self.data['controles'].append({'control': name, 'ok': bool(condition), 'detalle': detail})
        self.save()
        if not condition:
            raise ValueError(f'Fallo de integridad: {name}. Detalle: {detail}')

    def zero_checks(self, con, query, labels):
        result = con.execute(query).fetchone()
        failed = {label: int(count) for label, count in zip(labels, result) if count}
        self.data['controles'].extend(
            {'control': label, 'ok': not count, 'filas_incorrectas': int(count)}
            for label, count in zip(labels, result))
        self.save()
        if failed:
            raise ValueError(f'Fallos de integridad: {failed}')


def schema(con, table):
    return [(r[0], r[1]) for r in con.execute(f'DESCRIBE {qi(table)}').fetchall()]


def write_csv_rows(path, header, rows):
    with path.open('w', encoding='utf-8', newline='') as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def export_query(con, query, path, fmt):
    con.execute(f'COPY ({query}) TO {qs(path.as_posix())} ({fmt})')


def import_and_validate(con, args, audit):
    # Revisar el header antes de que DuckDB pueda renombrar columnas duplicadas.
    with args.input.open('r', encoding='utf-8-sig', newline='') as handle:
        header = next(csv.reader(handle, delimiter=args.sep), [])
    audit.check('header_no_duplicado', len(header) == len({c.casefold() for c in header}))
    required = {*KEYS, TARGET, *CORRECTION_COLUMNS, *BUSINESS_INPUTS}
    audit.check('columnas_requeridas', required <= set(header), sorted(required - set(header)))
    overrides = "{'numero_de_cliente': 'BIGINT', 'foto_mes': 'INTEGER', 'clase_ternaria': 'VARCHAR'}"
    con.execute(f"""CREATE TABLE original AS SELECT * FROM read_csv(
        {qs(args.input.as_posix())}, header=true, delim={qs(args.sep)}, sample_size=-1,
        auto_type_candidates=['BIGINT', 'DOUBLE', 'VARCHAR'], types={overrides},
        nullstr=['', 'NA', 'NaN', 'nan', 'NULL', 'null'], ignore_errors=false)
    """)
    count = con.execute('SELECT count(*) FROM original').fetchone()[0]
    audit.check('entrada_no_vacia', count > 0, count)
    audit.zero_checks(con, """SELECT
        count(*) FILTER (WHERE numero_de_cliente IS NULL),
        count(*) FILTER (WHERE foto_mes IS NULL OR foto_mes < 100001 OR foto_mes > 999912
                         OR foto_mes % 100 NOT BETWEEN 1 AND 12),
        count(*) FILTER (WHERE clase_ternaria IS NOT NULL
                         AND clase_ternaria NOT IN ('BAJA_1', 'BAJA_2', 'CONTINUA'))
        FROM original""", ['id_no_nulo', 'foto_mes_valida', 'etiquetas_target_validas'])
    duplicates = con.execute('''SELECT numero_de_cliente, foto_mes, count(*) AS n
        FROM original GROUP BY numero_de_cliente, foto_mes HAVING count(*) > 1 LIMIT 10''').fetchall()
    audit.check('clave_cliente_mes_unica', not duplicates, duplicates)

    # Un predictor vacio no permite inferir tipo: en este dataset se trata como DOUBLE.
    empty_numeric = []
    for col, typ in schema(con, 'original'):
        if col not in (*KEYS, TARGET) and typ == 'VARCHAR':
            if con.execute(f'SELECT count({qi(col)}) FROM original').fetchone()[0] == 0:
                con.execute(f'ALTER TABLE original ALTER COLUMN {qi(col)} TYPE DOUBLE')
                empty_numeric.append(col)
    if empty_numeric:
        audit.data['advertencias'].append({'predictores_totalmente_nulos_asumidos_numericos': empty_numeric})
    cols = schema(con, 'original')
    numeric = [c for c, t in cols if c not in (*KEYS, TARGET) and (t in NUMERIC_TYPES or t.startswith('DECIMAL('))]
    audit.check('correcciones_sobre_numericas', set(CORRECTION_COLUMNS) <= set(numeric), sorted(set(CORRECTION_COLUMNS) - set(numeric)))
    audit.check('negocio_sobre_numericas', set(BUSINESS_INPUTS) <= set(numeric), sorted(set(BUSINESS_INPUTS) - set(numeric)))
    generated = [*BUSINESS_COLUMNS, *MACRO_COLUMNS,
                 *temporal_names([*numeric, *BUSINESS_COLUMNS, *MACRO_COLUMNS])]
    all_names = [c for c, _ in cols] + generated
    audit.check('nombres_features_sin_colisiones', len(all_names) == len({c.casefold() for c in all_names}))
    checks = [f'count(*) FILTER (WHERE {qi(c)} IS NOT NULL AND NOT isfinite(CAST({qi(c)} AS DOUBLE)))' for c in numeric]
    audit.zero_checks(con, 'SELECT ' + ', '.join(checks) + ' FROM original', [f'entrada_finita:{c}' for c in numeric])
    audit.data['filas_entrada'] = count
    audit.data['variables_numericas_originales'] = numeric
    audit.data['otras_variables_conservadas'] = [c for c, _ in cols if c not in numeric and c not in (*KEYS, TARGET)]
    audit.data['features_agregadas'] = len(generated)
    audit.save()
    write_csv_rows(audit.directory / 'esquema_entrada.csv', ['variable', 'tipo_duckdb'], cols)
    return [c for c, _ in cols], numeric


def correct(con, columns, audit):
    expressions = [f'{corrected_expression(c)} AS {qi(c)}' for c in columns]
    con.execute('CREATE TABLE corregido AS SELECT ' + ', '.join(expressions) + ' FROM original r')
    checks = [f'count(*) FILTER (WHERE c.{qi(c)} IS DISTINCT FROM {corrected_expression(c)})' for c in columns]
    audit.zero_checks(con, 'SELECT ' + ', '.join(checks) + ' FROM original r JOIN corregido c USING (numero_de_cliente, foto_mes)',
                      [f'correccion_o_conservacion:{c}' for c in columns])
    parts = []
    for col in CORRECTION_COLUMNS:
        condition = correction_condition(col)
        parts.append(f"""SELECT {qs(col)} AS variable, r.foto_mes,
            count(*) AS filas, count(*) FILTER (WHERE {condition}) AS cumple_regla,
            count(*) FILTER (WHERE r.{qi(col)} IS DISTINCT FROM c.{qi(col)}) AS valores_modificados,
            count(*) FILTER (WHERE r.{qi(col)} IS NULL) AS nulos_antes,
            count(*) FILTER (WHERE c.{qi(col)} IS NULL) AS nulos_despues
            FROM original r JOIN corregido c USING (numero_de_cliente, foto_mes)
            GROUP BY r.foto_mes""")
    export_query(con, ' UNION ALL '.join(parts) + ' ORDER BY variable, foto_mes',
                 audit.directory / 'correcciones_por_mes.csv', 'FORMAT CSV, HEADER true')


def enrich(con, columns, numeric, audit):
    """Agregar SOLO las seis variables de negocio y los diez indicadores pedidos."""
    definitions = ', '.join(f'{qi(c)} DOUBLE NOT NULL' for c in MACRO_COLUMNS)
    macro_sql = f'CREATE TABLE macro (foto_mes INTEGER PRIMARY KEY, {definitions})'
    values = ',\n'.join('(' + ', '.join(map(str, row)) + ')' for row in MACRO_DATA)
    insert_sql = f'INSERT INTO macro VALUES {values}'
    con.execute(macro_sql)
    con.execute(insert_sql)
    missing = con.execute('''SELECT DISTINCT foto_mes FROM original
        ANTI JOIN macro USING (foto_mes) ORDER BY foto_mes''').fetchall()
    audit.check('cobertura_macro_completa', not missing,
                {'meses_sin_macro': [r[0] for r in missing], 'rango_hardcodeado': [MACRO_DATA[0][0], MACRO_DATA[-1][0]]})
    business = ', '.join(f'{expr} AS {qi(name)}' for name, expr in business_expressions().items())
    ratios = ', '.join(f'{expr} AS {qi(name)}' for name, expr in ratio_expressions().items())
    macro = ', '.join(field('m', c) for c in MACRO_COLUMNS)
    sql = f'''CREATE TABLE base_features AS
        WITH n AS (SELECT c.*, {business} FROM corregido c)
        SELECT n.*, {ratios}, {macro} FROM n LEFT JOIN macro m USING (foto_mes)'''
    con.execute(sql)
    (audit.directory / 'sql_negocio_macro.sql').write_text(
        ';\n\n'.join((macro_sql, insert_sql, sql)) + ';\n', encoding='utf-8')
    checks, labels = [], []
    expected = {**business_expressions('c'), **ratio_expressions('b'),
                **{c: field('m', c) for c in MACRO_COLUMNS}}
    for col, expr in expected.items():
        checks.append(f'count(*) FILTER (WHERE {field("b", col)} IS DISTINCT FROM ({expr}))')
        labels.append(f'negocio_macro:{col}')
        checks.append(f'count(*) FILTER (WHERE {field("b", col)} IS NOT NULL AND NOT isfinite({field("b", col)}))')
        labels.append(f'negocio_macro_finito:{col}')
    audit.zero_checks(con, f'''SELECT {', '.join(checks)} FROM base_features b
        JOIN corregido c USING (numero_de_cliente, foto_mes) JOIN macro m USING (foto_mes)''', labels)
    full_columns = [*columns, *BUSINESS_COLUMNS, *MACRO_COLUMNS]
    full_numeric = [*numeric, *BUSINESS_COLUMNS, *MACRO_COLUMNS]
    audit.check('esquema_base_esperado', [c for c, _ in schema(con, 'base_features')] == full_columns)
    audit.data['variables_numericas'] = full_numeric
    audit.data['variables_negocio'] = list(BUSINESS_COLUMNS)
    audit.data['variables_macro'] = list(MACRO_COLUMNS)
    audit.save()
    export_query(con, 'SELECT * FROM macro ORDER BY foto_mes',
                 audit.directory / 'macro_utilizada.csv', 'FORMAT CSV, HEADER true')
    return full_columns, full_numeric


def create_features(con, columns, numeric):
    # Ventanas en lotes: evita ordenar cientos de predictores simultaneamente.
    # Los joins exactos son 1:1 gracias al control de clave unica de la entrada.
    statements, tables = [], []
    for start in range(0, len(numeric), FEATURE_BATCH_SIZE):
        batch = numeric[start:start + FEATURE_BATCH_SIZE]
        table = f'temporal_{start // FEATURE_BATCH_SIZE}'
        tables.append(table)
        expressions = [field('c', key) for key in KEYS]
        for col in batch:
            current = field('c', col)
            for n in (1, 2):
                past = field(f'p{n}', col)
                expressions.extend([f'{past} AS {qi(lag_name(col, n))}',
                                    f'CAST({current} AS DOUBLE) - CAST({past} AS DOUBLE) AS {qi(delta_name(col, n))}'])
            for stat, func in (('max', 'MAX'), ('min', 'MIN'), ('media', 'AVG')):
                expressions.append(f'{func}({current}) OVER hist AS {qi(history_name(col, stat))}')
            # Restar una constante al eje temporal no cambia la pendiente.
            expressions.append(f'''CASE WHEN COUNT({current}) OVER hist >= 2 THEN
                REGR_SLOPE(CAST({current} AS DOUBLE), {month_index('c')} - 24000) OVER hist
                END AS {qi(history_name(col, 'pendiente'))}''')
        joins = ' '.join(f'LEFT JOIN base_features p{n} ON c.numero_de_cliente = p{n}.numero_de_cliente '
                         f'AND {month_index(f"p{n}")} = {month_index("c")} - {n}' for n in (1, 2))
        sql = f'''CREATE TABLE {table} AS SELECT {', '.join(expressions)}
            FROM base_features c {joins}
            WINDOW hist AS (PARTITION BY c.numero_de_cliente ORDER BY c.foto_mes
                            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)'''
        statements.append(sql)
        con.execute(sql)
        print(f'Features temporales: {min(start + FEATURE_BATCH_SIZE, len(numeric))}/{len(numeric)} variables', flush=True)
    selected = [field('b', c) for c in columns]
    selected.extend(f'{table}.* EXCLUDE (numero_de_cliente, foto_mes)' for table in tables)
    joins = ' '.join(f'JOIN {table} USING (numero_de_cliente, foto_mes)' for table in tables)
    sql = f'CREATE TABLE features AS SELECT {", ".join(selected)} FROM base_features b {joins}'
    statements.append(sql)
    con.execute(sql)
    for table in tables:
        sql = f'DROP TABLE {table}'
        statements.append(sql)
        con.execute(sql)
    return ';\n\n'.join(statements)


def validate_features(con, columns, numeric, audit):
    expected = con.execute('SELECT count(*) FROM original').fetchone()[0]
    observed = con.execute('SELECT count(*) FROM features').fetchone()[0]
    audit.check('filas_salida_esperadas', expected == observed and observed > 0, {'esperadas': expected, 'observadas': observed})
    missing = con.execute('''SELECT count(*) FROM (
        SELECT numero_de_cliente, foto_mes FROM original
        EXCEPT SELECT numero_de_cliente, foto_mes FROM features)''').fetchone()[0]
    duplicates = con.execute('''SELECT count(*) FROM (SELECT numero_de_cliente, foto_mes
        FROM features GROUP BY numero_de_cliente, foto_mes HAVING count(*) <> 1)''').fetchone()[0]
    audit.check('claves_salida_exactas_y_unicas', missing == 0 and duplicates == 0, {'faltantes': missing, 'duplicadas': duplicates})
    expected_names = columns + temporal_names(numeric)
    audit.check('esquema_features_esperado', [c for c, _ in schema(con, 'features')] == expected_names)
    checks = [f'count(*) FILTER (WHERE f.{qi(c)} IS DISTINCT FROM {field("c", c)})' for c in columns]
    audit.zero_checks(con, 'SELECT ' + ', '.join(checks) + ' FROM features f JOIN base_features c USING (numero_de_cliente, foto_mes)',
                      [f'valor_base_conservado:{c}' for c in columns])
    audit.zero_checks(con, '''SELECT count(*) FILTER (WHERE f.clase_ternaria IS DISTINCT FROM r.clase_ternaria)
        FROM features f JOIN original r USING (numero_de_cliente, foto_mes)''', ['target_intacto'])

    # Verificacion independiente: produccion usa self-joins; auditoria usa LAG
    # sobre filas y comprueba explicitamente la distancia calendario. LAG(2) por
    # si solo NO seria suficiente cuando hay un mes ausente.
    con.execute('''CREATE TEMP TABLE historial_muestra AS
        SELECT numero_de_cliente, foto_mes FROM base_features
        QUALIFY row_number() OVER (PARTITION BY foto_mes ORDER BY hash(numero_de_cliente), numero_de_cliente) <= 100''')
    audit.data['filas_auditoria_historial'] = con.execute('SELECT count(*) FROM historial_muestra').fetchone()[0]
    # Lotes de 20 variables evitan una ventana excesivamente ancha en auditoria.
    for start in range(0, len(numeric), 20):
        batch = numeric[start:start+20]
        window_fields = [f'{month_index("c")} AS midx',
                         f'LAG({month_index("c")}, 1) OVER w AS prev_m1',
                         f'LAG({month_index("c")}, 2) OVER w AS prev_m2']
        checks, labels = [], []
        for i, col in enumerate(batch):
            for n in (1, 2):
                window_fields.append(f'LAG({field("c", col)}, {n}) OVER w AS v_{i}_{n}')
            e1 = f'CASE WHEN a.prev_m1 = a.midx - 1 THEN a.v_{i}_1 END'
            e2 = f'CASE WHEN a.prev_m1 = a.midx - 2 THEN a.v_{i}_1 WHEN a.prev_m2 = a.midx - 2 THEN a.v_{i}_2 END'
            for n, expected_lag in ((1, e1), (2, e2)):
                checks.append(f'count(*) FILTER (WHERE {field("f", lag_name(col, n))} IS DISTINCT FROM ({expected_lag}))')
                labels.append(f'lag_calendario_{n}:{col}')
                delta = f'CAST({field("a", col)} AS DOUBLE) - CAST(({expected_lag}) AS DOUBLE)'
                checks.append(f'count(*) FILTER (WHERE {field("f", delta_name(col, n))} IS DISTINCT FROM ({delta}))')
                labels.append(f'delta_{n}:{col}')
                checks.append(f'count(*) FILTER (WHERE {field("f", delta_name(col, n))} IS NOT NULL '
                              f'AND NOT isfinite({field("f", delta_name(col, n))}))')
                labels.append(f'delta_finito_{n}:{col}')
        selected = ', '.join(field('c', col) for col in (*KEYS, *batch))
        query = f'''WITH a AS (SELECT {selected}, {', '.join(window_fields)} FROM base_features c
                    WINDOW w AS (PARTITION BY numero_de_cliente ORDER BY foto_mes))
                    SELECT {', '.join(checks)} FROM features f JOIN a USING (numero_de_cliente, foto_mes)'''
        audit.zero_checks(con, query, labels)
        validate_history_batch(con, batch, audit)
        print(f'Auditoria temporal: {min(start+20, len(numeric))}/{len(numeric)} variables', flush=True)
    audit.data['filas_salida'] = observed
    audit.data['filas_excluidas'] = audit.data['filas_entrada'] - observed
    audit.save()
    summaries = []
    for name, table in [('entrada', 'original'), ('salida', 'features')]:
        summaries.append(f"SELECT {qs(name)} AS etapa, foto_mes, clase_ternaria, count(*) AS registros FROM {table} GROUP BY foto_mes, clase_ternaria")
    export_query(con, ' UNION ALL '.join(summaries) + ' ORDER BY etapa, foto_mes, clase_ternaria',
                 audit.directory / 'target_y_filas_por_mes.csv', 'FORMAT CSV, HEADER true')
    export_query(con, f'''SELECT c.foto_mes, count(*) AS filas,
        count(*) FILTER (WHERE p1.numero_de_cliente IS NULL) AS sin_fila_mes_anterior,
        count(*) FILTER (WHERE p2.numero_de_cliente IS NULL) AS sin_fila_dos_meses_antes
        FROM corregido c LEFT JOIN corregido p1 ON c.numero_de_cliente = p1.numero_de_cliente
        AND {month_index('p1')} = {month_index('c')} - 1
        LEFT JOIN corregido p2 ON c.numero_de_cliente = p2.numero_de_cliente
        AND {month_index('p2')} = {month_index('c')} - 2
        GROUP BY c.foto_mes ORDER BY c.foto_mes''',
        audit.directory / 'cobertura_historial.csv', 'FORMAT CSV, HEADER true')


def validate_history_batch(con, batch, audit):
    # Referencia independiente de la ventana: join a meses anteriores y actual.
    # Muestra deterministica acotada para evitar un self-join historico masivo.
    aggregates, checks, labels = [], [], []
    for col in batch:
        value = field('p', col)
        for stat, func in (('max', 'MAX'), ('min', 'MIN'), ('media', 'AVG'), ('pendiente', 'REGR_SLOPE')):
            name = history_name(col, stat)
            if stat == 'pendiente':
                expr = (f'CASE WHEN COUNT({value}) >= 2 THEN '
                        f'REGR_SLOPE(CAST({value} AS DOUBLE), {month_index("p")} - {month_index("s")}) END')
            else:
                expr = f'{func}({value})'
            aggregates.append(f'{expr} AS {qi(name)}')
            actual, expected = field('f', name), field('a', name)
            if stat in ('max', 'min'):
                mismatch = f'{actual} IS DISTINCT FROM {expected}'
            else:
                mismatch = (f'({actual} IS NULL) <> ({expected} IS NULL) OR '
                            f'abs({actual} - {expected}) > 1e-8 * greatest(1.0, abs({expected}))')
            checks.append(f'count(*) FILTER (WHERE {mismatch})')
            labels.append(f'historial_hasta_actual_muestra:{name}')
    query = f'''WITH a AS (
        SELECT s.numero_de_cliente, s.foto_mes, {', '.join(aggregates)}
        FROM historial_muestra s LEFT JOIN base_features p
        ON p.numero_de_cliente = s.numero_de_cliente AND p.foto_mes <= s.foto_mes
        GROUP BY s.numero_de_cliente, s.foto_mes)
        SELECT {', '.join(checks)} FROM features f JOIN a USING (numero_de_cliente, foto_mes)'''
    audit.zero_checks(con, query, labels)
    # La finitud SI se verifica sobre todas las filas, no solo en la muestra.
    names = [history_name(c, stat) for c in batch for stat in HISTORY_STATS]
    checks = [f'count(*) FILTER (WHERE {qi(c)} IS NOT NULL AND NOT isfinite(CAST({qi(c)} AS DOUBLE)))' for c in names]
    audit.zero_checks(con, 'SELECT ' + ', '.join(checks) + ' FROM features',
                      [f'historial_finito:{c}' for c in names])


def fingerprint(con, relation, columns):
    # Firma probabilistica de todas las filas y columnas; evita materializar otra
    # copia del dataset. Agrupacion mensual detecta tambien perdida de cobertura.
    fields = ', '.join(qi(c) for c in columns)
    return con.execute(f'''SELECT foto_mes, count(*),
        sum(CAST(hash({fields}) AS HUGEINT)), bit_xor(hash({fields}))
        FROM {relation} GROUP BY foto_mes ORDER BY foto_mes''').fetchall()


def pandas_fingerprint(frame, pd):
    digest = hashlib.sha256()
    for offset in range(0, len(frame), 50000):
        block = pd.util.hash_pandas_object(frame.iloc[offset:offset+50000], index=True)
        digest.update(block.to_numpy().tobytes())
    return {'sha256_hashes_filas': digest.hexdigest(), 'filas': len(frame),
            'columnas': list(frame.columns), 'tipos': [str(t) for t in frame.dtypes]}


def export_all(con, args, audit, pd):
    cols = schema(con, 'features')
    names = [c for c, _ in cols]
    write_csv_rows(audit.directory / 'esquema_salida.csv', ['variable', 'tipo_duckdb'], cols)
    original_signature = fingerprint(con, 'features', names)
    stem = args.input.stem + '_fe'
    parquet = audit.directory / (stem + '.parquet')
    csv_path = audit.directory / (stem + '.csv')
    pickle = audit.directory / (stem + '.pkl')
    print('Exportando Parquet y CSV...', flush=True)
    export_query(con, 'SELECT * FROM features', parquet, 'FORMAT PARQUET, COMPRESSION ZSTD')
    export_query(con, 'SELECT * FROM features', csv_path, "FORMAT CSV, HEADER true, DELIMITER ',', NULL ''")
    parquet_relation = f'read_parquet({qs(parquet.as_posix())})'
    csv_types = '{' + ', '.join(f'{qs(c)}: {qs(t)}' for c, t in cols) + '}'
    csv_relation = f"read_csv({qs(csv_path.as_posix())}, header=true, delim=',', columns={csv_types}, nullstr='')"
    for fmt, relation in [('parquet', parquet_relation), ('csv', csv_relation)]:
        audit.check(f'contenido_exportado_{fmt}', fingerprint(con, relation, names) == original_signature,
                    'Comparacion de conteo, suma y XOR de hashes de todas las columnas por mes (probabilistica).')
    audit.data['firmas_duckdb_por_mes'] = original_signature
    audit.save()

    # Liberar DuckDB antes de cargar pandas; la base temporal ya no hace falta.
    con.close()
    print('Exportando PKL: se carga TODO el resultado en RAM mediante pandas/pyarrow.', flush=True)
    # Tipos anulables evitan convertir enteros grandes con NULL a float64.
    frame = pd.read_parquet(parquet, engine='pyarrow', dtype_backend='numpy_nullable')
    before = pandas_fingerprint(frame, pd)
    audit.check('pandas_dimension_y_columnas', before['filas'] == audit.data['filas_salida'] and before['columnas'] == names)
    audit.data['pandas_memoria_bytes'] = int(frame.memory_usage(index=True, deep=True).sum())
    frame.to_pickle(pickle, protocol=5)
    del frame
    gc.collect()
    print('Verificando lectura del PKL...', flush=True)
    restored = pd.read_pickle(pickle)
    after = pandas_fingerprint(restored, pd)
    audit.check('pkl_lectura_contenido_esquema', before == after)
    del restored
    gc.collect()
    audit.data['firma_pandas'] = before
    audit.data['archivos'] = {p.suffix[1:]: {'ruta': str(p), 'bytes': p.stat().st_size} for p in (csv_path, pickle, parquet)}
    audit.save()


def run(args):
    # Fallar antes de procesar datos si faltan las dependencias de alguna salida.
    try:
        duckdb = importlib.import_module('duckdb')
        pd = importlib.import_module('pandas')
        arrow = importlib.import_module('pyarrow')
    except ImportError as exc:
        raise RuntimeError('Faltan dependencias. En Jupyter ejecutar: %pip install duckdb "pandas>=2.0" pyarrow') from exc
    if not args.input.is_file():
        raise FileNotFoundError(f'No existe el CSV: {args.input}')
    run_name = datetime.now(timezone.utc).strftime('fe_%Y%m%dT%H%M%S_%fZ')
    output = args.output_dir / run_name
    output.mkdir(parents=True, exist_ok=False)
    if args.work_dir:
        args.work_dir.mkdir(parents=True, exist_ok=True)
    audit = Audit(output, args)
    audit.data['versiones'] = {'duckdb': duckdb.__version__, 'pandas': pd.__version__, 'pyarrow': arrow.__version__}
    start = time.monotonic()
    try:
        with tempfile.TemporaryDirectory(prefix='competencia2_fe_', dir=args.work_dir) as temp:
            con = duckdb.connect(str(Path(temp) / 'proceso.duckdb'))
            try:
                con.execute(f'SET memory_limit = {qs(args.memory_limit)}')
                con.execute(f'SET threads = {args.threads}')
                con.execute(f'SET temp_directory = {qs((Path(temp) / "spill").as_posix())}')
                con.execute('SET preserve_insertion_order = false')
                print(f'Entrada: {args.input}\nSalida: {output}\nImportando CSV y validando integridad...', flush=True)
                columns, numeric = import_and_validate(con, args, audit)
                print(f'Aplicando correcciones; {len(numeric)} predictores numericos...', flush=True)
                correct(con, columns, audit)
                print('Agregando negocio y macroeconomia hardcodeada...', flush=True)
                columns, numeric = enrich(con, columns, numeric, audit)
                print('Creando lags, deltas y agregados del historial hasta el mes actual inclusive...', flush=True)
                sql = create_features(con, columns, numeric)
                (output / 'sql_features.sql').write_text(sql + ';\n', encoding='utf-8')
                validate_features(con, columns, numeric, audit)
                export_all(con, args, audit, pd)
            finally:
                con.close()
        audit.data['estado'] = 'OK'
        audit.data['duracion_segundos'] = round(time.monotonic() - start, 2)
        audit.save()
    except Exception as exc:
        audit.data['estado'] = 'ERROR'
        audit.data['error'] = f'{type(exc).__name__}: {exc}'
        audit.data['duracion_segundos'] = round(time.monotonic() - start, 2)
        audit.save()
        print(f'PROCESO INCOMPLETO. Revisar {output / "integridad.json"}', flush=True)
        raise
    print(f'Finalizado: {output}\nTodos los controles de integridad aprobaron.', flush=True)
    return output


if __name__ == '__main__':
    run(parse_args())
