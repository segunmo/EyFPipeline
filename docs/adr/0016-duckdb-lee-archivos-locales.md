# 0016. DuckDB lee archivos locales: el job baja de GCS lo que necesita

- Estado: Aceptado
- Fecha: 2026-11-28
- Decidió: el alumno, a propuesta de Claude (plan `docs/superpowers/plans/2026-11-26-pipeline-1-local.md`)

## Contexto

El diseño (§5.2) proponía que DuckDB leyera `gs://` directo con `httpfs`. Para GCS, eso pide claves HMAC: un secreto más para crear, guardar y rotar, en un repo público.

## Decisión

DuckDB solo lee archivos locales. `Almacen.bajar()` copia a un directorio temporal del job lo que el mes necesita, que son unos 3 meses de historia de unos 30 MB cada uno y los modelos, de unos 330 MB, y `Almacen.subir()` / `escribir_bytes()` escriben de vuelta. La autenticación es siempre la de la service account (ADC).

## Alternativas descartadas

`httpfs` con claves HMAC: hay un secreto más que manejar. gcsfuse dentro del contenedor: pide privilegios y agrega latencia y fallas poco claras.

## Consecuencias

No hay credenciales extra, y el mismo código corre local y en la nube. Bajar los datos cuesta unos segundos por mes, que cuentan para los 5 min (ADR 0005). El disco temporal de Cloud Run usa la memoria del job, que tiene 32 GiB.

`puntuar` recibe además los parámetros de la estrategia: `puntuar(features, artefactos, params)`. El ADR 0010 no cambia en lo demás.
