# 0004. "Cada archivo se procesa una vez": un ledger en GCS con precondición, en Python

- Estado: Aceptado
- Fecha: 2026-11-26
- Decidió: el alumno, a propuesta de Claude (diseño: `docs/superpowers/specs/2026-11-26-pipeline-arquitectura-design.md`)

## Contexto

Pub/Sub entrega al menos una vez, así que un mismo archivo puede disparar dos ejecuciones. La consigna pide procesar cada archivo una sola vez.

## Decisión

El primer paso del job (`reclamar`) crea `ledger/<yyyymm>.json` en `<p>-datos` con `ifGenerationMatch=0`. GCS evalúa la precondición de forma atómica: si el ledger ya existe, la escritura falla (412) y el job termina sin error ni efectos. Los estados son `en_curso`, `ok` y `fallido`. Un `fallido` no se reintenta solo: `make reprocesar MES=<m>` borra el ledger y relanza el job.

## Alternativas descartadas

Deduplicar en Workflows: solo protegería el camino de la nube, no las corridas locales, y es más difícil de testear. Una tabla en una base de datos: otra pieza que paga y se opera.

## Consecuencias

La garantía funciona igual local y en la nube y tiene un test unitario. Que algo se procese dos veces es siempre una decisión de alguien.
