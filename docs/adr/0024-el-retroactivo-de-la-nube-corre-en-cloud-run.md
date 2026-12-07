# 0024. `make retroactivo-nube` corre en el job de Cloud Run, no en la laptop

- Estado: Aceptado (el alumno lo pidió el 2026-12-06: "prefiero lanzarlo en la nube")
- Fecha: 2026-12-06
- Decidió: el alumno; Claude propone cómo
- Modifica: ADR 0022, última consecuencia ("calcula en la laptop y escribe en el bucket")

## Contexto

El ADR 0022 puntúa 201911 y 201912 una sola vez, para el reporte. En la nube, `make retroactivo-nube` calculaba en la laptop y escribía en el bucket. Con Bayesian Ridge (ADR 0023) eso trae dos problemas:

- **Pisa la historia imputada de 201911 con la de la laptop.** Imputar en una Mac (arm64) puede dar números apenas distintos que en la nube (ADR 0021), y la producción de 2020 lee ese mes.
- **Depende de la máquina de quien lo corre:** dos FE sobre toda la historia piden ~10 GB y varios minutos por mes.

## Decisión

`make retroactivo-nube` ejecuta el job de Cloud Run `produccion` (la misma imagen, la misma plataforma linux/amd64 y las mismas cuentas que producción) con los argumentos cambiados: `gcloud run jobs execute produccion --args=pipeline.operar,retroactivo --wait`. Adentro, `pipeline.operar retroactivo` hace lo mismo que en local (los pasos `imputar`, `features` y `puntuar` para 201911 y 201912) contra los buckets.

`make retroactivo` (local) no cambia.

## Alternativas descartadas

- **Seguir calculando en la laptop:** es lo que se quiere evitar.
- **Un Cloud Run Job aparte para el retroactivo:** más Terraform para algo que se corre una vez; el job de producción ya tiene la imagen, la memoria y los permisos.
- **Cloud Batch:** aprovisiona en minutos y no hace falta una VM grande.

## Consecuencias

- Necesita la imagen al día (`make imagen`): corre el código desplegado, no el de la laptop.
- Usa el timeout del job (1.800 s): con dos FE, los dos meses entran con margen (~8 min cada uno).
- Mientras corre, el job está ocupado con el retroactivo. Se corre antes de subir 202001, nunca durante la clase.
