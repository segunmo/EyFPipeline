# 0002. La historia en Parquet particionado por mes, leído con DuckDB

- Estado: Aceptado
- Fecha: 2026-11-26
- Decidió: el alumno, a propuesta de Claude (diseño: `docs/superpowers/specs/2026-11-26-pipeline-arquitectura-design.md`)

## Contexto

Producción necesita la historia (lag 2 = dos meses antes) y la clase reconstruida. Son unas 150k filas × 154 columnas por mes, y el FE produce unas 760. El FE del equipo ya está escrito en DuckDB, y las features tienen que calcularse con el mismo código en entrenamiento y en producción.

## Decisión

La "base de datos" es el bucket `<p>-datos`, con archivos Parquet particionados estilo Hive (`.../foto_mes=YYYYMM/data.parquet`) para historia, clase, features en caché, scores y métricas. DuckDB los lee directo de `gs://` con `httpfs`, o de carpetas locales.

## Alternativas descartadas

BigQuery: habría que reescribir el FE en su SQL o copiar los datos en cada corrida. Cloud SQL (Postgres): guarda por filas, lo que no sirve para escanear cientos de columnas, y cobra 24/7.

## Consecuencias

No cobra en reposo, corre igual en la laptop, y entrenamiento y producción comparten el FE. No hay transacciones: la idempotencia se consigue sobrescribiendo la partición del mes, y la garantía de "una sola vez" está en el ADR 0004.
