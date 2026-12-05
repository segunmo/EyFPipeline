# 0009. Producción usa el FE del equipo tal cual; no hay reglas nuevas para 2020

- Estado: Aceptado (modificado por 0019: el FE del equipo ahora es el de `experimentos/base/`)
- Fecha: 2026-11-26
- Decidió: el alumno, a propuesta de Claude (diseño: `docs/superpowers/specs/2026-11-26-pipeline-arquitectura-design.md`)

## Contexto

El FE del equipo (`referencia/fe_duckdb/`) tiene correcciones por mes definidas solo para 2019, más un cambio de signo de `mactivos_margen` en todos los meses. Los modelos se entrenaron con ese FE. Agregar reglas para 2020 dentro del FE condicionaría el comportamiento de los modelos que vengan.

## Decisión

El módulo de features compartido reproduce el FE del equipo exactamente: las reglas por mes solo se activan en sus meses de 2019 y el cambio de signo sigue en todos los meses. Lo que llegue roto en 2020 se trata en `reparar` (ADR 0008), no en el FE. Cada versión del FE tiene un `fe_version`.

## Alternativas descartadas

Extender las correcciones por mes a 2020: se mezcla la limpieza de datos con la definición de las features y obliga a reentrenar.

## Consecuencias

Hay paridad con los modelos existentes. Cambiar el FE es subir `fe_version` y reentrenar (ADR 0010 lo hace cumplir).
