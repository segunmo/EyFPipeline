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
HANDOFF.md, CLAUDE.md, README.md
docs/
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
- La clase se puede reconstruir desde el crudo (ver `../EyF/competencia/preparar_datos.py`): BAJA+1 si el cliente no está en t+1, BAJA+2 si está en t+1 pero no en t+2. Antes de usar un target reconstruido, verificar que coincide con los conteos de `target_y_filas_por_mes.csv` (columna `entrada`).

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
| 1 | Hojas del RF → one-hot → regresión logística regularizada (adaptación del paper) | pendiente |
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

Abiertas:
1. ¿Cuál es exactamente **"la parte del alumno"** del colaborativo? ¿Alguna de las variantes pendientes (logística o probabilidades RF), los controles, o la conversión de perfiles?
2. ¿Dónde están las notebooks de perfiles (v2 y v2.1, `Comparacion_ganancias.ipynb`, `datos/procedencia.json`)? ¿Hacen falta acá?
3. ¿Hace falta `competencia_02_202006.csv` (el CSV con clase de la cátedra), o alcanza con reconstruir la clase desde el crudo?
4. Falta `test_feature_engineering_duckdb.py`, que `FEATURE_ENGINEERING.md` menciona. ¿Existe?
5. **Calendario del pipeline B:** las slides (`pipeline_competencia_2.html`) entrenan con 201901–201910, validan en 201911, testean en 201912 y predicen 202002. Eso choca con las notas (201911 solo tiene BAJA+1 y 201912 no tiene clase). ¿Cuál vale? (No bloquea A.)
6. GCP: proyecto, región, tipo de VM y créditos. El notebook corrió en el entorno estándar con el bucket en `/home/ds/buckets/b1/C2/` y Python 3.14. ¿Se sigue usando ese?
7. ¿Fecha y usuarios para compartir el repo de GitHub? (Crear el remoto y hacer push lo decide el alumno.)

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
1. Aclarar con el alumno la pregunta 1 de §9: cuál es su parte.
2. Configuración + carga de datos: leer el parquet del equipo **ordenado por clave**, con las semillas centralizadas y la guarda de meses.
3. Baseline en scripts (§4.1), en dos pasos:
   - Evaluación: cargar los 6 modelos guardados y reproducir `referencia/modelos_baseline_equipo_manifiesto.csv` (es rápido; ya se verificó que da exacto).
   - Reentreno: los 6 finales con los HP del trial 56 y 2.689 rondas. Comparar contra esas ganancias.
   - La BO completa (≈67 trials × 10 min ≈ 11 h) va en GCP, y solo si hace falta.
4. Una etapa de "features extra" enchufable (RF: perfiles, probabilidades, hojas), con OOB en train y control sin target. Implementar la variante que le toque al alumno.
5. Tabla y curvas comparativas contra el baseline: Δ pareado por semilla a un corte elegido en agosto.

**Fase B (pipeline, después):**
6. `docs/arquitectura.md`: respuestas a las 5 preguntas de las slides y decisiones de meses, sin código.
7. Datos y features desde el crudo, verificando igualdad contra `data/features/competencia_02_202006_fe.parquet`.
8. Generar `input/202001.csv` … `input/202006.csv` desde el crudo y un esqueleto de producción que corra en ≤15 min.

## 12. Estado

| Fecha | Qué |
|---|---|
| 2026-11-18 | Repo creado: handoff, `CLAUDE.md`, `README.md`, `.gitignore`, lectura del paper. |
| 2026-11-18 | Se ordenó el material del alumno: consignas → `docs/catedra/`, diseño y slides del equipo → `docs/equipo/`, FE del equipo → `referencia/fe_duckdb/`, dataset y parquet → `data/`. Se borró una segunda copia byte a byte idéntica de los archivos de FE. Se verificó el contenido del crudo y del parquet (§3). Sin código todavía. |
| 2026-11-18 | Llegó el baseline del equipo. El notebook pasó a `docs/baseline/` y los 6 modelos a `data/modelos_baseline_equipo/`. Se documentó el baseline real (§4.1) con sus diferencias contra las notas. Se verificó que los modelos reproducen 201910 (288.567M a 4.000, 288.75M a 4.500) y se guardó el manifiesto. Respuestas del alumno incorporadas (§1, §6.2, §9). |
