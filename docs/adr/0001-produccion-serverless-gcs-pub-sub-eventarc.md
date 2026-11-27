# 0001. Producción serverless: GCS → Pub/Sub → Eventarc → Workflows → Cloud Run Job

- Estado: Aceptado
- Fecha: 2026-11-26
- Decidió: el alumno, a propuesta de Claude (diseño: `docs/superpowers/specs/2026-11-26-pipeline-arquitectura-design.md`)

## Contexto

El tutor le pasa el archivo al equipo, alguien lo sube y todo lo demás tiene que pasar solo, en menos de 5 min por mes. Lo que tarda en arrancar cuenta para ese tiempo. Hay que gastar dentro de los US$300 de la prueba gratuita.

## Decisión

Subir `input/<yyyymm>.csv` al bucket de entrada genera una notificación `OBJECT_FINALIZE` a un tema de Pub/Sub (con un tema dead-letter). Un trigger de Eventarc lanza el workflow `despachar-mes` de Cloud Workflows, que valida el nombre del archivo y ejecuta el Cloud Run Job `produccion` con el mes como argumento (8 vCPU, 32 GiB, 0 reintentos). El job corre la imagen del repo. Workflows está porque Eventarc no puede disparar un Cloud Run Job directamente.

## Alternativas descartadas

(B) Una VM que consume Pub/Sub, siempre prendida o en un MIG de 0 a 1: paga todo el tiempo o pierde 1–3 min arrancando, y el SO, la supervisión y los reintentos quedan a cargo nuestro. Cloud Composer/Airflow: unos US$300/mes y minutos de arranque. Vertex Pipelines: demasiado para explicarlo en el examen. Cloud Function con todo el pipeline: límites de memoria y de tiempo.

## Consecuencias

Arranca en segundos y no cobra mientras no corre. La cola es explícita y se ve en la consola. El techo es 8 vCPU / 32 GiB por tarea: alcanza para puntuar, pero hay que medirlo. El mismo contenedor corre en la laptop.
