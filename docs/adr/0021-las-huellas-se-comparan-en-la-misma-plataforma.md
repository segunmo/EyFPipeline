# 0021. Las huellas se comparan dentro de la misma plataforma; la de referencia es linux/amd64

- Estado: Aceptado (el alumno lo aprobó el 2026-12-05)
- Fecha: 2026-12-05
- Decidió: Claude lo propone con lo encontrado en T3; lo aprueba el alumno
- Precisa: la regla de determinismo de `CLAUDE.md` ("dos corridas tienen que dar las mismas huellas")

## Contexto

Con el FE `equipo-v2` (ADR 0019), la misma historia procesada en la M4 (arm64) y en Cloud Run (linux/amd64) dio salidas distintas. En 202006 la probabilidad difiere hasta en 0,0075 y 6 clientes cambian `enviar`. En la misma máquina sí es determinista: dos corridas locales dieron huellas idénticas, y cambiar los hilos de DuckDB (8 contra 2) no cambia nada.

Se buscó la causa paso a paso:
1. La historia reparada de 2020 es **idéntica** en la nube y en local.
2. Con las huellas por columna del FE (`metricas/huellas_fe/`), de las 1.514 columnas de 202006 difieren **solo 166, todas `hist_pendiente`**. Lags, deltas, negocio, macro, `hist_max`, `hist_min` y `hist_media` dan idénticos bit a bit.
3. `REGR_SLOPE` de DuckDB deja ruido numérico (0 < |x| < 1e-9; 63.652 valores en 202006) cuando la pendiente real es 0, y ese ruido depende de cómo está compilado DuckDB en cada arquitectura. LightGBM considera "cero" solo lo que está por debajo de 1e-35, así que un ±1e-17 cae en otro bin y toma otra rama del árbol.

## Decisión

1. **La plataforma de referencia es linux/amd64**: la de la imagen (`make imagen`, ADR 0015), donde corre producción. Probablemente también sea la de la VM en la que Pedro entrenó (falta confirmarlo; ver Consecuencias).
2. **Las huellas se comparan dentro de una misma plataforma:** la regla "dos corridas, mismas huellas" vale nube contra nube y M4 contra M4, no M4 contra nube.
3. **El FE no se cambia:** sigue siendo el de Pedro tal cual, para que los `hist_pendiente` de producción sean los mismos valores con los que se entrenaron los modelos.
4. **Las huellas por columna del FE quedan permanentes** en `metricas/huellas_fe/foto_mes=<m>.json`. Si dos corridas difieren, dicen en qué columnas.

## Alternativas descartadas

- **Llevar a 0 las pendientes minúsculas** (por ejemplo, |x| < 1e-9 → 0): las dos plataformas darían igual, pero el FE dejaría de ser el del entrenamiento para ~0,3% de las celdas de pendiente de cada mes, y habría que cambiar `FE_VERSION`. Tiene sentido **si se reentrenan los modelos** (Q2) con ese FE corregido: queda como opción para ese momento.
- **Calcular la pendiente con una fórmula propia en SQL en vez de `REGR_SLOPE`:** se aleja del cálculo con el que se entrenó y no garantiza la igualdad bit a bit entre arquitecturas.
- **Exigir igualdad bit a bit entre arquitecturas:** no se puede con el FE tal cual, y la ganancia no lo justifica (6 clientes de ~4.500 en 202006).

## Consecuencias

- Las comparaciones de resultados finos (por ejemplo, el backtest de T5 o el corte de Q3) se hacen en una sola plataforma, de preferencia la de referencia (Cloud Run o Cloud Batch con la misma imagen).
- **Preguntarle a Pedro** qué CPU (x86_64 o ARM) y qué versión de DuckDB usó al calcular el FE de entrenamiento. Si fue x86_64 con la misma versión, la nube reproduce sus features; si no, hay una diferencia del mismo orden también contra el entrenamiento.
- Si en el futuro se reentrenan los modelos (Q2), se evalúa llevar a cero las pendientes minúsculas y reentrenar con ese FE.

**Nota (2026-12-06):** el alumno decidió no averiguar con qué CPU y qué versión de DuckDB calculó Pedro el FE de entrenamiento: alcanza con que el pipeline ande. Queda sin efecto la consecuencia "Preguntarle a Pedro".
