# 0017. Eventarc maneja la suscripción: no hay tema dead-letter

- Estado: Aceptado (el alumno lo confirmó el 2026-12-05: no se usa dead-letter queue)
- Fecha: 2026-11-28
- Decidió: Claude, al escribir el Terraform; a confirmar por el alumno
- Modifica: ADR 0001, que preveía un tema `meses-nuevos-dlq`

## Contexto

El ADR 0001 dibujaba Pub/Sub con un tema dead-letter. El trigger de Eventarc sobre un tema de Pub/Sub crea y maneja su propia suscripción (con reintentos) y no permite configurarle una dead-letter. La alternativa era una suscripción push propia hacia la API de Workflows, pero esa API pide un token OAuth y Pub/Sub push solo manda tokens OIDC: no funciona sin una pieza más en el medio.

## Decisión

Se usa el trigger de Eventarc tal cual, sin tema DLQ. El tema `meses-nuevos` sigue siendo la cola explícita. Un evento que no se pudo procesar queda como ejecución fallida del workflow `despachar-mes` en la consola, con su log, y el ledger del mes (ADR 0004) dice si el job llegó a correr.

## Alternativas descartadas

Una suscripción push con DLQ hacia una Cloud Function o un servicio de Cloud Run que llame a Workflows: es una pieza más para algo que la consola ya muestra.

## Consecuencias

Hay una pieza menos. Para ver un evento perdido se miran las ejecuciones del workflow y `make estado-nube`, no un tema DLQ. Si en algún momento hace falta reprocesar eventos en masa, se revisa esta decisión.
