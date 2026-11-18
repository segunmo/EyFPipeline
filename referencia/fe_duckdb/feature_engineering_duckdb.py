#!/usr/bin/env python3
"""Correcciones y features temporales de Competencia 2 con DuckDB.

En JupyterLab (subir este archivo junto al notebook):
    %pip install duckdb "pandas>=2.0" pyarrow
    %run ./feature_engineering_duckdb.py

Entrada: /home/ds/buckets/b1/C2/datasets/competencia_02_202006.csv
Salidas: /home/ds/buckets/b1/C2/features/<ejecucion>/

Cada predictor numerico recibe _lag_1, _lag_2, _delta_1 y _delta_2.
Los lags buscan el mes calendario exacto del MISMO cliente. Los deltas son
actual - lag, en DOUBLE, y propagan NULL. Se usan valores ya corregidos.
Se excluyen solo meses de 2020, como fue solicitado (no cualquier anio posterior).
No se crea ni se recalcula el target: se aplican las dos anulaciones pedidas.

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


def retained(alias):
    return f'({field(alias, "foto_mes")} // 100) <> 2020'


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


def target_expression(alias='c'):
    m, v = field(alias, 'foto_mes'), field(alias, TARGET)
    return (f"CASE WHEN {m} = 201912 THEN NULL "
            f"WHEN {m} = 201911 AND {v} IN ('BAJA_2', 'CONTINUA') THEN NULL ELSE {v} END")


def lag_name(col, n):
    return f'{col}_lag_{n}'


def delta_name(col, n):
    return f'{col}_delta_{n}'


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--input', type=Path, default=DEFAULT_INPUT)
    p.add_argument('--output-dir', type=Path, default=BASE_PATH / 'features', help='Carpeta padre; cada ejecucion crea una subcarpeta propia.')
    p.add_argument('--work-dir', type=Path, help='Carpeta temporal en disco LOCAL; por defecto la del sistema.')
    p.add_argument('--memory-limit', default='4GB', help='Limite de buffers DuckDB; no limita pandas.')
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
                'exclusion': 'Solo anio 2020; no elimina otros anios.',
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
    required = {*KEYS, TARGET, *CORRECTION_COLUMNS}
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
    generated = [f(c, n) for c in numeric for n in (1, 2) for f in (lag_name, delta_name)]
    all_names = [c for c, _ in cols] + generated
    audit.check('nombres_features_sin_colisiones', len(all_names) == len({c.casefold() for c in all_names}))
    checks = [f'count(*) FILTER (WHERE {qi(c)} IS NOT NULL AND NOT isfinite(CAST({qi(c)} AS DOUBLE)))' for c in numeric]
    audit.zero_checks(con, 'SELECT ' + ', '.join(checks) + ' FROM original', [f'entrada_finita:{c}' for c in numeric])
    audit.data['filas_entrada'] = count
    audit.data['variables_numericas'] = numeric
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


def create_features(con, columns, numeric):
    # Se dejan todos los meses en las fuentes de los joins: excluir 2020 del
    # resultado no destruye el historial para otros anios eventualmente presentes.
    expressions = [f'{target_expression()} AS {qi(c)}' if c == TARGET else field('c', c) for c in columns]
    for col in numeric:
        for n in (1, 2):
            past = field(f'p{n}', col)
            expressions.extend([f'{past} AS {qi(lag_name(col, n))}',
                                f'CAST({field("c", col)} AS DOUBLE) - CAST({past} AS DOUBLE) AS {qi(delta_name(col, n))}'])
    sql = ('CREATE TABLE features AS SELECT ' + ', '.join(expressions) + ' FROM corregido c ' +
           ' '.join(f'LEFT JOIN corregido p{n} ON c.numero_de_cliente = p{n}.numero_de_cliente '
                    f'AND {month_index(f"p{n}")} = {month_index("c")} - {n}' for n in (1, 2)) +
           f' WHERE {retained("c")}')
    con.execute(sql)
    return sql


def validate_features(con, columns, numeric, audit):
    expected = con.execute(f'SELECT count(*) FROM original r WHERE {retained("r")}').fetchone()[0]
    observed = con.execute('SELECT count(*) FROM features').fetchone()[0]
    audit.check('filas_salida_esperadas', expected == observed and observed > 0, {'esperadas': expected, 'observadas': observed})
    missing = con.execute(f'''SELECT count(*) FROM (
        SELECT numero_de_cliente, foto_mes FROM original r WHERE {retained('r')}
        EXCEPT SELECT numero_de_cliente, foto_mes FROM features)''').fetchone()[0]
    duplicates = con.execute('''SELECT count(*) FROM (SELECT numero_de_cliente, foto_mes
        FROM features GROUP BY numero_de_cliente, foto_mes HAVING count(*) <> 1)''').fetchone()[0]
    audit.check('claves_salida_exactas_y_unicas', missing == 0 and duplicates == 0, {'faltantes': missing, 'duplicadas': duplicates})
    checks = [f'count(*) FILTER (WHERE f.{qi(c)} IS DISTINCT FROM '
              f'{target_expression("c") if c == TARGET else field("c", c)})' for c in columns]
    audit.zero_checks(con, 'SELECT ' + ', '.join(checks) + ' FROM features f JOIN corregido c USING (numero_de_cliente, foto_mes)',
                      [f'valor_original_o_target:{c}' for c in columns])
    audit.zero_checks(con, '''SELECT count(*) FILTER (WHERE foto_mes // 100 = 2020),
        count(*) FILTER (WHERE foto_mes = 201911 AND clase_ternaria IN ('BAJA_2','CONTINUA')),
        count(*) FILTER (WHERE foto_mes = 201912 AND clase_ternaria IS NOT NULL) FROM features''',
        ['sin_meses_2020', 'target_noviembre', 'target_diciembre'])

    # Verificacion independiente: produccion usa self-joins; auditoria usa LAG
    # sobre filas y comprueba explicitamente la distancia calendario. LAG(2) por
    # si solo NO seria suficiente cuando hay un mes ausente.
    checks, labels = [], []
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
        query = f'''WITH a AS (SELECT {selected}, {', '.join(window_fields)} FROM corregido c
                    WINDOW w AS (PARTITION BY numero_de_cliente ORDER BY foto_mes))
                    SELECT {', '.join(checks)} FROM features f JOIN a USING (numero_de_cliente, foto_mes)'''
        audit.zero_checks(con, query, labels)
        print(f'Auditoria temporal: {min(start+20, len(numeric))}/{len(numeric)} variables', flush=True)
    audit.data['filas_salida'] = observed
    audit.data['filas_2020_excluidas'] = audit.data['filas_entrada'] - observed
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
        WHERE {retained('c')} GROUP BY c.foto_mes ORDER BY c.foto_mes''',
        audit.directory / 'cobertura_historial.csv', 'FORMAT CSV, HEADER true')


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
                print('Creando lags, deltas y ajustes del target...', flush=True)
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
