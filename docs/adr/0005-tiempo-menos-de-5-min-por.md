# 0005. Tiempo: menos de 5 min por mes; el job tiene un timeout de 30 min

- Estado: Reemplazado por 0018
- Fecha: 2026-11-26
- Decidió: el alumno, a propuesta de Claude (diseño: `docs/superpowers/specs/2026-11-26-pipeline-arquitectura-design.md`)

## Contexto

La consigna da 15 min por mes. El alumno fija 15 min para los tres meses de la clase (202007–09), o sea 5 por mes, contados desde que se sube el archivo.

## Decisión

El objetivo es menos de 5 min por mes de punta a punta. Cada corrida registra el tiempo de cada paso y el total (desde la creación del objeto de entrada) en `corridas/`, y el reporte marca los meses que se pasaron. El timeout del Cloud Run Job es de 30 min, como red de seguridad.

## Alternativas descartadas

Un timeout de 5 o de 15 min: si se corta, no queda nada que mirar ni salida.

## Consecuencias

Con un margen tan chico, todo lo pesado va a la fábrica (ADR 0012). Cada estrategia nueva tiene que medir lo que suma al tiempo.
