# 0007. El orquestador del mes es un script de Python con pasos explícitos

- Estado: Aceptado
- Fecha: 2026-11-26
- Decidió: el alumno, a propuesta de Claude (diseño: `docs/superpowers/specs/2026-11-26-pipeline-arquitectura-design.md`)

## Contexto

Hace falta orquestar unos 12 pasos por mes, que todo el equipo entienda y que corran igual local y en la nube.

## Decisión

`python -m pipeline.produccion <yyyymm>` corre en orden: reclamar → validar_entrada → reparar → agregar_historia → reconstruir_clase → features → drift → puntuar → elegir → madurar → reporte → cerrar. Cada paso es una función que se cronometra y loguea. Si un paso falla, el mes queda `fallido` y no se escribe la salida. Un módulo de I/O (`comun/almacen.py`) resuelve las rutas a `gs://` o a carpetas locales según las variables de entorno.

## Alternativas descartadas

Un framework de orquestación (Airflow, Prefect, Dagster): más piezas para operar y explicar, para un DAG lineal.

## Consecuencias

Se lee de arriba abajo. Sumar un paso es sumar una función. Workflows queda solo como despachador (ADR 0001).
