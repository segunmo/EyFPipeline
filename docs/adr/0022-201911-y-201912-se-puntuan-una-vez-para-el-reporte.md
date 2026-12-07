# 0022. 201911 y 201912 se puntúan una sola vez, aparte, para que el reporte tenga más meses medidos

- Estado: Aceptado (el alumno lo aprobó el 2026-12-06)
- Fecha: 2026-12-06
- Decidió: Claude lo propuso; lo aprobó el alumno

## Contexto

La ganancia de un mes se conoce dos meses después (BAJA_2 = está en m+1 y no en m+2). Producción puntúa desde 202001, así que el reporte no mostraba ninguna ganancia hasta cargar 202003, y con los seis meses cargados solo había cuatro medidos (202001–04). En la evaluación se mira primero ese reporte.

Al cargar 202001 ya se conoce la clase de 201911, y con 202002, la de 201912. Lo único que falta es el score de esos dos meses. Los modelos de producción se entrenaron con 201903–201910 (ADR 0019), o sea que no los vieron, y las notas de la cátedra los reservan para el dashboard.

## Decisión

1. `python -m pipeline.operar retroactivo` (`make retroactivo`) puntúa 201911 y 201912 con todas las estrategias de `produccion.yaml`. Usa los mismos pasos `features` y `puntuar` de producción, y guarda el resultado en `scores/`.
2. No pasa por el ledger, no escribe `output/` y no deja tiempos ni reparaciones: no hubo campaña. El reporte marca esos meses como `RETROACTIVO`.
3. El código solo acepta esos dos meses: los anteriores se usaron para entrenar y su ganancia saldría inflada.
4. Se corre una vez, antes de cargar 202001, y otra vez después de cada `reset` (que borra `scores/`) o si cambian las estrategias.
5. Los resultados de esos dos meses solo se informan. No se usan para elegir el corte ni la campeona.

## Alternativas descartadas

- **Dejar el reporte desde 202001:** no hay nada que construir, pero se pierden dos meses medidos y el primero aparece recién con la tercera carga.
- **Que producción acepte 201911 y 201912 como entradas:** pasarían por el ledger y generarían un `output/` de meses que ya son historia. Además habría que aflojar la guarda de meses.
- **Puntuarlos dentro de `sembrar`:** la siembra no depende de los modelos, y habría que volver a sembrar cada vez que cambia una estrategia.

## Consecuencias

- Con 202001–06 cargados hay seis meses medidos (201911–202004), y con 202009, nueve (201911–202007).
- Es un paso manual más. Si se olvida, nada falla: el reporte muestra dos meses menos.
- En la nube se corre con `make retroactivo-nube`, que calcula en la laptop y escribe en el bucket. Por el ADR 0021, esos scores pueden diferir apenas de los que daría el job.

**Nota (2026-12-06):** el ADR 0024 cambia la última consecuencia: `make retroactivo-nube` ya no calcula en la laptop, sino en el job de Cloud Run.
