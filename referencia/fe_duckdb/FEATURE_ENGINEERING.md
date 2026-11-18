# Feature engineering de Competencia 2

Subir `feature_engineering_duckdb.py` junto al notebook de JupyterLab. Ejecutar:

```python
%pip install duckdb "pandas>=2.0" pyarrow
%run ./feature_engineering_duckdb.py
```

La entrada predeterminada es
`/home/ds/buckets/b1/C2/datasets/competencia_02_202006.csv`.
La salida se escribe en una subcarpeta nueva por ejecucion dentro de
`/home/ds/buckets/b1/C2/features/`. Las ejecuciones anteriores no se sobrescriben.

Para elegir rutas y recursos:

```python
%run ./feature_engineering_duckdb.py --input /ruta/datos.csv --output-dir /ruta/resultados --work-dir /tmp --memory-limit 4GB --threads 2
```

Las correcciones se aplican antes de crear features. Solo se anulan los ceros
de las variables y meses indicados; homebanking se anula completamente entre
201905 y 201909; los cierres se anulan para valores <= 0 en 201904 y 201907;
`mactivos_margen` cambia de signo en todos los meses.

Cada predictor numerico recibe cuatro columnas: `variable_lag_1`,
`variable_lag_2`, `variable_delta_1`, `variable_delta_2`. Los lags corresponden
al mes calendario exacto del mismo cliente. Si falta la fila del mes buscado,
o su valor ya corregido es nulo, el lag es nulo. El delta es actual menos lag,
calculado en DOUBLE. No se imputan los nulos. Se excluyen ID, mes y target de
la generacion de features. Los predictores de texto se conservan sin lags;
un predictor totalmente vacio se considera numerico y se registra esa decision.

Se excluyen exactamente los meses de 2020. En noviembre de 2019 se anulan
BAJA_2 y CONTINUA, conservando BAJA_1. En diciembre de 2019 se anula todo el
target. Los registros con target nulo se conservan. No se vuelve a generar
la clase de abandono.

El CSV se interpreta con punto decimal y reconoce como nulos los campos vacios,
NA, NaN, nan, NULL y null. No se ignoran filas con errores de parseo.
Los duplicados cliente/mes, claves nulas, meses invalidos, etiquetas de target
desconocidas y predictores numericos infinitos detienen el proceso.

## Archivos generados

- `competencia_02_202006_fe.csv`, `.parquet` y `.pkl`: mismo conjunto de filas y columnas.
- `integridad.json`: parametros, versiones, resultados de controles y estado final.
- `correcciones_por_mes.csv`: filas que cumplen cada regla, valores modificados y nulos antes/despues.
- `target_y_filas_por_mes.csv`: cobertura mensual y target antes/despues.
- `cobertura_historial.csv`: filas sin mes anterior o sin dos meses anteriores.
- `esquema_entrada.csv` y `esquema_salida.csv`: tipos de las columnas.
- `sql_features.sql`: consulta de generacion de features utilizada.

No se garantiza un orden de filas determinado. La clave es
`numero_de_cliente` + `foto_mes`. En pandas, el PKL usa tipos anulables para
conservar enteros con valores faltantes sin convertirlos a float.

Los lags se producen con joins y se verifican independientemente mediante
ventanas y distancias calendario. CSV y Parquet se releen con el esquema
esperado y se comparan firmas de todas las filas/columnas por mes. Son controles
probabilisticos basados en hashes, no una prueba matematica de igualdad. El PKL
se relee y se compara su esquema y una firma de contenido. Solo una ejecucion
con `estado: OK` en `integridad.json` termino todas las verificaciones. Si falla,
se conservan las salidas parciales y el informe de error para diagnostico.

## Memoria y disco

La base DuckDB y sus archivos temporales usan disco local, fuera del bucket.
Se necesita espacio para las tablas original, corregida y ampliada, ademas de
archivos temporales. La cantidad de columnas numericas se multiplica por cinco.
`--memory-limit` limita los buffers de DuckDB, pero no toda la memoria del proceso.

Exportar y volver a leer el PKL requiere que el DataFrame completo quepa en RAM,
mas el margen de conversion. El limite de DuckDB no limita pandas. DuckDB se
cierra antes de esta etapa. Si no alcanza la RAM, el proceso no se declara
completo; CSV y Parquet ya generados quedan disponibles.

## Prueba sintetica

Subir tambien `test_feature_engineering_duckdb.py` y ejecutar en una celda:

```python
import sys
!{sys.executable} -m unittest -v test_feature_engineering_duckdb
```

No lee el dataset real. Verifica correcciones, meses ausentes, cambio de anio,
propagacion de nulos, target, exportaciones, enteros grandes, duplicados y meses
invalidos. Las pruebas se omiten explicitamente si faltan dependencias.

Referencias de DuckDB: [lectura CSV](https://duckdb.org/docs/stable/data/csv/overview.html),
[exportacion COPY](https://duckdb.org/docs/stable/sql/statements/copy.html) y
[memoria y disco](https://duckdb.org/docs/stable/guides/performance/how_to_tune_workloads.html).
