# HANDOFF — EyFPipeline (DMEyF 2026, Segunda Competencia + Experimento Colaborativo)

Documento de traspaso para el agente que trabaje en este repo. Lo escribió un agente desde el repo hermano `../EyF` (el espacio personal del alumno en la materia), el 2026-11-18. Actualizado el mismo día con el material de la cátedra y del equipo. `../EyF` es de **solo lectura** para vos: consultalo, no lo modifiques.

Idioma: español rioplatense; los términos técnicos quedan en inglés.

---

## 1. Qué es este repo

Repo **compartido por el equipo** (Pedro Bosch, Pedro Franz y Segundo Molina). En algún momento va a ser público. Sirve para dos entregas que comparten datos, features y código:

| Entrega | Peso | Qué piden | Consigna |
|---|---|---|---|
| **A. Experimento Colaborativo** | 20% de la materia | ¿Las features supervisadas sacadas de un Random Forest mejoran al LightGBM baseline? Se entrega un video grupal. | `docs/catedra/notas_baseline_colaborativo.md` |
| **B. Pipeline productivo** (Segunda Competencia) | 40% de la nota de la segunda competencia | Un pipeline de entrenamiento (fábrica de modelos, offline) y uno de producción (≤15 min por mes) que generan scores y un reporte acumulativo. | `docs/catedra/consigna_pipeline_productivo.md` y `docs/catedra/pipeline_competencia_2.html` |

Hoy el experimento A vive en notebooks del equipo que **no están en este repo** (ver §9). El objetivo es pasar todo a scripts:
1. Una **fábrica de modelos** (entrenamiento offline, en Google Cloud): FE → BO → evaluación → reentreno → catálogo de modelos. Los experimentos de A son configuraciones de esta fábrica.
2. Un **pipeline de producción** que lee `input/<yyyymm>.csv`, aplica modelos del catálogo y escribe `output/churn_<yyyymm>.csv` y el reporte.

**Confirmado por el alumno (2026-11-18):** el repo cubre las dos entregas. **Orden: primero la parte del alumno en el experimento colaborativo (A), después terminar el pipeline (B).** El alumno es de la comisión de los lunes, así que la consigna B aplica tal cual.

## 2. Mapa del repo

```
HANDOFF.md, CLAUDE.md, README.md, TASKS.md
docs/
  arquitectura.md                  la arquitectura del pipeline, con diagramas
  simulacion/pipeline.html         simulación animada de la arquitectura (se mantiene al día, §6.9)
  adr/                             decisiones de arquitectura
  catedra/                         consignas de la cátedra (no se editan)
    notas_baseline_colaborativo.md   baseline del colaborativo + formato de entrega (video)
    consigna_pipeline_productivo.md  consigna técnica y criterios de evaluación del pipeline
    pipeline_competencia_2.html      slides de clase: los dos pipelines y las 5 preguntas de diseño
  equipo/                          diseño y avances del equipo (borradores)
    diseno_experimental_resumen_v2.md    las 3 variantes (logística, probabilidades RF, perfiles RF)
    diseno_experimental_rf_perfiles.md   detalle de la variante perfiles: v2 y v2.1, meses, límites (con gráficos embebidos)
    slides_experimento_colaborativo_borrador.pdf  slides de la presentación, con resultados parciales
  referencias/06_paper_facebook_ctr_2014.md  lectura del paper base (He et al. 2014)
  baseline/modelo_baseline.ipynb   notebook baseline del equipo (el grupo control del colaborativo, §4.1)
referencia/fe_duckdb/              feature engineering que ya usó el equipo (insumo, no es código del pipeline)
  feature_engineering_duckdb.py    correcciones + lags/deltas 1 y 2 con DuckDB
  FEATURE_ENGINEERING.md           cómo se usa y qué garantiza
  sql_features.sql                 la consulta generada
  reportes_corrida/                reportes de la corrida que produjo el parquet de data/features/
referencia/modelos_baseline_equipo_manifiesto.csv  SHA-256 de los 6 modelos del baseline + su ganancia en 201910 (fixture)
data/                              (fuera de git)
  competencia_02_crudo.csv.gz      dataset crudo completo
  features/competencia_02_202006_fe.parquet  salida del FE del equipo
  modelos_baseline_equipo/         los 6 LightGBM finales del notebook (55 MB c/u, 2689 árboles)
```

## 3. Datos (verificado el 2026-11-18)

**`data/competencia_02_crudo.csv.gz`** (711 MB). Tiene 154 columnas y **ninguna de clase**, con 32 meses de **201901 a 202108**: de 123.916 filas en 201901 a 164.647 en 202108. Separador `,`, con encabezado.

**`data/features/competencia_02_202006_fe.parquet`** (842 MB) es la salida de `referencia/fe_duckdb/`:
- 1.563.565 filas: los 12 meses de 2019.
- 763 columnas: 2 claves, `clase_ternaria` y 152 variables × (original, lag 1, lag 2, delta 1, delta 2).
- Se generó desde `competencia_02_202006.csv`, un archivo **con** `clase_ternaria` hasta 202006 que **no está en el repo**. Los conteos de clase por mes están en `reportes_corrida/target_y_filas_por_mes.csv`.
- Etiquetas con guion bajo: `BAJA_1`, `BAJA_2`, `CONTINUA` (en la Primera Competencia eran `BAJA+1` y `BAJA+2`). En 201911 solo queda `BAJA_1` y en 201912 no hay clase.
- El FE aplica estas correcciones antes de crear features (detalle en `reportes_corrida/correcciones_por_mes.csv`):
  - ceros → NULL en `mrentabilidad`, `mcomisiones`, `mpasivos_margen`, etc. en 201905 y 201910, y en los débitos automáticos de Visa en 201904
  - `chomebanking_transacciones` en NULL entre 201905 y 201909
  - cierres ≤ 0 en NULL en 201904 y 201907
  - cambio de signo de `mactivos_margen`

**Reglas de uso de meses (de las consignas):**
- Las estrategias y los modelos se definen **solo con 201901–201912**. 201912 no tiene target.
- **Colaborativo:** train 201903–201906, validación (BO) 201908, test 201910 (solo para la comparación final). 201911 y 201912 no se usan.
- **Pipeline:** hay que dejarlo funcionando con la secuencia **202001 → 202006** como archivos de entrada simulados. En la clase, la cátedra entrega 202007, 202008 y 202009.
- El `.gz` llega hasta 202108, mucho más allá de lo permitido. **Nada a partir de 202001 se usa para entrenar ni para decidir.** De 202001 a 202006 solo se usan para generar los CSV de `input/` (sin clase), y lo posterior a 202006 no se toca. Que el código lo haga cumplir.
- **Armado de datos (decisión del alumno, 2026-11-18):** el CSV con clase de la cátedra (`competencia_02_202006.csv`) pesa más de 10 GB y **no se va a bajar**. El pipeline arma sus datos desde `data/competencia_02_crudo.csv.gz`, y eso es una etapa más (la etapa 1, §7):
  - Reconstruye `clase_ternaria`: BAJA_1 si el cliente no está en t+1, BAJA_2 si está en t+1 pero no en t+2 (ver `../EyF/competencia/preparar_datos.py`). Usa las etiquetas con guion bajo del parquet del equipo.
  - Aplica las mismas anulaciones: en 201911 solo queda BAJA_1 y en 201912 no hay clase.
  - Verifica los conteos contra `target_y_filas_por_mes.csv`, columna `entrada`. Ese CSV salió del archivo de la cátedra, así que valida la reconstrucción.
  - Verifica las features contra `data/features/competencia_02_202006_fe.parquet`.
  - Mientras tanto, la fase A puede leer el parquet del equipo directamente.

## 4. Entrega A — Experimento Colaborativo

**Baseline de la cátedra** (`notas_baseline_colaborativo.md`):
- Datos: 2019.
- Features: lag y delta 1 y 2.
- Train: 201903–201906 completos, sin sampling, con BAJA+1 y BAJA+2 juntas como positivo.
- Optuna sobre `num_leaves`, `learning_rate`, `min_data_in_leaf`, `feature_fraction` y `bagging_fraction`, con `bagging_freq` ≥ 1. Los rangos los define el equipo.
- El AUC en 201908 ordena la BO y hace early stopping.
- Test: ganancia en 201910, solo para comparar.

Es "una referencia": cada experimento la puede adaptar, acordándolo con el tutor.

### 4.1 El baseline real del equipo (`docs/baseline/modelo_baseline.ipynb`)

> **Desde el 2026-12-05 (ADR 0019): el baseline de PRODUCCIÓN es el de `experimentos/base/`** (Pedro): FE `equipo-v2` con 1.514 columnas (`comun/features.py`) y 9 LightGBM del trial 7, entrenados con 201903–201910, que se usan tal cual. Sus desvíos son D10–D13 en `docs/DESVIOS_BASELINE.md`. Lo que sigue en esta sección es el baseline del **colaborativo** (entrega A), que no cambia.

Es el grupo control contra el que se comparan todas las variantes. La conversión a scripts tiene que reproducir **esto**, no las notas de la cátedra. Las diferencias con las notas están marcadas con ⚠.

**Regla del alumno:** ante una diferencia entre las notas y el baseline del equipo, gana el del equipo, y la diferencia se registra en **`docs/DESVIOS_BASELINE.md`** (D1–D8 por ahora). Si aparece una nueva al portar el código, sumala ahí y marcá la línea con `# DESVÍO D<n>`.

| Aspecto | Notebook del equipo |
|---|---|
| Datos | `competencia_02_202006_fe.parquet`, leído entero con pandas |
| Predictores | las 762 columnas restantes después de sacar `clase_ternaria` y las columnas auxiliares. ⚠ **Incluye `numero_de_cliente` y `foto_mes` como features** (se confirma en `feature_names` de los modelos). |
| Target | `clase_binaria2` = 1 si `clase_ternaria != 'CONTINUA'` (BAJA_1 ∪ BAJA_2) |
| BO: train / valid | 201903–201906 (506.871 filas) / 201908 (131.775 filas) |
| Espacio de búsqueda | `num_leaves` 5–200 (log), `feature_fraction` 0.2–0.4, `bagging_fraction` 0.2–0.6, `min_gain_to_split` 0.01–0.85, `min_sum_hessian_in_leaf` 1–150 (log). ⚠ `learning_rate` está **fijo en 0.005** y `min_data_in_leaf` **fijo en 0**: no se buscan, aunque las notas los listan. |
| Fijos | `objective=binary`, `metric=auc`, `max_bin=31`, `bagging_freq=1`, `feature_fraction_bynode=0.2`, `is_unbalance=True`, `boost_from_average=True`, `feature_pre_filter=False`, `seed=12` |
| Optimización | TPE (`seed=12`, `n_startup_trials=20`), estudio `Baseline_v1` en SQLite (la base no vino). Hasta 15.000 rondas con early stopping de `50 + 5/lr` = 1.050 rondas. Unos 10 min por trial. Se corrieron 67 trials en dos sesiones y el 67 se cortó a mano. |
| Mejor trial | #56: AUC 0.93134. `num_leaves=182`, `feature_fraction=0.38217`, `bagging_fraction=0.54660`, `min_gain_to_split=0.80009`, `min_sum_hessian_in_leaf=116.416`, `best_iter=2689` |
| Corte | ganancia en 201908 con el modelo de 201903–06 → máximo en **4.500 envíos** (209.55M) |
| Final | ⚠ entrenado con **201903–201908** (no 03–06), 2.689 rondas fijas, semillas 1977, 1978, 2000, 2001, 2003 y 2007. Los modelos están en `data/modelos_baseline_equipo/`. |
| Test 201910 | media de las ganancias de las 6 semillas: **288.75M a 4.500** (el corte de agosto) y **288.567M a 4.000** (el corte de las slides) |

**Verificado el 2026-11-18:** los 6 modelos guardados, aplicados a 201910 del parquet, reproducen esos números exactos. Las huellas y las ganancias por semilla están en `referencia/modelos_baseline_equipo_manifiesto.csv`. Es el test de aceptación de la conversión: con los mismos hiperparámetros y semillas, los modelos regenerados tienen que dar esas ganancias. Si no salen idénticos (ver la nota de determinismo de abajo), la diferencia tiene que quedar explicada.

Cosas del notebook para **no** portar tal cual. No cambian los resultados, pero hay que entenderlas:
- `clase_peso` y `clase_binaria1` comparan contra `'BAJA+2'`/`'BAJA+1'`, pero el parquet usa `BAJA_2`/`BAJA_1`. Por eso todos los pesos quedan en 1.0 y `clase_binaria1` queda toda en 0. No afectan porque la BO y el final no usan pesos ni `binaria1`. `lgb_gan_eval` está definida y nunca se usa.
- Los modelos se entrenaron sin `deterministic` ni `force_row_wise` y con `num_threads=0`. Puede que con otra máquina o cantidad de threads no salgan bit a bit iguales. Medirlo.
- El corte quedó escrito a mano (`corte_manual = 4500`). Coincide con el máximo de agosto, pero el pipeline lo tiene que **calcular** desde agosto. Las slides informan 4.000: unificar con el equipo.
- Que `numero_de_cliente` y `foto_mes` sean features es una decisión heredada y discutible: el id no generaliza y el mes cambia en producción. Para el colaborativo se mantiene (ceteris paribus con el equipo). Para el pipeline B, evaluar sacarlos como un cambio aparte.

**Diseño del equipo** (`docs/equipo/`). Hipótesis H1: los splits y predicciones del RF capturan interacciones que, codificadas como variables, mejoran a LightGBM. H0: ninguna representación RF mejora la ganancia. Hay tres variantes:

| # | Variante | Estado |
|---|---|---|
| 1 | Hojas del RF → one-hot → regresión logística regularizada (adaptación del paper) | pendiente: **es la parte del alumno** (§4.2) |
| 2 | Probabilidades RF (media, desvío, P10–P90, rango, IQR) como features de LGBM | pendiente |
| 3 | Perfiles de hojas: proporción de árboles cuyo último split usa cada variable. v2 = HP del baseline; v2.1 = LGBM reoptimizado | hecho, en notebooks |

Calendario del equipo:

| Etapa | Ajuste | Evaluación |
|---|---|---|
| Optuna del RF | 201903–05 | AUC en 201906 |
| RF definitivo | 201903–06 | features OOB en 201903–06; con todos los árboles en 07, 08 y 10 |
| LGBM de desarrollo | 201903–06 | 201908 |
| LGBM final, 6 semillas | 201903–08 | ganancia en 201910 |

Resultados parciales (slide 8: octubre, 4.000 envíos, media de 6 semillas, en millones): baseline **288.567**, perfiles con HP fijos **293.333 (+1.65%)**, perfiles reoptimizados **291.683 (+1.08%)**. Las curvas se cruzan según el corte.

Antecedentes que el diseño tiene que tener en cuenta:
- **Un compañero de otro equipo** (`../EyF/research/Baseline y features RF.html`) encontró que un control sin target (un embedding no supervisado) **empata** con las features RF (+3.4M contra +3.1M). Sin ese control no se puede atribuir la mejora al RF. Sumarlo como variante.
- **La Primera Competencia** (`../EyF/competencia/experimentos/037*`): usar las hojas del RF como features perdió −46M (como categóricas) y −12M (como numéricas).
- **El tutor** pidió mostrar qué aporta el RF que no aporte una iteración más de LightGBM. El control natural es stacking o blend con un LGBM out-of-fold.

### 4.2 La parte del alumno: variante 1, árboles + regresión logística

**Qué es:** una replicación del paper de Facebook/Meta (He et al. 2014, lectura en `docs/referencias/06_paper_facebook_ctr_2014.md`). Un modelo de árboles transforma cada fila en el vector de hojas donde cae, ese vector se codifica one-hot y sobre esa representación se ajusta una regresión logística regularizada. **El alumno no espera que le gane a LightGBM.** El objetivo es probar el método, medirlo bien y entender por qué rinde lo que rinde. Que el híbrido pierda contra el baseline es un resultado válido y hay que reportarlo igual de bien.

**Diseño del equipo** (`docs/equipo/diseno_experimental_resumen_v2.md`, variante 1). Generador de árboles = **Random Forest**: "entrenar un par de RF y después las logísticas".

| Etapa | Meses | Por qué |
|---|---|---|
| Generador RF (desarrollo) | ajuste 201903–201905 | |
| Regresión logística (desarrollo) | ajuste sobre las hojas de **201906**, un mes que el RF no vio | Evita el leakage de ajustar la LR con hojas de filas que el RF ya usó: no hace falta OOB |
| Selección (C de la LR, configuración del RF) | AUC en **201908** (y la curva de ganancia para elegir el corte) | La misma regla que el baseline |
| Final | ganancia en **201910**, con el corte elegido en agosto | El diseño dice "se reentrena según el calendario común, desplazando generador e híbrido". **Propuesta:** RF con 201903–201907 y LR con las hojas de 201908, para usar datos hasta agosto como el baseline final y que la LR siga viendo un mes que el RF no vio. **Confirmar con el alumno antes de correr el final** y registrarlo en `DESVIOS_BASELINE.md` si se aparta del baseline. |

**Cambio de diseño (decisión del alumno, 2026-11-18): el reparto de meses pasa a ser un eje del experimento.** Hay que avisarle al equipo, porque el resumen del diseño dice "LR en 201906, mes no visto por el generador".
- **separado**: generador 03–05 y LR 06, lo de la tabla de arriba. Sin reuso de filas, pero la LR tiene unas 1.250 bajas.
- **mismos**: generador y LR con 03–06, el mismo calendario que el baseline. La LR tiene unas 5.000 bajas y aprende sobre hojas armadas con esas filas (reuso del train). Eso **no infla** la evaluación, porque agosto no lo ve nadie: si daña, se ve como peor rendimiento en 201908. El paper, por lo que se entiende, tampoco separa los datos de árboles y LR (tiene cientos de millones de filas).
- **201907 no entra en desarrollo**: al predecir agosto, el último mes con clase conocida es junio.
- **Generadores**: RF de 12, 32 y ~109 hojas por árbol (300 árboles, un solo eje) y LightGBM de 500 árboles × 12 hojas (la versión literal del paper, `docs/v1_lgbm_hojas_lr.md`). La grilla es C ∈ {1e-4 … 1}. La config está en `experimentos/v1_rf_lr/config.py`.
- **El final** hereda el reparto ganador, desplazado hasta 201908. Por ejemplo, con "mismos": generador y LR con 03–08, igual que el baseline (D4). Hay que confirmarlo.

Comparaciones (siguen la estructura del paper, que compara árboles solos, LR sola e híbrido):

| Brazo | Qué es | Para qué |
|---|---|---|
| Baseline LGBM | §4.1, los modelos ya guardados | referencia común del equipo |
| RF solo | el score del mismo RF generador | sale gratis; ¿la LR agrega algo sobre el RF que la alimenta? |
| LR sola | logística sobre las variables originales (imputadas y estandarizadas, o binneadas) | el "LR only" del paper: ¿cuánto aporta la transformación con árboles? |
| **RF hojas + LR** | el híbrido | la hipótesis |
| (opcional) LGBM hojas + LR | la variante literal del paper, que usa GBDT | ¿el generador importa? Es barato reusando un baseline guardado, y `predict(pred_leaf=True)` da las hojas |

"Un par de RF": al menos dos configuraciones del generador, por ejemplo una chica y regularizada y otra con la mejor configuración de una BO corta. El tamaño del one-hot depende de eso. Para tener 6 curvas comparables con las 6 semillas del baseline, la semilla varía en el **RF** (la LR con `liblinear` o `saga` es prácticamente determinista).

Métricas: ganancia (curva y media de 6 semillas al corte de agosto), AUC y, como en el paper, **Normalized Entropy y calibración**. `is_unbalance` en el baseline (D3) descalibra a LightGBM, y eso hay que tenerlo en cuenta al comparar.

Notas de implementación (verificar, no son medidas):
- Hojas: `RandomForestClassifier.apply(X)` devuelve una matriz filas × árboles de ids de hoja. Se codifica con `OneHotEncoder(handle_unknown='ignore')` ajustado en el mes de ajuste de la LR, en formato **sparse**.
- Dimensión: ≈ árboles × hojas por árbol columnas, con exactamente "árboles" valores no nulos por fila. Con 300 árboles de profundidad ≤ 10 quedan menos de 300k columnas y unos 40M no nulos para un mes: entra en RAM. Con los 1.000 árboles de profundidad 30 del RF de perfiles, no conviene. Medir antes.
- Faltantes: sklearn ≥ 1.4 acepta NaN en RandomForest. El RF de perfiles del equipo imputa con medianas aprendidas en el ajuste. Elegir uno y documentarlo, y para la "LR sola" imputar igual.
- LR: L2 (o L1 para ver cuántas hojas sobreviven). Buscar `C` en una grilla chica por AUC en 201908. `class_weight` queda como decisión explícita.
- Clientes: un RF entrenado con 201903–05 vio otras fotos de los mismos clientes que aparecen en 201906. Es la misma limitación que se le reconoce al OOB (va en "Limitaciones").
- Punto de partida para los hiperparámetros del RF: el compañero de otro equipo usó 300 árboles, profundidad 10 y mínimo 200 filas por hoja (`../EyF/research/Baseline y features RF.html`).

**Formato de entrega:** un video grupal con hipótesis, diseño, limitaciones, resultados, y conclusiones con próximos pasos. La bibliografía va por Zulip. El cap. 8 de `../EyF/docs/DMEyF_2026.md` describe la dinámica de los grupos A y B.

## 5. Entrega B — Pipeline productivo (resumen de la consigna)

- **Entrada:** `input/<yyyymm>.csv`, separado por coma, con encabezado y sin clase. Cada archivo se procesa **una sola vez**. Se dispara a mano.
- **Salida:** `output/churn_<yyyymm>.csv` con `numero_de_cliente`, `probabilidad` y `enviar` (1/0). Se pueden agregar campos con valor comercial.
- **≥ 2 modelos o estrategias** corriendo, pero **una sola recomendación** por cliente. Las demás se comparan en el reporte.
- **≤ 15 minutos por mes**, desde que se copia el archivo hasta que están la salida y el reporte. Las slides dicen "en una laptop". Se puede reentrenar mes a mes si entra en ese tiempo.
- **Reporte acumulativo**, actualizado con cada mes. Algunas métricas se pueden calcular sin clase (drift, distribución de scores); otras recién dos meses después, cuando se conoce la clase. Hay que guardar el estado entre meses.
- **Stack:** libre; "un script o una secuencia de scripts es una excelente elección".
- **Antes de la clase:** dejarlo probado con 202001 a 202006, con un README claro, y compartir el repo de GitHub (la fecha y los usuarios están "a definir").
- **Criterios (en partes iguales, compensables):**
  - calidad y estabilidad de los scores
  - exploración (alejarse del baseline, con justificación)
  - medición (qué informa el reporte y cómo)
  - industrialización (claro, reemplazable, operable por todo el equipo)
- Las slides (`pipeline_competencia_2.html`) separan **entrenamiento** (lento, offline) de **producción** (rápida, sin optimizar: carga modelos ya hechos y a lo sumo recalibra). Plantean 5 preguntas de diseño: historia, features, entrenamiento, producción y reporte. Contestalas por escrito en un documento de arquitectura antes de codificar.

## 6. Requisitos no negociables

1. **Reproducible y determinista.** Mismas semillas + mismo entorno = mismo resultado. Lecciones de `../EyF` (ver `../EyF/competencia/REPRODUCIR.md` §0 y la regla 8 de `../EyF/CLAUDE.md`):
   - **Orden de filas fijo** al cargar (`ORDER BY foto_mes, numero_de_cliente`). El FE del equipo avisa que "no se garantiza un orden de filas"; sin ordenar, el OOB del RF, el sampling y los folds cambian entre corridas.
   - LightGBM con `deterministic=True` y `force_row_wise=True` (ver `PARAMS_BASE` en `../EyF/competencia/src/validacion.py`).
   - La semilla se pasa a **todo** el azar: LightGBM, el sampler de Optuna, RF y bootstrap, particiones.
   - Versiones fijadas y un chequeo rápido de determinismo (modelo: `../EyF/competencia/verificar_determinismo.py`).
   - Modelos y predicciones guardados con huella SHA-256 en un manifiesto versionado (modelo: `../EyF/competencia/src/modelos.py`).
2. **Semillas en la configuración, nunca escritas en el código.** **Decisión (2026-11-18):** se usan las del equipo, `12` para Optuna y RF y `[1977, 1978, 2000, 2001, 2003, 2007]` para los LightGBM finales, en un solo archivo de configuración. Ahí tiene que quedar un comentario que diga que **pueden cambiarse más adelante** (por ejemplo, por las semillas propias de cada integrante, que la materia pide; las del alumno están en `../EyF/competencia/src/config.py`). Con las semillas centralizadas, cambiarlas es tocar una sola línea.
3. **Ceteris paribus:** un experimento es un archivo de configuración que cambia un solo eje respecto del baseline.
4. **Integridad de meses:** la regla de §3, aplicada por el código (falla si se configura un mes prohibido).
5. **Paridad entre entrenamiento y producción:** las features se calculan con **el mismo código** en los dos pipelines. Producción recibe un mes crudo y necesita la historia (lag 2 = dos meses antes). Las correcciones por mes del FE del equipo están definidas solo para 2019. Hay que decidir qué hacer en meses nuevos y dejarlo documentado.
6. **Repo público:** nunca commitear datos, modelos, credenciales de GCP, tokens ni `.env`. Nada de rutas absolutas: el FE del equipo trae `/home/ds/buckets/b1/C2` como default, y eso pasa a configuración.
7. **Código simple y explicado.** Hay examen individual sin LLMs sobre el código, y la consigna B evalúa que *todo el equipo* pueda operar el pipeline. Funciones cortas, comentarios con el porqué, sin abstracciones de más.
8. **Fidelidad:** la primera versión en scripts reproduce el baseline y el FE del equipo (mismas columnas, mismos valores). Las mejoras van después, cada una en un cambio separado.
9. **La documentación de la arquitectura acompaña al cambio.** Todo cambio de arquitectura (Terraform, los pasos del job, un ADR nuevo o que cambia de estado, tiempos medidos nuevos) actualiza, en el mismo commit, `docs/arquitectura.md` y la simulación `docs/simulacion/pipeline.html`. La simulación saca todo de dos bloques JSON al principio del archivo (`arquitectura`: piezas, recursos de Terraform, permisos, pasos y ADR; `tiempos`: segundos por paso y límites). `tests/test_simulacion.py` la compara con Terraform, con `PASOS` de `pipeline/produccion.py` y con `docs/adr/README.md`, y corre con `make test`. Si falla, la simulación quedó vieja: se arregla el JSON, no el test. Si cambia el flujo de un mes (un paso nuevo con otra lógica, otro disparador, más de un job), también se revisan a mano los escenarios animados del JS.

## 7. Arquitectura propuesta (a validar contra las consignas y el equipo)

**Fábrica de modelos** (Google Cloud, offline). Cada etapa es idempotente y reanudable, así una spot VM que se interrumpe retoma donde quedó:

| # | Etapa | Entrada → salida |
|---|---|---|
| 1 | Datos | crudo `.gz` → parquet por mes, recortado a 2019, con `clase_ternaria` reconstruida y verificada |
| 2 | Features | parquet → features (portar `referencia/fe_duckdb/` y verificar igualdad contra `data/features/`) |
| 3 | Features RF (opcional) | RF + perfiles, probabilidades u hojas, OOB en train (la entrega A) |
| 4 | BO | base de Optuna en SQLite, que se puede reanudar → mejores hiperparámetros |
| 5 | Entrenamiento final | HP × semillas → modelos + manifiesto de huellas |
| 6 | Evaluación | curvas de ganancia en 201910, Δ pareado por semilla contra el baseline |
| 7 | Catálogo | modelos + versión del FE + corte de envíos elegido **antes** de ver 201910 |

**Producción** (local o VM chica, ≤15 min): `python -m pipeline.produccion <yyyymm>`.
1. Toma `input/<yyyymm>.csv`, lo valida (esquema y drift) y lo agrega a la historia.
2. Calcula las features con el mismo código de la fábrica.
3. Aplica ≥ 2 estrategias del catálogo, elige una y escribe `output/churn_<yyyymm>.csv`.
4. Etiqueta los meses viejos cuya clase ya se puede deducir y actualiza el reporte.
5. Marca el archivo como procesado.

**Google Cloud:** las slides y el FE sugieren el entorno estándar de la cátedra, con el bucket montado en `~/buckets/b1` (ver `../EyF/docs/DMEyF_2026.md`, Google Cloud). La VM es descartable y el bucket guarda datos y salidas. Usar apagado automático, `tmux` o `nohup` con logs, y un modo chico (`--muestra`) para probar en local antes de gastar créditos. Credenciales por cuenta de servicio o `gcloud auth`, nunca un JSON dentro del repo.

## 8. Lecciones de `../EyF` que aplican

- Medir cuánto tarda **un** modelo antes de comprometer horas de VM (las estimaciones se erraron hasta por 2×). Para producción, medir el tiempo total del mes desde el principio.
- Fijar las reglas de decisión antes de mirar el test. El corte de 4.000 envíos está escrito a mano en las notebooks, y el resumen del diseño dice que se elige por la máxima ganancia en agosto. Unificar con un corte que salga de agosto.
- Con un solo mes de test, ±3M es ruido. Comparar distribuciones por semilla, y si se puede, más de una ventana.
- Registrar también lo que no funcionó.

## 9. Preguntas para el alumno

Resueltas el 2026-11-18:
- **Alcance:** las dos entregas; primero A (la parte del alumno en el colaborativo), después B.
- **Baseline:** `docs/baseline/modelo_baseline.ipynb` + los modelos en `data/modelos_baseline_equipo/` (§4.1).
- **Semillas:** las del equipo, con un comentario de que pueden cambiar (§6.2).
- **Comisión:** el alumno es de la de los lunes; la consigna B aplica.
- **Slides con nombres:** se versionan tal cual.
- **La parte del alumno:** la variante 1, árboles RF + regresión logística (§4.2). Es una replicación del paper; no se espera que le gane a LightGBM.
- **Calendario:** el de las notas de la cátedra, también para el pipeline B (201911 solo BAJA_1, 201912 sin clase). El de las slides `pipeline_competencia_2.html` no se usa.
- **CSV de la cátedra:** no se baja (más de 10 GB). El pipeline arma los datos desde el crudo y verifica contra el parquet y los conteos (§3).

Abiertas:
1. Meses del final de la variante 1: depende del reparto que gane en desarrollo (§4.2). Con "separado", RF con 201903–07 y LR con 201908; con "mismos", los dos con 201903–08. Hay que confirmarlo antes de correr el final.
2. Las notebooks de perfiles (v2 y v2.1, `Comparacion_ganancias.ipynb`) no hacen falta para la variante 1. Solo si después se portan los perfiles.
3. Falta `test_feature_engineering_duckdb.py`, que `FEATURE_ENGINEERING.md` menciona. Se puede escribir un test equivalente al portar el FE (fase B).
4. GCP: proyecto, región, tipo de VM y créditos. El notebook corrió en el entorno estándar con el bucket en `/home/ds/buckets/b1/C2/` y Python 3.14. ¿Se sigue usando ese?
5. ¿Fecha y usuarios para compartir el repo de GitHub? (Crear el remoto y hacer push lo decide el alumno.)

## 10. Referencias en `../EyF`

| Archivo | Para qué |
|---|---|
| `../EyF/CLAUDE.md` | contexto de la materia, reglas de integridad y forma de trabajo |
| `../EyF/docs/DMEyF_2026.md` | libro de la materia; cap. 8 = Experimentos Colaborativos; secciones de Google Cloud |
| `../EyF/research/Baseline y features RF.html` | informe de otro equipo: baseline b000/b001 y x001–x003 (el control que empata) |
| `../EyF/competencia/REPRODUCIR.md` | cómo se logró el determinismo y qué falló antes |
| `../EyF/competencia/preparar_datos.py` | reconstrucción de `clase_ternaria` con DuckDB |
| `../EyF/competencia/src/` | `ganancia.py`, `historia.py` (lags con orden fijo), `validacion.py` (`PARAMS_BASE`), `modelos.py` (huellas), `config.py` (semillas) |
| `../EyF/competencia/experimentos/037*` | antecedente de hojas de RF como features |
| `../EyF/clases/z401_Fuego_contra_fuego.ipynb`, `z501_cluster_rf.py`, `z701_drifting.ipynb` | RF y drift (PSI) de la cátedra, útiles para el reporte |

El código de `../EyF/competencia/src/` se puede copiar y adaptar, pero este repo tiene que funcionar solo, desde un clon y sin `../EyF`.

## 11. Primeros pasos sugeridos

**Fase A (colaborativo, primero):**
1. Configuración + carga de datos: leer el parquet del equipo **ordenado por clave**, con las semillas centralizadas, la guarda de meses y las funciones comunes de ganancia (curva, corte de agosto) y métricas (AUC, NE, calibración).
2. Baseline como referencia (§4.1): cargar los 6 modelos guardados y reproducir `referencia/modelos_baseline_equipo_manifiesto.csv` (es rápido; ya se verificó que da exacto). Guardar sus predicciones de 201908 y 201910 para la comparación. Reentrenarlo no hace falta para la variante 1; la BO completa (≈11 h) no se repite.
3. Variante 1 (§4.2), en desarrollo (RF 201903–05 → LR en 201906 → AUC y ganancia en 201908):
   - Antes, medir tiempo y memoria con **un** RF y una LR.
   - Correr los brazos RF solo, LR sola y RF hojas + LR, con dos configuraciones de RF.
4. Final de la variante 1 en 201910 con 6 semillas de RF, con los meses confirmados (§9, pregunta 1) y el corte elegido en agosto.
5. Tabla y curvas contra el baseline: Δ pareado por semilla, más AUC, NE y calibración. Escribir el README del experimento (hipótesis, diseño, limitaciones, resultados) para alimentar el video.

**Fase B (pipeline, después):**
6. `docs/arquitectura.md`: respuestas a las 5 preguntas de las slides y decisiones de meses (las de las notas), sin código.
7. Etapa 1 de armado de datos: desde el crudo, reconstruir la clase y verificar contra `target_y_filas_por_mes.csv`. Después, las features, verificando igualdad contra `data/features/competencia_02_202006_fe.parquet`.
8. Generar `input/202001.csv` … `input/202006.csv` desde el crudo y un esqueleto de producción que corra en ≤15 min.

## 12. Estado

| Fecha | Qué |
|---|---|
| 2026-11-18 | Repo creado: handoff, `CLAUDE.md`, `README.md`, `.gitignore`, lectura del paper. |
| 2026-11-18 | Se ordenó el material del alumno: consignas → `docs/catedra/`, diseño y slides del equipo → `docs/equipo/`, FE del equipo → `referencia/fe_duckdb/`, dataset y parquet → `data/`. Se borró una segunda copia byte a byte idéntica de los archivos de FE. Se verificó el contenido del crudo y del parquet (§3). Sin código todavía. |
| 2026-11-18 | Llegó el baseline del equipo. El notebook pasó a `docs/baseline/` y los 6 modelos a `data/modelos_baseline_equipo/`. Se documentó el baseline real (§4.1) con sus diferencias contra las notas. Se verificó que los modelos reproducen 201910 (288.567M a 4.000, 288.75M a 4.500) y se guardó el manifiesto. Respuestas del alumno incorporadas (§1, §6.2, §9). |
| 2026-11-18 | Se definió la parte del alumno: variante 1, RF hojas + LR (§4.2), con brazos de control y propuesta de meses para el final. Calendario: el de las notas. El CSV de la cátedra no se baja: el armado de datos desde el crudo es parte del pipeline (§3). Fase A reordenada (§11). |
| 2026-11-18 | **Fase A, pasos 1–3.** (1) `comun/`: config con rutas relativas (`EYF_DATA`/`EYF_WORK`) y semillas centralizadas, guarda de meses, lectura con `ORDER BY`, ganancia y métricas (AUC, NE, calibración), con tests. `requirements.txt` fijado (Python 3.14.2, los mismos pins que `../EyF`); `.venv/` local. (2) `experimentos/baseline/referencia.py` reproduce **exacto** el manifiesto (288,567M a 4.000; 288,750M a 4.500) y es determinista en dos corridas. El corte 4.500 se calcula desde la curva de desarrollo de agosto del notebook (transcripta). Las predicciones de 201908 de los modelos finales son **in-sample** (D4: AUC 0,997) y no se comparan. Baseline en 201910: NE 1,68 y calibración 6,4× por `is_unbalance`. (3) `experimentos/v1_rf_lr/medir_costo.py`: con un RF de 300 árboles, profundidad 10 y ≥200 filas por hoja, el ajuste tarda ≈3 min en una M4 de 16 GB, con un pico de 5 GB. El one-hot queda en 27.784 columnas y 38,5M no nulos (0,43 GB), y la LR tarda 3,5 s. RF solo en 201908: AUC 0,912, 171,6M a 4.000. Híbrido con C=1: AUC 0,839, NE 1,15, 104,5M (sobreajuste: falta regularizar). Se encontró y corrigió una fuente de no determinismo: `predict_proba` del RF en paralelo (ver `hibrido.score_rf`). **Pendiente:** el OK del alumno sobre las 2 configuraciones de RF y la grilla de C, y la confirmación de los meses del final. **El alumno pidió frenar acá y pasar a Google Cloud y al pipeline (Fase B).** |
| 2026-11-18 | **Desarrollo de la variante 1, corrido una vez en local** (≈30 min, sin verificar determinismo; se repite antes de entregar). Son 4 generadores × 2 repartos × 8 valores de C, evaluados en 201908: `resultados/v1_rf_lr/desarrollo_*.csv` y `.png`. Lo principal: (a) la U invertida en C confirma el sobreajuste, con el mejor C entre 0,003 y 0,01; (b) el híbrido mejora a su generador RF en todos los casos (más cuanto más débil es el RF), pero con LightGBM solo en "separado" (0,9255 contra 0,9215); en "mismos", LGBM-12 solo ya da 0,9256 y el híbrido no lo mejora; (c) "mismos" ayuda a los RF (RF-109 + LR: 0,9230 contra 0,9178); (d) ningún híbrido llega al baseline de desarrollo (AUC 0,9313, 209,6M): el mejor queda en unos 200M; (e) calibración de 1,0 a 1,1 y NE de unos 0,62. **Pendiente:** elegir la configuración del final y confirmar sus meses. |
| 2026-11-20 | **Final de la variante 1 en 201910** (`experimentos/v1_rf_lr/final.py`, 63 min en local, pico 6,2 GB). Dos brazos fijados con el desarrollo antes de mirar octubre (`config.FINALES`, D9): **A** = RF-109 hojas + LR, "mismos" (03–08), C=0,003; **B** = LGBM-12 hojas + LR, "separado" (generador 03–07, LR 08), C=0,01. Media de 6 semillas a 4.000 contra el baseline (288,567M): **A 281,783M (−6,78M, −2,35 %, 0/6 semillas ganan, sd 2,0M)**; B 272,983M (−15,58M, −5,40 %, 0/6). Generadores solos: RF-109 261,433M, LGBM-12 276,100M. La LR suma +20,4M sobre el RF-109 en todas las semillas, pero no mejora al LGBM-12. Los híbridos quedan calibrados (0,97–1,00, NE ≈ 0,60) contra 6,42 y 1,68 del baseline. El ranking de generadores se invirtió respecto de agosto (B tenía mejor AUC). **A es la fila de la matriz** (decidido antes de correr). Resultados en `resultados/v1_rf_lr/final_*.csv`. **Determinismo verificado** (`final.py --verificar`: la semilla 1977 de cada brazo, rehecha, da huellas idénticas en los 4 modelos). **Pendiente:** avisar al equipo del D9. |
| 2026-11-26 | **Fase B: arquitectura del pipeline aprobada.** Diseño en `docs/superpowers/specs/2026-11-26-pipeline-arquitectura-design.md` y decisiones en `docs/adr/` (0000–0015). En resumen: GCS → Pub/Sub → Eventarc → Workflows → Cloud Run Job; historia en Parquet + DuckDB; Terraform plano; ledger con precondición en GCS; menos de 5 min por mes; `reparar` no falla; FE del equipo tal cual; las 2 estrategias del esqueleto salen del LightGBM baseline (6 semillas y 1); fábrica en Cloud Batch spot; proyecto personal (prueba gratuita) en `us-central1`, los 3 integrantes como owners, los tutores sin acceso. Responde §9 pregunta 4 (GCP). La §7 queda reemplazada por el diseño. **Pendiente:** el plan de implementación. |
| 2026-11-28 | **Fase B, parte 1: el pipeline corre local de punta a punta** (branch `pipeline-local`, plan `docs/superpowers/plans/2026-11-26-pipeline-1-local.md`). Módulos: `comun/{almacen,clase,features,catalogo}.py`, `pipeline/{sembrar,ledger,validar,reparar,estrategias,drift,madurar,reporte,produccion,operar,verificar_paridad}.py`, `fabrica/publicar_baseline.py`, `Makefile`. Verificado con datos reales: (1) la clase reconstruida da los conteos exactos de la cátedra en 2019; (2) el FE portado da el parquet del equipo **exacto** en 201906 (762 columnas); (3) **paridad de punta a punta**: siembra + FE + catálogo reproducen el baseline en 201910 (288,567M a 4.000, 288,750M a 4.500); (4) `make simular` 202001–06: los 6 meses `ok`, 143–187 s por mes en una M4 (límite 300 s); (5) dos corridas completas con `reset` en el medio dan **huellas idénticas** de `output/` y `scores/`. Ganancia real (baseline_6s, 4.500 envíos): 202001 254,7M · 202002 12,7M (solo 213 BAJA_2) · 202003 152,4M · 202004 165,6M. El scoring (7 predicciones LightGBM) es ~140 s del mes: se predice en paralelo. **Pendiente:** parte 2 (nube), que necesita el proyecto de GCP y la cuenta de facturación del alumno. |
| 2026-11-28 | **Fase B, parte 2: la infraestructura está levantada** (branch `pipeline-nube`, plan `docs/superpowers/plans/2026-11-26-pipeline-2-nube.md`). Se aplicó, con la aprobación del alumno paso a paso: bootstrap (15: APIs + bucket de tfstate), el stack main (32) y una cuenta de Cloud Build propia, `sa-build` (la cuenta de Compute por defecto nace sin permisos). Se construyó la imagen (2 min). Se sembró 2019 en el bucket de datos y se publicó `baseline_lgbm@v1` en el de modelos. Pruebas de humo: (a) el job con `201912` lo rechaza la guarda (exit 2, log claro); (b) subir `input/notas.txt` recorre Pub/Sub → Eventarc → workflow, que lo ignora y no lanza el job. Aprendido: las expresiones de Workflows con `:` van entre comillas simples; Eventarc tarda ~2 min en quedar disponible la primera vez. **Pendiente:** la corrida real 202001–06 (`make simular-nube`), que la hace el alumno a mano; sumar a los otros dos integrantes (el `owner` se invita desde la consola en proyectos sin organización); decidir el ADR 0017 (Propuesto). |
| 2026-11-29 | **El pipeline local corre en Windows 11** (Python 3.14.2, `.venv` con los pins de `requirements.txt`). Primero llegó a `data/` un crudo equivocado (684 MiB, fecha 2025-10-26, entre 350 y 540 filas de más por mes y la clase de 2019 distinta): se descartó y se reemplazó por el del equipo (711.222.839 bytes), que da exactos los conteos de filas 201901–202006 y de clase 2019 de `target_y_filas_por_mes.csv`. Los 6 modelos coinciden con su sha256. Con ese crudo: siembra (45 s) → publicar baseline → **paridad exacta** (288,567M a 4.000, 288,750M a 4.500) → `simular` 202001–06 con los 6 meses `ok`, 89–102 s por mes. **La ganancia real es la misma que en la M4** (254,65M · 12,65M · 152,35M · 165,55M en 202001–04): la reproducción entre plataformas da igual. **Hallazgo en 202006:** el crudo trae **47 columnas enteras en cero** (`mrentabilidad`, `mcomisiones`, `mcuentas_saldo`, consumos de tarjetas, cajeros, homebanking, mobile app, entre otras). `reparar` las pasa a nulo sin fallar, como dice el diseño (ADR 0008), y el reporte muestra 50 variables con PSI > 0,25 contra 202005 (de 3 a 6 en los otros meses). Aun así, la mediana de probabilidad salta de ~0,013 a 0,064: los envíos de 202006 son menos confiables. **Pendiente:** (1) decidir con el equipo si a esas columnas les sirve otra regla de `reparar` (por ejemplo, usar el valor del mes anterior); sería un ADR nuevo. (2) Arreglos de Windows sin hacer: en `tests/conftest.py`, `gzip.open(..., "wt")` sin `newline=""` escribe `\r\r\n` y DuckDB no lee el crudo sintético (23 tests rotos); `tests/test_drift_madurar_reporte.py` usa `read_text()` sin `encoding="utf-8"`; el `Makefile` usa `.venv/bin/python` y `open`. |
| 2026-11-29 | **El reporte pasa a ser un tablero de monitoreo** (parte del alumno). Las reglas de lectura están en `pipeline/reporte_metricas.py`, funciones puras con los umbrales comentados arriba. `pipeline/reporte.py` solo dibuja, en 7 secciones: resumen con semáforo y alertas abiertas, operación, datos, drift, scores, resultados con clase y evolución. La firma de `generar_reporte` no cambia. Hay dos datos nuevos, aprobados por el alumno: las **curvas de ganancia** (`madurar.metricas_y_curvas` → `metricas/curvas.parquet`, grilla de 500) y los **nulos por variable** en el drift (`nulos_ref`/`nulos_actual`, que `tabla_drift` ya calculaba). `config.LIMITE_SEGUNDOS_MES = 300` (ADR 0005; la consigna permite 900) es el único lugar del límite. **Regla de artefactos de drift:** el PSI del tope teórico (2·(1−ε)·ln(1/ε) ≈ 18,42) no alcanza para detectarlos, porque una variable reparada a nulo puede dar 13,6 o 17,9. Se marca como artefacto si la variable se reparó en el mes, o en el mes anterior cuando la comparación es contra él. Con esa regla, todos los 18,42 quedan explicados. Las variables altas en ≥ la mitad de los meses previos (`Visa_fultimo_cierre`, `Master_fultimo_cierre`) son "recurrentes" y no se alertan cada mes. **Lo que el reporte muestra con los datos reales:** 202006 en rojo por calidad de datos (47 reparadas, 47 artefactos, p50 5,1×), con drift real solo en `ctrx_quarter` (0,87). El corte fijo de 4.500 pierde 62,87M (9,7 %) en 202001–04, 41,14M de eso en 202002 (óptimo 1.564). La comparación 1s contra 6s da "sin evidencia suficiente" (+2,1 %, 3 de 4 meses), y el texto aclara que el reporte informa y no decide. Verificado: `reset` + `simular` dan **huellas idénticas** de `output/` y `scores/` (18 archivos); el paso `reporte` tarda 0,8–1,4 s y cada mes 85–100 s. 118 tests en verde, incluidos los arreglos de Windows en `tests/conftest.py` (`newline=""`) y `read_text(encoding="utf-8")`. **Pendiente:** el `Makefile` en Windows; estado del ledger (fallidos) y clientes por mes en el reporte (no aprobados por ahora); la tendencia por paso con 6 meses todavía confunde algo de ruido con crecimiento (`puntuar` +1 s/mes). |
| 2026-11-30 | **Rediseño visual del reporte, con los mismos datos.** Solo cambia `pipeline/reporte.py`. La página tiene un menú lateral fijo con el semáforo del último mes, links a las 7 secciones y la lista de meses con su color. Cada sección es una tarjeta con la pregunta que responde. El resumen muestra tarjetas KPI con barra de progreso y alertas con su pastilla de nivel. Las tablas tienen cabecera fija y los números alineados. Los gráficos usan un estilo y una paleta comunes: la campeona siempre en azul, las líneas de referencia rotuladas sobre la línea y el PNG transparente. Sigue sin JavaScript ni recursos externos (ADR 0014): todo es CSS (`sticky`, anclas, `<details>`), y en pantallas angostas el menú pasa arriba. El estilo de matplotlib se aplica con `plt.rc_context`, así que no afecta al resto del proceso. Verificado: los CSV del reporte dan sha256 idénticos antes y después; el reporte tarda 1,6 s (antes 1,3 s) regenerado desde las tablas; 118 tests en verde. |
| 2026-12-05 | **Merge de `pipeline-nube` en `main`** (`2ea411c`, con el baseline nuevo de Pedro, `experimentos/base/`). **Backlog en `TASKS.md`:** T1 simulación HTML de la arquitectura; T2 pasar producción al baseline nuevo (FE v2 con negocio, macro e `hist_*`; 1.514 columnas; 9 semillas; sin `deterministic`); T3 capacidad de cómputo (Cloud Run 8 vCPU contra varias tareas, varios jobs o una VM), con mediciones; T4 presupuesto de 15 min por mes (ADR que reemplaza al 0005) y docs de ejecución. Las decisiones pendientes del alumno están en `TASKS.md` (Q1–Q6). |
| 2026-12-05 | **T1 hecha: simulación animada de la arquitectura** (`docs/simulacion/pipeline.html`). Es un solo archivo sin red: zoom y paneo (al acercarse al job aparecen sus 12 pasos), una ficha por pieza (recurso, Terraform, ADR, permisos), 5 escenarios (mes normal, `notas.txt` ignorado, mes duplicado frenado por el ledger, falla + `make reprocesar-nube`, maduración de la clase), un Gantt con los tiempos y un log como el de Cloud Logging. Atajos por URL: `#escenario=falla&play&vel=2&tema=claro&zoom=job`. Los datos están en dos bloques JSON al principio del archivo. `tests/test_simulacion.py` (9 tests, entra en `make test`) los compara con Terraform, con `PASOS` y con el índice de ADR. Se probó que falla si falta un recurso o cambia el estado de un ADR. **Regla nueva** (§6.9 y `CLAUDE.md`): todo cambio de arquitectura actualiza la simulación en el mismo commit. Los tiempos son los locales del baseline v1; las latencias de la nube son estimadas hasta T3. |
| 2026-12-05 | **T4a hecha: ADR 0018 aceptado (reemplaza al 0005).** Presupuesto por mes: límite de 900 s desde la subida, margen de 720 s para el trabajo planificado y piso de uso de 600 s (lo que sobre va al reentreno de T5). El timeout del job sigue en 1.800 s, como red de seguridad. Los umbrales están en `pipeline/produccion.yaml` (`tiempo`), los valida `leer_config` y los usa el reporte, que ahora muestra el uso ("3:13 de 15:00") y marca "SIN MARGEN" y "SUPERA 15 MIN". No cambió la infra (solo un comentario en `job.tf`). Tests: 125 en verde; la simulación controla que sus límites sean los de `produccion.yaml`. **Pendiente:** T4b, las docs de ejecución, después de medir en T3. |
| 2026-12-05 | **T2 hecha: producción pasó al baseline de `experimentos/base/` (ADR 0019, reemplaza 0011 y modifica 0009).** El alumno decidió: FE de Pedro, modelos tal cual, sin v1, sin test de paridad y corte provisorio. ADR 0017 aceptado: sin dead-letter. `comun/features.py` es ahora el FE `equipo-v2` (1.514 columnas, con negocio, macro en `comun/macro.py` y `hist_*` sobre toda la historia). `fabrica/publicar_base.py` publica `base_lgbm@v1` (9 modelos, verificados por sha256 y features). Las estrategias son `base_9s` (campeona) y `base_1s`, con corte top 4.500 **PROVISORIO** (Q3 abierta; el reporte lo marca). Se retiraron `publicar_baseline`, `verificar_paridad` y `make paridad`. Desvíos D10–D13. Medido en local: 6 meses `ok`, 130–191 s por mes, `features` crece ~10 s por mes, pico de 9 GB, **huellas idénticas en dos corridas**. Tests: 134 en verde. Pendiente para T3: medir en Cloud Run. Hace falta `make imagen` y `make publicar-base-nube` antes de correr en la nube (requieren OK del alumno). |
| 2026-12-05 | **T3 hecha (ADR 0020 y 0021).** Antes se hizo, con OK del alumno: `make imagen`, `make publicar-base-nube`, `reset-nube` y `make simular-nube` 202001–06 con el v2. Los 6 meses quedaron `ok`: espera de 31–144 s, job de 126–225 s, total real de 197–302 s. **ADR 0020:** producción se queda en un Cloud Run Job de 8 vCPU y 32 GiB. **Bug del total arreglado:** un umbral fijo de 120 s descartaba esperas reales de la nube; ahora el workflow pasa `--evento` (`terraform apply` 0/2/0 con OK) y `procesar_mes(desde_evento)` decide. **ADR 0021:** la nube y la M4 dan salidas apenas distintas (6 clientes de ~4.500 en 202006) porque `REGR_SLOPE` deja ruido de ~1e-17 que depende de la arquitectura (solo en `hist_pendiente`, ubicado con las huellas por columna nuevas, `metricas/huellas_fe/`). La plataforma de referencia es linux/amd64 y las huellas se comparan dentro de una misma plataforma. Tests: 137 en verde. **Pendiente:** ver el `--evento` en la nube en la próxima `simular-nube`. (No se averigua con qué CPU y qué versión de DuckDB calculó Pedro el FE: alcanza con que ande, decidió el alumno.) |
| 2026-12-06 | **Merge de `main` (`2bd6bd3`) en la rama `tablero-reporte`**, sin push. Queda el tablero, con la firma nueva `generar_reporte(tablas, destino, tiempo, avisos)`: el límite y el margen salen de `tiempo` en `produccion.yaml` (se borró `LIMITE_SEGUNDOS_MES`), las alertas de tiempo son `SUPERA 15 MIN` (rojo) y `SIN MARGEN` (amarillo), y los avisos PENDIENTE van arriba del resumen. Tests rápidos: 147 en verde (16:40 en Windows). **Simulación local 202001–06 en Windows 11:** los 6 meses `ok`, con `base_9s` campeona. Ganancia real de 202001–04: `base_9s` 620,40M y `base_1s` 608,30M, con el corte provisorio de 4.500. **Pendiente, el tiempo en esta máquina:** 382, 713, 1.189, 1.760, 2.210 y 2.859 s por mes; desde 202003 superan los 900 s. Más del 85 % es `features`, que pasa de 332 a 2.614 s. En la nube el total fue de 197–302 s (T3). No se investigó la causa. La corrida mostró un error del tablero, ya corregido: con el límite superado proyectaba meses negativos. |
| 2026-12-06 | **El reporte para la evaluación, y los 15 min por mes en Windows** (rama `tablero-reporte`). **Reporte:** 4 secciones (resumen con todos los meses, resultados por estrategia, calidad de datos, tiempos) y un anexo plegado, para explicarlo en menos de 15 min. Dice con qué carga se mide cada mes, qué variable se rompió y qué se hizo, y qué hacer ante cada alerta (la guía está en `docs/OPERACION.md` §3). Suma aciertos, precisión, bajas captadas y lift; las estrategias se comparan solo con los meses en común. **ADR 0022 (aceptado):** `operar retroactivo` puntúa 201911 y 201912, así hay 6 meses medidos con 202001–06 cargados. **Tiempo:** `features` usa como mucho 8 hilos de DuckDB (con 22 tardaba 1.095 s en 202006; con 8, 248 s) y `simular` lanza un proceso por mes. Los 6 meses tardaron 200–326 s (antes, 382–2.859 s), con las mismas huellas de features y los mismos `output/`. Resultado de 201911–202004: `base_9s` 1.324,40M y `base_1s` 1.306,80M, con el corte provisorio. Tests rápidos: 159 en verde. **Pendiente:** definir el corte (Q3), sumar una estrategia distinta de verdad (`base_1s` es `base_9s` con una semilla) y, para ver esto en la nube, `make imagen`, `make reset-nube`, `make retroactivo-nube` y `make simular-nube`. |
| 2026-12-06 | **T4b hecha: docs de ejecución con los tiempos reales.** `docs/OPERACION.md` §3 (presupuesto, `SIN MARGEN`/`SUPERA 15 MIN`, huellas por plataforma) y §4 (tiempos medidos en Cloud Run, 3,5–5 min por mes, y el guion de la clase: antes, durante cada mes y si algo se complica). `README.md` y `docs/arquitectura.md` ya no dicen "5 min". El alumno decidió no averiguar la CPU ni la versión de DuckDB de Pedro (alcanza con que ande; nota en el ADR 0021). Queda **T5** (reentreno en la ventana) y **Q3** (el corte definitivo). |
| 2026-12-06 | **T6 en curso: Bayesian Ridge de Pedro como estrategia retadora (ADR 0023, modifica 0019).** Cada modelo declara su FE y producción calcula los que usan las estrategias activas. `comun/features_br.py` adapta el FE v4 de Pedro para puntuar un mes: aplica su `imputador.joblib` sin reajustarlo y reusa el SQL de `comun/features.py`; da sus 3.026 columnas en orden. Paso nuevo `imputar`: la historia imputada queda en `historia/imputado/<huella>/` y cada mes imputa solo el nuevo. `make publicar-br[-nube]` publica `br_lgbm@v1` y verifica los sha256 contra `referencia/modelos_br_manifiesto.csv`. Estrategia `br_9s` con corte provisorio; la campeona sigue siendo `base_9s`. Medido en la M4: job de 310–436 s por mes (antes 130–191); 202009 estimado en ~11 min con la espera de la nube. Medido en la nube (con OK del alumno: `publicar-br-nube`, `imagen`, `reset-nube`, `simular-nube`): los 6 meses `ok`, total de 5:54 a 9:25 con la espera incluida (`--evento` verificado); 202009 estimado en ~11 min contra un margen de 12. Falta: la comparación de 2019 con 9 semillas (T6, pasos 4–5). |
| 2026-12-06 | **Merge de `origin/main` (tablero y retroactivo de Pedro Franz) y ADR 0024.** Su ADR 0022 (retroactivo de 201911 y 201912) conserva el número; el de Bayesian Ridge pasó a 0023. El retroactivo también corre `imputar`. A pedido del alumno, `make retroactivo-nube` corre en el job de Cloud Run (ADR 0024), no en la laptop. Etapa `comparar_2019` lanzada en Cloud Batch (`e2-highmem-16` spot). |
| 2026-12-07 | **T6 cerrada salvo `make imagen` (ADR 0025, cierra Q3).** Comparación de 2019 en Cloud Batch (9 semillas, 201903–08 → 201909 y 201910): Bayesian Ridge y el base no se distinguen (201910: +0,7 M, IC 90 % [−6; +7]), y la AUC del base es mejor. El alumno aprobó: `base_9s` campeona con top 4.500; `br_9s` retadora con top 4.500; `base_9s_prop` (los mismos puntajes, corte del 3,5 % de los clientes del mes, tipo de corte nuevo `proporcion`) reemplaza a `base_1s`. `puntuar` calcula una sola vez la probabilidad de las estrategias que solo cambian el corte. Sin cortes provisorios: el reporte ya no muestra PENDIENTE. Segunda corrida completa en la nube después del merge: todo `ok`, el peor mes 9:42 (202006). **Pendiente:** `make imagen` (con OK) para que la nube use esta configuración; avisar a Pedro Franz del bug de pickling del retroactivo en la nube (arreglado en `0babb9d`). |
| 2026-12-07 | **Configuración del ADR 0025 desplegada y corrida en la nube** (con OK del alumno: push, `make imagen`, `reset-nube`, `retroactivo-nube` y `simular-nube`). Todo `ok`. Totales de 5:28 a **10:15 (202006, el peor)**; 202009 estimado en ~11–12 min, justo en el margen: si el ensayo se pasa, se saca `br_9s`. Ganancia 201911–202004 (informativa): `base_9s` 1.324,4 M, `br_9s` 1.321,1 M, `base_9s_prop` 1.303,1 M. Detalle en las notas de T6. |
| 2026-12-07 | **T7 en curso: ideas de la estrategia ganadora de la primera competencia** (repo de Emmanuel Valdez, clonado al lado y solo leído). Experimento A armado: FE `equipo-v2-drift` (`comun/features_drift.py`), que pasa 27 montos a percentil dentro del mes y resta la moda del mes a las fechas de cierre. Es una receta `drift` en `comparar_2019`, idéntica al base salvo el FE. La etapa suma un bootstrap pareado contra el base (`contra_base`). Probado en local con 2019 real. Falta correrlo en Cloud Batch, con OK. |
| 2026-12-07 | **T7, experimento A corrido en Cloud Batch: no se adopta.** `drift` − base: 201910 +4,4 M [+0,1; +9,6] (máx.) y +8,7 M [+1,1; +15,4] (top 4.500); 201909 −2,0 M [−7,5; +2,8] y −5,7 M [−12,1; +1,1]. Gana un mes y pierde el otro: no cumple el criterio y no hay ADR. Además costaría ~3 min más por mes en producción. Sigue la pieza B (multiclase con pesos). Detalle en T7. |
| 2026-12-07 | **T7, pieza B armada** (receta `multiclase` en `comparar_2019`): el base entrenado con tres clases, las BAJA_1 a peso 0,5 y el 20 % de los CONTINUA; mismo FE, params, rondas, semillas y meses. Probada con el mundo sintético. Falta correrla en Cloud Batch, con OK. |
| 2026-12-07 | **Reporte: dos arreglos de lectura.** La conclusión de "Resultados por estrategia" separa los meses contra la segunda (gana, pierde, empata) de los meses en que la líder es la mejor de todas; la regla para recomendar no cambió. Los títulos largos de las columnas numéricas bajan de renglón, así "Acumulado por estrategia" entra en 1.200 px. |
| 2026-12-07 | **Versión nueva del reporte, para comparar con la actual (rama `reporte-medicion`, ADR 0027 `Propuesto`).** La actual queda en `tablero-reporte` (`2b18ab9`); el alumno elige cuál se mantiene. Solo cambia el paso `reporte` (`reporte.py`, `reporte_metricas.py`, el nuevo `reporte_datos.py`, `_reporte` y el texto de `_avisos`). Suma: retroactivos aparte (620,40M de producción), ganancia relativa, tratamiento de las variables rotas por estrategia, drift contra 201903–10 ordenado por peso, bajas esperadas contra reales, retadora contra campeona con intervalo, perfil de los enviados y huella de cada corrida. Verificado en una copia de los datos: 202006 reprocesado entero da los mismos scores y envíos, en 13:23. El paso `reporte` pasa de 2,6 s a 10,9 s (29 s si tiene que calcular todos los meses juntos). Hallazgos: en 202006 `base_9s` lee como 0 el nulo de 35 de las 47 variables rotas; en 202002–04 hubo menos bajas que las esperadas (+68 %, +114 % y +59 %) sin que baje el AUC; `ctrx_quarter` puede estar rota a medias en 202006. |
| 2026-12-07 | **T7, pieza B corrida en Cloud Batch.** `multiclase` − base: 201910 +12,1 M [+4,4; +19,8] en top 4.500 y +5,2 M [−1,0; +11,7] en ganancia máxima; 201909 −4,6 M [−12,1; +3,3] y −1,6 M [−6,8; +3,8], sin pérdida significativa. Es el mejor candidato hasta ahora. Falta que el alumno decida si va un ADR para llevarla a producción. Detalle en T7. |
| 2026-12-07 | **ADR 0026: `mc_9s` (multiclase) se suma como estrategia alternativa, no como campeona** (lo pidió el alumno). Hay un módulo nuevo, `pipeline/estrategias/multiclase_lgbm.py`, que suma P(BAJA_1) + P(BAJA_2) y corrige el submuestreo con el factor que trae el manifiesto. Una etapa nueva de la fábrica, `entrenar_multiclase`, entrena los 9 modelos con 201903–10, con checkpoints, y los publica como `mc_lgbm@v1`. En local se entrenan con `make entrenar-multiclase` (~32 GB de RAM). La campeona sigue siendo `base_9s`. |
| 2026-12-08 | **`mc_9s` entrenada y corrida en la nube** (con OK del alumno). `mc_lgbm@v1` se publicó desde Cloud Batch. Corrida completa con las 4 estrategias: todo `ok`, pero `puntuar` subió a 224–317 s y **202005 tardó 12:50**, más que el margen de 12 min (y menos que el límite de 15). Ganancia real 201911–202004 (informativa): `mc_9s` 1.337,6 M, `base_9s` 1.324,4 M, `br_9s` 1.321,1 M. Por la regla del ADR 0025 corresponde sacar `br_9s`: falta el OK del alumno. La simulación tiene los tiempos medidos en Cloud Run. |
| 2026-12-08 | **`br_9s` se queda** (decisión del alumno, nota en el ADR 0026). Análisis con las predicciones de 2019 ya guardadas, sin entrenar: el promedio de base y multiclase empata en 201909 (+0,0 M) y gana en 201910 en top 4.500 (+8,4 M [+2,2; +14,3]). Es el candidato siguiente: en producción no puntúa nada nuevo si reusa las probabilidades de `base_9s` y `mc_9s`. Detalle en T7. |
| 2026-12-08 | **Reglas de corte probadas con 2019:** top 4.500 se queda para todas. Las reglas que usan la probabilidad (umbral, ganancia esperada) pierden 7–23 M en dos meses y el oráculo está solo 6–13 M arriba. Nueva **T8: Optuna para la multiclase** (el alumno confirmó que se va a hacer). |
| 2026-12-08 | **Simulación (`docs/simulacion/pipeline.html`) al día.**
- Textos de `puntuar` (27 LightGBM, tiempos de Cloud Run) e `imputar`.
- La espera medida antes del job (50–129 s, antes se suponían 30).
- Qué guarda `datos/fabrica/` y qué hay en el catálogo y quién lo publica.
- Las etapas de Batch, y los comandos de la laptop (`retroactivo-nube`, `publicar-*-nube`, con su flecha al bucket de modelos).
- Nuevo: el desglose de `puntuar` (FE → modelos → estrategias) en la ficha del paso, y los totales medidos por mes contra el margen y el límite. Un test nuevo compara las estrategias de la simulación con `produccion.yaml`.
- Atajo `#pieza=paso:puntuar`. |
| 2026-12-08 | **T8 armada: etapa `optuna_multiclase`.** Diseño y plan en `docs/superpowers/` (aprobados). Busca 8 parámetros con Optuna:
- los de LightGBM más el peso de BAJA_1 y la fracción de CONTINUA;
- 60 trials, una semilla cada uno, 201903–08 → 201909;
- desempate de los 5 mejores con otras 3 semillas;
- límite de 1,3 × el tiempo de puntuar de `mc_lgbm@v1`;
- retomable tras un corte del spot.

Optuna 5.1.0 entró a `requirements.txt`. 212 tests pasan. Falta correrla en Cloud Batch, con OK. |
| 2026-12-08 | **Las dos versiones del reporte se arman siempre, hasta que el equipo elija** (ADR 0027 `Propuesto`; lo pidió el alumno). El paso `reporte` deja la actual en `reporte/index.html` y la nueva en `reporte/nueva/index.html`, con los mismos datos. `make tablero` y `make tablero-nube` abren las dos. Se mezcló `origin/main` (`44c8f8a`: `mc_9s`, T8): los conflictos fueron solo de documentación y el ADR del reporte pasó de 0026 a 0027. |
| 2026-12-08 | **T8 hecha: `mc_9s` pasa a `mc_lgbm@v2` (ADR 0028, aceptado).**
- Optuna corrió en Cloud Batch: 60 trials y desempate. Ganó el trial 17: 30 hojas, lr 0,022, 841 rondas, BAJA_1 a 0,48 y 16 % de CONTINUA.
- En `comparar_2019` empata con la multiclase de hoy (intervalos que cruzan el 0) y puntúa en la mitad de tiempo.
- La receta quedó como `multiclase_optuna` en `recetas_2019.json`.
- `entrenar_multiclase` ahora tiene un mapa versión → receta; v2 es la versión por defecto.
- v2 se publicó desde Batch y `produccion.yaml` ya lo usa. La imagen está rearmada.
- Falta medir el tiempo en la nube (reprocesar un mes, con OK). Detalle en T8. |
| 2026-12-08 | **Merge de `origin/main`:** el reporte de dos versiones (Pedro Franz, ADR 0027) y los modelos target (Pedro Bosch, `experimentos/target/`). El ADR de v2 pasó a ser el **0028**. Nuevas tareas: T9 (modelo target) y T10 (entradas problemáticas). |
| 2026-12-09 | **Corrida limpia en la nube con `mc_lgbm@v2`** (con OK del alumno): reset, retroactivo y `simular-nube` 202001–06. Todo `ok`.
- `puntuar` bajó a 128–227 s (antes 224–317). El mes completo tardó 6:15–13:14; el peor fue 202006, que estuvo lento en todos sus pasos.
- Ganancia real 201911–202004: `mc_9s` 1.331,0 M, `base_9s` 1.324,4, `br_9s` 1.321,1 y `base_9s_prop` 1.303,1.
- El tablero ya tiene las dos versiones del reporte. La simulación tiene los tiempos nuevos. |
