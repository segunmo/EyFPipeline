# 0023. Cada modelo declara su FE; Bayesian Ridge entra a producción como estrategia retadora

- Estado: Aceptado (el alumno lo aprobó el 2026-12-06)
- Fecha: 2026-12-06
- Decidió: Claude lo propone con lo que trajo el commit `5761653` de Pedro; lo aprueba el alumno
- Nota de numeración: se escribió como 0022; al traer `origin/main`, ese número ya lo tenía el ADR de Pedro Franz (retroactivo de 201911 y 201912), así que este pasó a 0023 antes de pushearse.
- Modifica: ADR 0019, punto 1 ("todas las estrategias comparten un solo FE"). El resto del 0019 sigue vigente

> **Nota (2026-12-07):** la comparación de 2019 dio que Bayesian Ridge y el base no se distinguen. `br_9s` sigue como retadora, con un corte top 4.500 que ya no es provisorio: ver ADR 0025.

## Contexto

Pedro subió `experimentos/bayesian_ridge/` (commit `5761653`): otro FE (`fe_bayesian_ridge_v4.py`), su imputador (`imputador.joblib`) y 9 LightGBM (`trial27_seed*.txt`, 1.248 árboles, 201903–201910).

**El FE v4 comparado con el de producción (`equipo-v2`):**

| | `equipo-v2` (base) | v4 (Bayesian Ridge) |
|---|---|---|
| Correcciones por mes | `ZERO_MONTHS`, cierres, `chomebanking`, signo de `mactivos_margen` | **iguales**, y además el código de vencimiento `-2914909` pasa a NULL |
| Faltantes de las originales | quedan NULL (LightGBM los maneja) | **imputados**: 136 numéricas con `IterativeImputer(BayesianRidge)` + `StandardScaler`, acotado al min/max de train; 10 binarias por moda; 4 fechas por mediana. Todo ajustado solo con 201903–201908 y guardado en `imputador.joblib` |
| Negocio, macro, lags, deltas, `hist_*` | sobre los valores corregidos | la misma lógica SQL, pero **sobre los valores imputados** |
| Marcas de faltante | no | una columna `<col>_missing` por cada columna (1.512), calculada antes de imputar |
| Columnas | 1.514 | **3.026**, en el orden de su `ensamble.json` |

**Resultados de Pedro** (una sola semilla, la 12, entrenado con marzo–agosto): en septiembre (lo que optimizó Optuna) el base gana 281,8 M contra 275,7 M. En octubre gana Bayesian Ridge, 299,2 M contra 292,4 M, aunque su AUC es más baja (0,9218 contra 0,9252). Es una semilla en un mes: **no alcanza para cambiar la campeona**, pero sí para tenerla corriendo al lado del base.

**Costo medido** (M4, 2026-12-06): el imputador transforma un mes (152.712 filas, 136 columnas) en **3 s**, y dos corridas dan lo mismo bit a bit. El resto del FE v4 es el mismo SQL que el base sobre el mismo número de filas: cuesta lo que hoy cuesta `features` (65–125 s en la nube).

Hoy el ADR 0019 dice que todas las estrategias usan el mismo FE, y `comun/catalogo.py` rechaza cualquier modelo cuya `fe_version` no sea la única que conoce. Con eso, Bayesian Ridge no puede entrar.

## Decisión

1. **Cada modelo del catálogo declara su FE** (`fe_version` en el manifiesto, como ya pasa) y el catálogo acepta cualquier FE que esté registrado. Un registro chico en `comun/` asocia cada `fe_version` a su función: `equipo-v2` → `comun/features.py` y `bayesian-ridge-v4` → `comun/features_br.py` (nuevo). Una estrategia usa modelos de **un solo** FE: si mezcla, `produccion.yaml` no carga.
2. **El mes calcula solo los FE que usan las estrategias activas,** cada uno una vez. `puntuar` le pasa a cada estrategia las features de su FE. Si ninguna estrategia usa Bayesian Ridge, el mes cuesta lo mismo que hoy.
3. **`comun/features_br.py` es el port del FE v4 para un mes de producción** (el script de Pedro ajusta el imputador y no puntúa): las mismas correcciones, el mismo `imputador.joblib` (nunca se reajusta), las mismas marcas y el mismo orden de columnas. Reusa el SQL de negocio, macro y temporales de `comun/features.py` aplicado a la tabla imputada, así hay una sola copia de esa lógica.
4. **El imputador se publica en el catálogo junto con los modelos**, como un artefacto más de `br_lgbm@v1`. Antes de publicarlo se verifica su sha256 contra `referencia/modelos_br_manifiesto.csv`, igual que los `.txt` (ADR 0019). Es un pickle: cargarlo ejecuta código, así que solo se carga desde el bucket de modelos (protegido, ADR 0006) y después de chequear la huella.
5. **La historia imputada se guarda** en `historia/imputado/<sha256 del imputador>/foto_mes=<m>/`. Cada mes imputa solo el mes nuevo (3 s) y reusa los anteriores; si falta algún mes de 201901 a m, lo imputa y lo guarda. Como el imputador es fijo y trabaja fila por fila, el resultado es el mismo que imputar toda la historia cada vez. Que la carpeta lleve la huella del imputador hace que un imputador nuevo no pueda leer meses de otro. `reset` borra lo de 2020; `reprocesar` lo pisa.
6. **Un paso nuevo, `imputar`,** entre `reconstruir_clase` y `features`, para que el reporte muestre su tiempo aparte. Si ninguna estrategia activa lo necesita, no hace nada.
7. **Estrategias** (`produccion.yaml`): se suma `br_9s` (`promedio_lgbm`, `br_lgbm@v1`, corte top 4.500 `provisorio`, el mismo que el base para no mover dos cosas a la vez). **La campeona sigue siendo `base_9s`.** Se cambia solo con la comparación de 2019 (9 semillas, entrenando marzo–agosto y evaluando en octubre, en linux/amd64, ADR 0021), nunca mirando resultados de 2020.
8. **Huellas:** `metricas/huellas_fe/` guarda una huella por FE (`foto_mes=<m>/<fe_version>.json`).

## Alternativas descartadas

- **Reemplazar el base por Bayesian Ridge ya:** la evidencia es de una semilla y un mes, y septiembre y la AUC dicen lo contrario que octubre.
- **Dejar Bayesian Ridge solo offline (sin producción):** perdemos ver las dos estrategias mes a mes con la clase real en el reporte, que es justamente para lo que el pipeline admite varias estrategias.
- **Imputar toda la historia en cada mes:** da lo mismo y suma ~1 min en 202009 (21 meses × 3 s), contra un presupuesto de 12.
- **Correr el script de Pedro tal cual en producción:** reajusta el imputador (~20 min), usa rutas absolutas y no tiene modo de scoring.
- **Reajustar el imputador cada mes con los datos nuevos:** las features dejarían de ser las del entrenamiento de los modelos.
- **Un job por FE en paralelo:** el mismo problema de estado compartido que la opción C del ADR 0020.

## Consecuencias

- **Tiempo:** estimo unos **2 a 3 min más por mes** (`features` de Bayesian Ridge más 9 modelos más en `puntuar`). El peor mes medido pasaría de ~5 a ~8 min, y 202009 de 5–6 a ~9, contra el margen de 12. Hay que medirlo en la nube, como en T3. Si no entra, en este orden: sacar `base_1s`, estado incremental de los `hist_*` (T3 paso 2b) o revisar el ADR 0020.
- **Memoria:** las features de Bayesian Ridge suman ~4 GB (3.026 columnas × 160 mil filas en float64). El pico pasaría de ~9 a ~14 GB, lejos de los 32 GiB.
- **Corte:** Q3 se decide **por estrategia**. En octubre el óptimo de Pedro fue 3.286 para el base y 4.400 para Bayesian Ridge.
- **Ceteris paribus:** `br_9s` contra `base_9s` cambia el FE y los hiperparámetros a la vez. No es un experimento de un solo eje: es comparar dos modelos candidatos, y así se presenta.
- **Desvíos:** a Bayesian Ridge le valen los mismos que al base (D5: las claves son features; D11–D13). Además, el imputador se ajustó con 201903–201908 y los modelos con 201903–201910: es coherente mientras se use siempre el mismo `imputador.joblib`.
- **Determinismo:** dos corridas en la misma plataforma tienen que dar las mismas huellas, también con el imputador (ADR 0021). Las diferencias entre plataformas de `REGR_SLOPE` aparecen igual que en el base.
- **Repo:** los `trial27_seed*.txt` y el `imputador.joblib` ya están pusheados y se dejan, con el mismo criterio de Q6 para los `trial7` (se amplía esa excepción en `CLAUDE.md`). Los modelos nuevos que publique la fábrica van al bucket, no a git.
- **Código:** `comun/features_br.py`, el registro de FE, `fabrica/publicar_br.py` y `make publicar-br[-nube]`, el paso `imputar`, `puntuar` por FE y los tests. Los tests son:
  - el orden de las columnas coincide con su `ensamble.json`;
  - imputar no cambia valores observados;
  - las marcas;
  - historia guardada igual a historia recalculada;
  - se rechaza un imputador con otra huella;
  - se rechaza una estrategia que mezcla FE.
- **Documentación:** se actualizan `docs/arquitectura.md`, la simulación (paso nuevo y carpeta `historia/imputado/`), `OPERACION.md` y HANDOFF. `TASKS.md` suma esta tarea, y T5 queda después.
