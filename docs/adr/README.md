# ADR — Registro de decisiones de arquitectura

Cada decisión que cambia cómo se construye u opera el pipeline queda acá (ver [0000](0000-registrar-decisiones.md)). Los ADR no se reescriben: si una decisión cambia, se escribe uno nuevo que reemplaza al anterior.

Diseño de origen: [`docs/superpowers/specs/2026-11-26-pipeline-arquitectura-design.md`](../../docs/superpowers/specs/2026-11-26-pipeline-arquitectura-design.md).

| # | Decisión | Estado |
|---|---|---|
| [0000](0000-registrar-decisiones.md) | Registrar las decisiones de arquitectura como ADR | Aceptado |
| [0001](0001-produccion-serverless-gcs-pub-sub-eventarc.md) | Producción serverless: GCS → Pub/Sub → Eventarc → Workflows → Cloud Run Job | Aceptado |
| [0002](0002-la-historia-en-parquet-particionado-por.md) | La historia en Parquet particionado por mes, leído con DuckDB | Aceptado |
| [0003](0003-terraform-plano-un-solo-estado-backend.md) | Terraform plano, un solo estado, backend en GCS | Aceptado |
| [0004](0004-cada-archivo-se-procesa-una-vez.md) | "Cada archivo se procesa una vez": un ledger en GCS con precondición, en Python | Aceptado |
| [0005](0005-tiempo-menos-de-5-min-por.md) | Tiempo: menos de 5 min por mes; el job tiene un timeout de 30 min | Reemplazado por 0018 |
| [0006](0006-cuatro-buckets-separados-el-de-modelos.md) | Cuatro buckets separados; el de modelos está protegido | Aceptado |
| [0007](0007-el-orquestador-del-mes-es-un.md) | El orquestador del mes es un script de Python con pasos explícitos | Aceptado |
| [0008](0008-validacion-minima-un-paso-reparar-que.md) | Validación mínima + un paso `reparar` que no falla | Aceptado |
| [0009](0009-produccion-usa-el-fe-del-equipo.md) | Producción usa el FE del equipo tal cual; no hay reglas nuevas para 2020 | Aceptado |
| [0010](0010-estrategias-como-modulos-produccion-yaml-en.md) | Estrategias como módulos, `produccion.yaml` en git y chequeo de manifiesto al cargar | Aceptado |
| [0011](0011-estrategias-del-esqueleto-el-lightgbm-baseline.md) | Estrategias del esqueleto: el LightGBM baseline con 6 semillas y con 1 | Reemplazado por 0019 |
| [0012](0012-la-fabrica-de-modelos-corre-en.md) | La fábrica de modelos corre en Cloud Batch, en VM spot, con la misma imagen | Aceptado |
| [0013](0013-proyecto-gcp-personal-en-us-central1.md) | Proyecto GCP personal en `us-central1`; los tres integrantes como owners; los tutores sin acceso | Aceptado |
| [0014](0014-el-reporte-es-un-html-estatico.md) | El reporte es un HTML estático y CSV en un bucket privado | Aceptado |
| [0015](0015-la-imagen-se-construye-con-cloud.md) | La imagen se construye con Cloud Build (linux/amd64) | Aceptado |
| [0016](0016-duckdb-lee-archivos-locales.md) | DuckDB lee archivos locales: el job baja de GCS lo que necesita | Aceptado |
| [0017](0017-eventarc-sin-dead-letter.md) | Eventarc maneja la suscripción: no hay tema dead-letter (modifica 0001) | Aceptado |
| [0018](0018-tiempo-hasta-15-min-por-mes.md) | Tiempo: hasta 15 min por mes, con 12 de trabajo planificado; timeout del job en 30 min (reemplaza 0005) | Aceptado |
| [0019](0019-produccion-usa-el-fe-y-los-modelos-de-experimentos-base.md) | Producción usa el FE y los modelos de `experimentos/base/`; todas las estrategias comparten ese FE (reemplaza 0011, modifica 0009; el punto del FE único lo modifica 0023) | Aceptado |
| [0020](0020-produccion-sigue-en-un-cloud-run-job-de-8-vcpu.md) | Producción sigue en un Cloud Run Job de 8 vCPU y 32 GiB (confirma 0001, con mediciones de T3) | Aceptado |
| [0021](0021-las-huellas-se-comparan-en-la-misma-plataforma.md) | Las huellas se comparan dentro de la misma plataforma; la de referencia es linux/amd64 | Aceptado |
| [0022](0022-201911-y-201912-se-puntuan-una-vez-para-el-reporte.md) | 201911 y 201912 se puntúan una sola vez, aparte, para que el reporte tenga más meses medidos | Aceptado |
| [0023](0023-cada-modelo-declara-su-fe-bayesian-ridge-como-retadora.md) | Cada modelo declara su FE; Bayesian Ridge entra a producción como estrategia retadora (modifica 0019) | Aceptado |
| [0024](0024-el-retroactivo-de-la-nube-corre-en-cloud-run.md) | `make retroactivo-nube` corre en el job de Cloud Run, no en la laptop (modifica 0022) | Aceptado |
| [0025](0025-estrategias-finales-y-cortes-elegidos-con-2019.md) | Estrategias finales y cortes elegidos con 2019: `base_9s` campeona, `base_9s_prop` y `br_9s` retadoras (modifica 0019 y 0023, cierra Q3) | Aceptado |
| [0026](0026-multiclase-como-estrategia-alternativa.md) | La multiclase (`mc_9s`) se suma como estrategia alternativa, no como campeona (modifica 0025) | Aceptado |
| [0027](0027-reglas-de-lectura-del-reporte.md) | Reglas de lectura del reporte: producción aparte, drift contra el ajuste e intervalos | Propuesto |
| [0028](0028-mc-lgbm-v2-con-la-receta-de-optuna.md) | `mc_9s` pasa a `mc_lgbm@v2`, entrenado con la receta de Optuna (T8) (modifica 0026) | Aceptado |

## Plantilla

```markdown
# NNNN. Título

- Estado: Propuesto | Aceptado | Reemplazado por NNNN
- Fecha: AAAA-MM-DD
- Decidió: quién

## Contexto
## Decisión
## Alternativas descartadas
## Consecuencias
```
