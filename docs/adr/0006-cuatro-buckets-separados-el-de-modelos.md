# 0006. Cuatro buckets separados; el de modelos está protegido

- Estado: Aceptado
- Fecha: 2026-11-26
- Decidió: el alumno, a propuesta de Claude (diseño: `docs/superpowers/specs/2026-11-26-pipeline-arquitectura-design.md`)

## Contexto

Hay datos de entrada, estado, modelos y salidas, y cada uno tiene distinto ciclo de vida, distinto costo de rehacerlo y distintos permisos.

## Decisión

`<p>-entrada` (input/, dispara la notificación), `<p>-datos` (historia y estado), `<p>-modelos` (el catálogo: versionado de objetos y `prevent_destroy`) y `<p>-salidas` (output/ y reporte/). El job de producción solo lee modelos. `make destruir` borra todo menos los modelos y el tfstate.

## Alternativas descartadas

Un solo bucket con prefijos: más simple, pero los permisos se dan por bucket y `destroy` se llevaría modelos que tardan horas en entrenarse.

## Consecuencias

Hay cuatro nombres para recordar, pero cada service account toca solo lo suyo y se puede bajar y levantar todo sin reentrenar.
