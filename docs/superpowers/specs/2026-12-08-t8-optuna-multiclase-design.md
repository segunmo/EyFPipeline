# T8: Optuna para la multiclase — diseño

Fecha: 2026-12-08. Tarea: T8 de `TASKS.md`. Lo pidió el alumno; el enfoque (C) y el alcance (hiperparámetros + forma de entrenar) los eligió él.

## Para qué

La estrategia multiclase (`mc_9s`, ADR 0026) le gana al base en 2019 y en 2020, pero usa hiperparámetros que no son suyos:
- los de LightGBM salieron del Optuna del base binario con todas las filas;
- el peso de las BAJA_1 (0,5) y la fracción de CONTINUA (20 %) se copiaron de Emmanuel Valdez sin probar otros valores.

Es la mejora con más potencial de las que quedan (T7). El objetivo es una receta `multiclase_optuna` que le gane a `multiclase` en `comparar_2019` y, si gana, pase a producción como `mc_lgbm@v2` con un ADR.

## Metas, no metas y anti-metas

**Metas**
- Buscar con Optuna, juntos, los hiperparámetros de LightGBM y los dos números de la forma de entrenar.
- Que el ruido de una sola semilla no decida el ganador: los mejores trials se desempatan con otras semillas.
- Que el modelo elegido no haga `puntuar` mucho más lento que hoy.
- Que corra solo en Cloud Batch spot y aguante cortes sin perder trials.

**No metas (T8 no hace esto)**
- Cambiar el FE, los meses o las estrategias de producción. Llevar el ganador a producción es un paso aparte con su ADR (entrenar `mc_lgbm@v2` con 201903–10, como hoy `entrenar_multiclase`).
- Correr trials en paralelo en varias VM.
- Buscar los hiperparámetros del base binario o de BR.

**Anti-metas (si pasa esto, salió mal aunque funcione)**
- Que 201910 se use para elegir algo. Solo se usa en la comparación final, como mes limpio.
- Un ganador que en producción sea más lento que el límite acordado (ver "Límite de tiempo").
- Un estudio que no se pueda repetir: dos corridas con la misma semilla tienen que proponer los mismos trials.

## Restricciones

- Reglas de meses: solo 2019, entrenamiento 201903–08, selección 201909 y 201910 para el chequeo final (`comun/meses.py`).
- Semillas solo desde `comun/config.py`: `config.SEMILLA` (12) para el sampler de Optuna y `config.SEMILLAS_BASE` para entrenar.
- LightGBM con `deterministic=True` y `force_row_wise=True`. Optuna fijado en `requirements.txt`.
- El presupuesto de 15 min por mes de producción (ADR 0018). La opción C (un job o una VM propia para este modelo) existe como salida, pero igual se pone un límite.
- Repo público: el estudio y sus resultados quedan en el bucket de datos. En git van solo la receta ganadora y una tabla agregada.

## Enfoques considerados

- **A. Una semilla por trial, se queda con el mejor** (como hizo Pedro). Es lo más barato. Con una semilla el ruido es de ±3 M por mes (lo vimos en `comparar_2019`), así que el mejor trial puede ser el que tuvo suerte.
- **B. Tres semillas promediadas por trial.** Cada trial vale más, pero cuesta el triple. Con 8 parámetros, un tercio de los trials explora poco.
- **C. Una semilla por trial, y los 5 mejores se desempatan con 3 semillas distintas** (elegido por el alumno). Casi el costo de A, sin quedarse con el trial afortunado.

## Diseño

### Etapa nueva de la fábrica: `fabrica/optuna_multiclase.py`

Corre con `make entrenar ETAPA=optuna_multiclase MAQUINA=e2-highmem-16`. Tiene cuatro fases, todas idempotentes:

1. **Datos.** Las features de 201903–09 con el FE del base (`comparar_2019.matrices`, en float32), con la clase. 201910 se descarta apenas se arma: la etapa no lo ve.
   - El `Dataset` de LightGBM de cada trial se arma con las filas que deja el submuestreo de ese trial, porque `continua_conservada` cambia por trial.
   - Se calcula también una vez el tiempo de referencia (ver "Límite de tiempo").
2. **Búsqueda.** Un estudio de Optuna con `TPESampler(seed=config.SEMILLA)` y N trials (propuesta: 60).
   - El trial 0 es la receta `multiclase` de hoy, encolada con `enqueue_trial`. Así el estudio arranca desde el punto conocido, y en la tabla se ve cuánto mejora cada trial contra lo que hay en producción.
   - Cada trial entrena una vez con la semilla `SEMILLAS_BASE[0]` y la receta del trial, sobre 201903–08.
   - Hasta 5.000 rondas, con corte temprano de 300 rondas mirando la ganancia máxima en 201909. Para eso hace falta un `feval` multiclase que sume P(BAJA_1) + P(BAJA_2) y aplique `a_probabilidad`.
   - Guarda `best_iter`, la ganancia máxima en 201909, las rondas y el tiempo de puntuar.
3. **Desempate.** Los 5 trials con más ganancia que cumplen el límite de tiempo se re-entrenan con 3 semillas que NO son la de la búsqueda (`SEMILLAS_BASE[1:4]`), cada uno con su `best_iter` fijo.
   - Gana el de mayor ganancia máxima en 201909 del promedio de sus 3 modelos (el ensamble, como en producción).
   - El trial 0 entra siempre al desempate como referencia, aunque no esté entre los 5.
4. **Resumen.**
   - `resumen.json`: los params del ganador, listos para la receta; la tabla del desempate y la del estudio.
   - `trials.csv`: un trial por fila, con params, ganancia, rondas, tiempo y si cumplió el límite.
   - Todo va a `<datos>/fabrica/optuna_multiclase/`.

Después, a mano y con commit: la receta `multiclase_optuna` se suma a `referencia/recetas_2019.json` con esos params. Corre `comparar_2019` en Batch (entrena solo la receta nueva, con 9 semillas) y se decide con el bootstrap contra `base` y contra `multiclase`, en 201909 y 201910. La receta queda versionada y revisable en git; la etapa no escribe en el repo.

### Espacio de búsqueda (propuesta)

| parámetro | hoy (`multiclase`) | rango | por qué |
|---|---|---|---|
| `learning_rate` | 0,01 | 0,01–0,05 (log) | uno más alto pide menos rondas: abarata `puntuar` |
| `num_leaves` | 116 | 16–128 (log) | el rango de Pedro |
| `feature_fraction` | 0,35 | 0,2–0,5 | el de Pedro, un poco más ancho |
| `bagging_fraction` | 0,53 | 0,3–1,0 | con el submuestreo ya quedan pocas filas: no bajar más de 0,3 |
| `min_gain_to_split` | 0,42 | 0,01–0,85 | el de Pedro |
| `min_sum_hessian_in_leaf` | 12,8 | 0,1–150 (log) | en multiclase los hessianos por clase son más chicos: se abre hacia abajo |
| `peso_baja1` | 0,5 | 0,1–1,0 | 1,0 = sin castigo; 0 dejaría a la clase sin peso |
| `continua_conservada` | 0,2 | 0,05–0,5 (log) | hasta la mitad de los CONTINUA: con todas las filas, un trial de lr 0,01 puede pasar la hora (3 árboles por ronda); el tope de tiempo de entrenamiento se cuida acá y no con un pruner |

Fijos, como en el base: `min_data_in_leaf=0`, `feature_fraction_bynode=0.2`, `bagging_freq=1`, `max_bin=31`, `deterministic`, `force_row_wise`, `objective=multiclass`, `num_class=3`.

### Límite de tiempo

Al principio, la etapa baja `mc_lgbm@v1` del catálogo y mide cuánto tarda UN modelo en puntuar 201909 en esa VM. Esa es la referencia. En cada trial mide lo mismo con su modelo.

- Si el trial tarda más de **1,3 veces la referencia**, no cumple. Se le pasa a Optuna como restricción (`constraints_func` del `TPESampler`), así aprende a evitar esa zona, y no puede ir al desempate.
- 1,3 veces son ~+50 s por mes sobre los ~3 min que tardan hoy los 9 multiclase en Cloud Run.
- Como es una proporción medida en la misma máquina, vale igual en Cloud Run. Para que no la mueva el ruido, se mide dos veces y se toma la menor.

### Cortes y reintentos

- El estudio se guarda en SQLite (`estudio.db`) y se sube al bucket después de cada trial, con escritura atómica. Al arrancar, si existe, se baja y se sigue.
- Un trial que quedó `RUNNING` por un corte se marca `FAIL` y el estudio sigue. Optuna no lo vuelve a proponer igual, pero con la semilla fija el resto se mantiene repetible.
- El desempate guarda cada modelo, con sus predicciones de 201909, en `fabrica/optuna_multiclase/desempate/`, igual que los checkpoints de `comparar_2019`.

### Costo estimado

- Armar las features: ~25 min.
- Cada trial: ~5–10 min, según learning rate, hojas y submuestreo. 60 trials son ~6–9 h.
- Desempate: 6 trials × 3 semillas, ~1,5 h.
- Total: ~8–11 h en una VM `e2-highmem-16` spot (unos pocos dólares). Después, `comparar_2019`: ~1 h.

### Pruebas

- Con el mundo sintético de `tests/conftest.py`: un estudio de 3 trials con pocas rondas que llega al resumen.
- Que el trial 0 sea la receta de hoy.
- Que reanude después de un corte simulado sin repetir trials terminados.
- Que la restricción de tiempo excluya del desempate a un trial lento.
- Que 201910 no llegue a la etapa.

## Lo que decidió el alumno

- Buscar las dos cosas: hiperparámetros de LightGBM y forma de entrenar (peso de BAJA_1 y fracción de CONTINUA).
- Enfoque C: una semilla por trial y desempate de los mejores con otras semillas.
- Poner un límite de tiempo aunque exista la opción C (job o VM propia) como salida.

## Lo que decidí yo (para revisar)

- Sumar el learning rate a la búsqueda (0,01–0,05), para que haya una vía de abaratar `puntuar`.
- Medir el límite como proporción del tiempo de `mc_lgbm@v1` en la misma VM, con el umbral en 1,3 veces.
- 60 trials, 5 al desempate (más el trial 0), 3 semillas de desempate distintas de la de búsqueda.
- El trial 0 es la receta de hoy.
- La receta ganadora se pasa a `recetas_2019.json` a mano, con commit, y no la escribe la etapa.
- Los rangos de la tabla. En particular, `continua_conservada` llega hasta 0,5 y no hasta 1,0 (sin submuestreo): con todas las filas un trial puede pasar la hora y el estudio se iría a días. Si el desempate muestra que los mejores están pegados a 0,5, se abre el rango en una segunda corrida.
- Sin pruner de Optuna: el corte temprano de LightGBM ya acota cada trial, y un pruner suma una pieza más que hay que explicar en el examen.

## Lo que queda para quien lo construya

- La firma exacta del `feval` multiclase en LightGBM 4.7: llega `(n, 3)` o aplanado.
- Cómo se reparte el código entre `comparar_2019` (`entrenar`, `multiclase`) y la etapa nueva, sin duplicar.
- El formato de `trials.csv` y `resumen.json`, dentro de lo que dice este documento.
