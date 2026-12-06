# Feature engineering: negocio, macroeconomía e historial completo

`fe_base.py` es un script independiente basado en
`feature_engineering_duckdb_expcolab.py`. Conserva todos los registros del dataset,
incluidos los de 2020, y deja `clase_ternaria` intacta. Aplica las correcciones del
original antes de calcular negocio e historia. No necesita el script original,
el CSV macro ni el Excel para ejecutarse.

## Ejecución en Google Cloud / JupyterLab

Subir el script a la VM y ejecutar:

```python
%pip install duckdb "pandas>=2.0" pyarrow
%run ./feature_engineering_duckdb_macro.py
```

Entrada predeterminada:
`/home/ds/buckets/b1/C2/datasets/competencia_02_202006.csv`.
Salida: una carpeta nueva `fe_<fecha_UTC>/` dentro de
`/home/ds/buckets/b1/C2/features/`. No sobrescribe ejecuciones anteriores.
Las rutas de buckets son rutas de un bucket montado en la VM, igual que en el
script de referencia; no se requieren credenciales ni URLs `gs://` en el script.

Para elegir rutas y recursos:

```python
%run ./feature_engineering_duckdb_macro.py --input /home/ds/buckets/b1/C2/datasets/competencia_02_202006.csv --output-dir /home/ds/buckets/b1/C2/features --work-dir /tmp --memory-limit 4GB --threads 2
```

Para una ejecución local explícita, desde `Pipeline/FE`:

```powershell
python ./feature_engineering_duckdb_macro.py --input "C:\Users\pedro\OneDrive\Escritorio\MAESTRIA\Especializacion 2C 2026\DM_EyF_2026\Datasets\competencia_02_202006.csv" --output-dir ./resultados
```

El comando productivo procesa **todo** el archivo de entrada. Las pruebas
incluidas usan exclusivamente datos sintéticos y no ejecutan ese comando local.

## Correcciones conservadas

| Variables | Regla |
| --- | --- |
| `mrentabilidad`, `mrentabilidad_annual`, `mcomisiones`, `mpasivos_margen`, `ccomisiones_otras`, `mcomisiones_otras` | Convertir solamente ceros a NULL en 201905 y 201910. |
| `ctarjeta_visa_debitos_automaticos`, `mttarjeta_visa_debitos_automaticos` | Convertir solamente ceros a NULL en 201904. |
| `chomebanking_transacciones` | Convertir todos los valores a NULL entre 201905 y 201909, inclusive. |
| `Master_fultimo_cierre`, `Visa_fultimo_cierre` | Convertir valores <= 0 a NULL en 201904 y 201907. |
| `mactivos_margen` | Invertir el signo en todos los meses, calculando en DOUBLE. |

No se aplican las anulaciones del target de noviembre y diciembre de 2019 del
script de referencia. Los registros con target nulo también se conservan.

## Variables de negocio

| Nombre de salida | Cálculo sobre los valores ya corregidos |
| --- | --- |
| `c_payrroll` | Suma de `cpayroll_trx` y `cpayroll2_trx`. Se mantiene el nombre solicitado. |
| `m_payroll` | Suma de `mpayroll` y `mpayroll2`. |
| `m_prestamos` | Suma de `mprestamos_personales`, `mprestamos_prendarios` y `mprestamos_hipotecarios`. |
| `balance_net` | `mpasivos_margen - mactivos_margen`. |
| `ratio_prestamos_payroll` | `m_prestamos / m_payroll`, una sola columna. |
| `ratio_saldo_payroll` | `mcuentas_saldo / m_payroll`. |

Las sumas usan los componentes disponibles; si todos son nulos, el resultado es
nulo. Se calculan en DOUBLE. En los ratios, un denominador cero o nulo produce
NULL; un numerador nulo también. La resta de `balance_net` propaga nulos.

`balance_net` usa `mactivos_margen` **después** de invertir su signo. Por ejemplo,
si los valores originales son pasivos=7 y activos=5, los corregidos son 7 y -5,
y `balance_net` resulta 12.

## Indicadores macroeconómicos hardcodeados

Se incluyen exclusivamente `Riesgo_Pais`, `Empleo_Piv`, `IPC`, `PIB`, `Emae`, `TC`,
`Consumo_Piv`, `RIPTE`, `Desempleo` y `Badlar`. La constante `MACRO_DATA` contiene
los 24 meses de `Indicadores_Economicos_ARG.csv`, desde 201901 hasta 202012, en el
orden indicado por `MACRO_COLUMNS`. Se conservan los valores y la escala del CSV;
por ejemplo, `Riesgo_Pais` de 201901 es 6.76.

Cada fila recibe los indicadores de su mismo `foto_mes`. Si la entrada contiene
un mes sin cobertura hardcodeada, el proceso falla indicando los meses faltantes;
no elimina filas ni completa valores con meses posteriores. Para extender la
cobertura, actualizar la constante dentro del script.

Los datos suministrados no incluyen fechas de publicación ni versiones de las
series. La asociación solicitada usa el mes de referencia, sin desfase de
publicación: la exclusión de meses futuros en las ventanas no certifica que cada
indicador ya estuviera publicado al momento de una predicción histórica.

## Transformaciones temporales

Se generan ocho columnas por predictor numérico original y por cada variable de
negocio y macroeconómica. No se transforman `numero_de_cliente`, `foto_mes` ni
`clase_ternaria`. Los predictores de texto se conservan sin transformaciones; los
totalmente vacíos se consideran DOUBLE y esta decisión se registra en la auditoría.
No se generan transformaciones de otras transformaciones.

| Sufijo | Definición para el cliente de la fila actual |
| --- | --- |
| `_lag_1` | Valor del mes calendario exacto anterior. |
| `_lag_2` | Valor de dos meses calendario antes. |
| `_delta_1` | Valor actual menos `_lag_1`, en DOUBLE. |
| `_delta_2` | Valor actual menos `_lag_2`, en DOUBLE. |
| `_hist_max` | Máximo de todos los valores hasta el mes actual inclusive. |
| `_hist_min` | Mínimo de todos los valores hasta el mes actual inclusive. |
| `_hist_media` | Media de todos los valores hasta el mes actual inclusive. |
| `_hist_pendiente` | Pendiente OLS del valor contra el índice mensual calendario, usando todos los meses hasta el actual inclusive. |

**El historial incluye el mes actual: `foto_mes <= foto_mes_actual`. Se excluyen
todos los meses futuros.** No se limita la ventana a 3, 6 o 12 meses.
El índice temporal es `12 * año + mes`; la pendiente mide unidades de la variable
por mes, respetando meses ausentes y cambios de año. Restar una constante a este
índice, como hace el cálculo, no cambia la pendiente.

Los agregados ignoran valores nulos. Sin observaciones válidas hasta el mes actual, los cuatro
agregados son NULL. Con una sola observación válida, máximo, mínimo y media toman
ese valor, y la pendiente es NULL. Con dos o más observaciones válidas se calcula
la pendiente; una serie constante tiene pendiente cero. Si el mes exacto de un
lag falta o su valor es nulo, ese lag y su delta son NULL; no se buscan reemplazos
en meses más antiguos.

Ejemplo: para valores enero=10, febrero=20 y abril=40, en abril el lag 1 es NULL,
el lag 2 es 20, el delta 2 es 20, el máximo histórico es 40, el mínimo es 10,
la media es 70/3 y la pendiente es 10 por mes. Abril participa en sus propios agregados.

Las macros siguen la misma historia **por cliente** que las demás variables:
un cliente nuevo no tiene lags, aunque existan meses más antiguos en la constante
macro. Su máximo, mínimo y media coinciden con el indicador del mes actual, y su
pendiente es NULL por tener una sola observación. La tabla macro no crea
observaciones de clientes.

Si hay N predictores numéricos originales, se agregan 16 columnas de negocio y
macro, más `8 * (N + 16)` columnas temporales.

## Salidas y verificaciones

- `<nombre_entrada>_fe.csv`, `.parquet` y `.pkl`: mismas filas y columnas.
- `integridad.json`: parámetros, versiones, criterios, controles y estado final.
- `correcciones_por_mes.csv`: reglas aplicadas, valores modificados y nulos.
- `target_y_filas_por_mes.csv`: distribución del target y filas antes/después.
- `cobertura_historial.csv`: filas sin mes anterior o sin dos meses anteriores.
- `macro_utilizada.csv`: copia auditable de la tabla hardcodeada; es una salida,
  nunca una dependencia de entrada.
- `esquema_entrada.csv` y `esquema_salida.csv`: tipos DuckDB.
- `sql_negocio_macro.sql` y `sql_features.sql`: SQL ejecutado para generar variables.

Se controlan claves únicas/no nulas, meses válidos, categorías del target,
columnas requeridas, cobertura macro, nombres sin colisiones y valores finitos.
Se verifica que se conserven todas las claves, todos los meses y el target.

Los lags y deltas se verifican sobre **todas las filas**, usando ventanas LAG y
distancias calendario independientes de los joins de producción. Los cuatro
agregados históricos se verifican con un join explícito a meses anteriores y actual sobre
una muestra determinística de hasta 100 clientes por mes; máximo y mínimo se
comparan exactamente, media y pendiente con tolerancia `1e-8 * max(1, abs(referencia))`.
La finitud de los agregados se comprueba sobre todas las filas.

CSV y Parquet se releen y comparan mediante conteos, suma y XOR de hashes por mes.
Son verificaciones probabilísticas de contenido. El PKL se vuelve a leer y se
compara su esquema y SHA256 de hashes pandas. Solo `estado: OK` en
`integridad.json` indica una ejecución que completó todos los controles.
Ante un error, se conservan las salidas parciales y el informe de diagnóstico.

## Memoria y disco

DuckDB mantiene la base y sus temporales en disco local. Usar `--work-dir` en un
disco local con espacio suficiente, no en el bucket. `--memory-limit` limita los
buffers de DuckDB, no toda la RAM del proceso ni pandas.

Las ventanas se calculan en lotes de 20 variables y luego se unen por cliente/mes.
Se necesita disco para original, corregido, base enriquecida, lotes temporales y
resultado final. Los lotes se eliminan después de construir el resultado; la base
temporal se elimina al terminar. No se garantiza el orden de las filas de salida.

Como en el original, exportar y verificar el PKL exige cargar **todo el resultado
en RAM**, una copia a la vez. DuckDB se cierra antes de esa etapa. El resultado
tiene muchas más columnas que la entrada, por lo que la VM debe disponer de RAM
suficiente para pandas y las conversiones. Si esta etapa falla, CSV y Parquet ya
generados permanecen disponibles, pero la ejecución no queda marcada como OK.

## Pruebas sintéticas

Desde `FE`, con las dependencias instaladas:

```powershell
python -m unittest -v test_feature_engineering_duckdb_macro
```

Las pruebas verifican las ocho transformaciones para todos los predictores contra
un cálculo independiente en Python, meses ausentes, cambio de año, primer mes de
un cliente, series vacías, sumas parciales, ratios con cero, correcciones originales,
target intacto y los tres formatos exportados. También comprueban que modificar
valores futuros no altere resultados pasados, y rechazan entradas inválidas.

Para comparar la fuente macro y las correcciones, las pruebas necesitan además
`Indicadores_Economicos_ARG.csv` y `feature_engineering_duckdb_expcolab.py` en la
misma carpeta. Esos dos archivos **no son necesarios en producción**. No se lee
el dataset real de la competencia durante estas pruebas.

Validación local completada: 9 pruebas aprobadas con 24 filas sintéticas,
DuckDB 2.0.1, pandas 2.2.2 y pyarrow 16.1.0. No se ejecutó el dataset completo.
