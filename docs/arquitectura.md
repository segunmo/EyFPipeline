# Arquitectura del pipeline productivo

Cómo está armado el pipeline de la Segunda Competencia y por qué. Las decisiones, una por archivo, están en [docs/adr/](adr/README.md); el diseño completo, en [la spec](superpowers/specs/2026-11-26-pipeline-arquitectura-design.md); cómo operarlo, en [OPERACION.md](OPERACION.md).

**Simulación animada:** [simulacion/pipeline.html](simulacion/pipeline.html) muestra un mes recorriendo estas piezas, con zoom, una ficha por pieza y escenarios (mes normal, archivo ignorado, mes duplicado, falla y reproceso, maduración de la clase). Se abre con doble clic, sin red. Si cambiás la arquitectura, actualizala en el mismo commit (HANDOFF §6.9).

## 1. La idea en una línea

Subir `input/<yyyymm>.csv` a un bucket alcanza: un evento dispara un job que procesa el mes de punta a punta y deja `output/churn_<yyyymm>.csv` y el reporte actualizado, dentro de 15 min por mes desde la subida, con el trabajo planificado en 12 (ADR 0018). Medido en Cloud Run: 3,5–5 min por mes (ADR 0020). Todo lo pesado (entrenar) va aparte, en la fábrica.

## 2. Vista general

```mermaid
flowchart LR
    subgraph laptop["Laptop de un integrante"]
        CSV["202007.csv<br/>(lo pasa el tutor)"]
    end

    subgraph gcp["Google Cloud · us-central1"]
        IN[("eyf-…-entrada<br/>input/")]
        PS{{"Pub/Sub<br/>meses-nuevos"}}
        EA["Eventarc<br/>mes-nuevo"]
        WF["Workflows<br/>despachar-mes"]
        JOB["Cloud Run Job<br/>produccion<br/>8 vCPU · 32 GiB"]
        DATOS[("eyf-…-datos<br/>historia · ledger · scores · métricas")]
        MOD[("eyf-…-modelos<br/>catálogo + manifiestos")]
        OUT[("eyf-…-salidas<br/>output/ · reporte/")]
        AR["Artifact Registry<br/>pipeline/eyf"]
        BATCH["Cloud Batch<br/>VM spot · fábrica"]
    end

    CSV -- "make subir / consola" --> IN
    IN -- "OBJECT_FINALIZE<br/>prefijo input/" --> PS
    PS --> EA --> WF
    WF -- "jobs.run(mes)<br/>espera" --> JOB
    AR -. imagen .-> JOB
    AR -. "misma imagen" .-> BATCH
    JOB <--> DATOS
    MOD -- "solo lectura" --> JOB
    JOB --> OUT
    BATCH <--> DATOS
    BATCH --> MOD
```

| Pieza | Qué hace | ADR |
|---|---|---|
| Bucket de entrada | recibe el CSV del mes; su notificación es el disparador | 0001, 0006 |
| Pub/Sub + Eventarc | la cola: lleva el evento al workflow, con reintentos | 0001, 0017 |
| Workflows | valida el nombre (`input/\d{6}.csv`) y corre el job con el mes; si no, lo ignora y lo loguea | 0001 |
| Cloud Run Job | el orquestador del mes: un script de Python con pasos explícitos | 0007 |
| Bucket de datos | la "base de datos": Parquet por mes leído con DuckDB | 0002, 0016 |
| Bucket de modelos | el catálogo; versionado y protegido contra `destroy` | 0006, 0010 |
| Bucket de salidas | lo que se entrega y lo que se mira | 0014 |
| Cloud Batch | la fábrica: entrena en VM spot con la misma imagen | 0012 |

## 3. Un mes, paso a paso

```mermaid
sequenceDiagram
    autonumber
    actor Op as Integrante
    participant IN as Bucket entrada
    participant WF as Workflow
    participant JOB as Job produccion
    participant D as Bucket datos
    participant M as Bucket modelos
    participant S as Bucket salidas

    Op->>IN: gcloud storage cp 202007.csv input/
    IN-->>WF: evento (vía Pub/Sub + Eventarc)
    WF->>WF: ¿el nombre es input/AAAAMM.csv?
    WF->>JOB: run(args = [pipeline.produccion, 202007, --evento])
    JOB->>D: reclamar ledger/202007.json (ifGenerationMatch=0)
    alt ya existía
        JOB-->>WF: "ya procesado" / "en_curso": no hace nada
    else primera vez
        JOB->>IN: bajar el CSV
        JOB->>JOB: validar_entrada → reparar
        JOB->>D: historia (crudo + reparado), clase de m−2 y m−1
        JOB->>M: imputador.joblib de br_lgbm (sha256), si alguna estrategia usa Bayesian Ridge
        JOB->>D: imputar el mes → historia/imputado/<huella>/ (los anteriores ya están, ADR 0023)
        JOB->>D: bajar la historia 201901…m → un FE por cada uno que usen las estrategias (ADR 0019, 0023)
        JOB->>D: drift (PSI) contra 201912 y m−1
        JOB->>M: cargar modelos (chequea sha256, fe_version, meses)
        JOB->>D: scores de cada estrategia
        JOB->>S: output/churn_202007.csv (la campeona)
        JOB->>D: métricas de los meses con clase madura
        JOB->>S: reporte/index.html + CSV
        JOB->>D: ledger = ok (con tiempos)
    end
    WF-->>Op: ejecución ok/falló (consola, make estado-nube)
```

Los pasos y por qué existen:

| # | Paso | Para qué |
|---|---|---|
| 0 | `reclamar` | cada archivo se procesa **una sola vez**, aunque el evento llegue dos veces (ADR 0004) |
| 1 | `validar_entrada` | solo lo mínimo: clave del cliente, mes = nombre del archivo, el mes sigue al último `ok`, sin clase (ADR 0008) |
| 2 | `reparar` | detecta columnas faltantes, en cero, en nulo, con tipos raros o de más; las lleva a nulo y lo anota. **Nunca falla** (ADR 0008) |
| 3 | `agregar_historia` | guarda el mes tal como llegó y la versión reparada (la que lee el FE) |
| 4 | `reconstruir_clase` | con el mes nuevo se conoce BAJA_1 de m−1 y la clase completa de m−2 |
| 5 | `imputar` | solo si alguna estrategia usa el FE Bayesian Ridge: imputa el mes con el imputador de Pedro (fijo, verificado por sha256) y lo guarda; los meses anteriores ya están imputados (ADR 0023) |
| 6 | `features` | cada FE que usan las estrategias, una vez: `equipo-v2` (1.514 columnas) sobre la historia reparada y `bayesian-ridge-v4` (3.026) sobre la imputada. Lags, deltas, negocio, macro y agregados sobre **toda** la historia del cliente, con el **mismo código** que el entrenamiento (ADR 0009, 0019, 0023) |
| 7 | `drift` | PSI de cada variable contra 201912 y contra el mes anterior |
| 8 | `puntuar` | cada estrategia de `produccion.yaml` puntúa a todos los clientes con las features del FE de sus modelos |
| 9 | `elegir` | la campeona define `probabilidad` y `enviar` en `churn_<m>.csv` |
| 10 | `madurar` | ganancia real, AUC y curva de los meses cuya clase ya se completó |
| 11 | `reporte` | regenera el HTML y los CSV desde cero, con todos los meses |
| 12 | `cerrar` | ledger `ok` y los tiempos de la corrida |

Si un paso falla, el ledger queda `fallido` con el paso y el error, y `make reprocesar-nube MES=<m>` lo vuelve a correr. Que algo se procese dos veces es siempre una decisión de alguien.

## 4. Cuándo se conoce la clase

La clase de un mes se completa recién dos meses después: BAJA_2 en m quiere decir que el cliente está en m+1 y no en m+2. Por eso el reporte muestra la ganancia real con dos meses de atraso.

| Último mes procesado | 202001 | 202002 | 202003 | 202004 |
|---|---|---|---|---|
| 202001 | puntuado, sin clase | | | |
| 202002 | se sabe BAJA_1 | puntuado, sin clase | | |
| 202003 | **clase completa → ganancia real** | se sabe BAJA_1 | puntuado, sin clase | |
| 202004 | ✓ | **clase completa → ganancia real** | se sabe BAJA_1 | puntuado, sin clase |

En la clase: cuando se procese 202009, el reporte ya muestra la ganancia real hasta 202007.

## 5. Dónde vive cada cosa

```mermaid
flowchart TB
    subgraph datos["eyf-…-datos (la base de datos)"]
        H1["historia/crudo/foto_mes=YYYYMM/"]
        H2["historia/reparado/foto_mes=YYYYMM/"]
        H3["historia/clase/foto_mes=YYYYMM/"]
        H4["historia/esquema.json"]
        L["ledger/YYYYMM.json"]
        SC["scores/foto_mes=…/estrategia=…/"]
        ME["metricas/ · reparaciones/ · corridas/"]
    end
    subgraph modelos["eyf-…-modelos"]
        C["catalogo/&lt;id&gt;/&lt;version&gt;/manifest.json + archivos"]
    end
    subgraph salidas["eyf-…-salidas"]
        O["output/churn_YYYYMM.csv"]
        R["reporte/index.html + *.csv"]
    end
    subgraph entrada["eyf-…-entrada"]
        I["input/YYYYMM.csv"]
    end
```

- **2019** entra una sola vez, con `make sembrar-nube`, desde el crudo. **2020 en adelante** entra solo por `input/`. La guarda de meses lo hace cumplir (`comun/meses.py`).
- Los modelos solo se aceptan si su manifiesto coincide con la imagen: sha256, un `fe_version` que producción sabe calcular y meses de ajuste dentro de 2019 (ADR 0010, 0023).
- Estrategias hoy (ADR 0025): `base_9s` (campeona, top 4.500) y `base_9s_prop` (los mismos puntajes, corte del 3,5 % de los clientes del mes) con el FE `equipo-v2`, `br_9s` (retadora, top 4.500) con `bayesian-ridge-v4`, y `mc_9s` (alternativa multiclase, top 4.500, ADR 0026) con `equipo-v2` y modelos que entrena la fábrica (`fabrica/entrenar_multiclase.py`; `mc_lgbm@v2`, la receta de Optuna, ADR 0027). Una estrategia no puede mezclar modelos de FE distintos; las que solo cambian el corte se puntúan una vez.

## 6. Producción y fábrica: dos pipelines, un mismo código

```mermaid
flowchart LR
    subgraph comun["comun/ (compartido)"]
        FE["features.py<br/>FE del equipo"]
        FEBR["features_br.py<br/>FE Bayesian Ridge"]
        CL["clase.py"]
        CAT["catalogo.py"]
        ALM["almacen.py<br/>local | gs://"]
    end
    subgraph prod["pipeline/ · producción<br/>≤ 15 min por mes"]
        P["produccion.py"]
        E["estrategias/ + produccion.yaml"]
    end
    subgraph fab["fabrica/ · entrenamiento<br/>horas, a mano"]
        F["python -m fabrica &lt;etapa&gt;"]
    end
    FE --> P
    FEBR --> P
    FE --> F
    CL --> P
    CL --> F
    CAT --> P
    F -- "publica versión<br/>+ manifiesto" --> CAT
    ALM --> P
    ALM --> F
```

La regla de las slides de la cátedra: el entrenamiento puede ser lento y caro, la producción tiene que ser rápida y no sorprender. Las dos usan la misma imagen y el mismo módulo de features, así que lo que se mide en entrenamiento es lo que corre en producción.

## 7. Permisos: una cuenta por pieza

```mermaid
flowchart LR
    EA["sa-eventarc"] -- "workflows.invoker" --> WF["Workflow"]
    WF -. "corre como" .-> SW["sa-workflow"]
    SW -- "run.developer + actuar como sa-produccion" --> JOB["Job"]
    JOB -. "corre como" .-> SP["sa-produccion"]
    SP -- "escribe" --> D[("datos")]
    SP -- "escribe" --> S[("salidas")]
    SP -- "lee" --> IN[("entrada")]
    SP -- "lee" --> M[("modelos")]
    SF["sa-fabrica"] -- "escribe" --> D
    SF -- "escribe" --> M
    SB["sa-build"] -- "escribe imagen" --> AR["Artifact Registry"]
```

Producción no puede pisar modelos, y la fábrica no toca entrada ni salidas.

## 8. Lo mismo en términos de AWS

| AWS | En este proyecto (GCP) |
|---|---|
| S3 bucket | Cloud Storage bucket (×4, más el del tfstate) |
| S3 Event Notification → SNS | notificación del bucket → Pub/Sub `meses-nuevos` |
| EventBridge rule | Eventarc trigger `mes-nuevo` |
| Step Functions | Workflows `despachar-mes` |
| ECS task en Fargate (o Batch en Fargate) | Cloud Run Job `produccion` |
| ECR | Artifact Registry `pipeline` |
| CodeBuild | Cloud Build (`cloudbuild.yaml`, cuenta `sa-build`) |
| AWS Batch en Spot | Cloud Batch en VM spot (la fábrica) |
| IAM role por componente / `iam:PassRole` | service account por pieza / `roles/iam.serviceAccountUser` |
| CloudWatch Logs | Cloud Logging |
| AWS Budgets | presupuesto de facturación (50/90/100 % de US$300) |
| backend S3 + DynamoDB para Terraform | bucket de tfstate en GCS (con lock incluido) |

## 9. Local y nube: el mismo código

```mermaid
flowchart LR
    subgraph local["Laptop"]
        LM["make simular"] --> LP["procesar_mes()<br/>en un proceso nuevo por mes"]
        LP --> LF[("work/local/{entrada,datos,modelos,salidas}")]
    end
    subgraph nube["Nube"]
        NM["make simular-nube"] -- "sube y espera el ledger" --> NB[("gs://eyf-…-entrada")]
        NB -- "evento" --> NJ["Cloud Run Job<br/>procesar_mes()"]
        NJ --> NF[("gs://eyf-…-{datos,modelos,salidas}")]
    end
```

La única diferencia son las variables `EYF_ENTRADA`, `EYF_DATOS`, `EYF_MODELOS` y `EYF_SALIDAS`: una carpeta o un `gs://` (`comun/almacen.py`). Los tests corren todo local, en un mundo sintético chico.

## 10. Cómo evoluciona

| Querés… | Tocás | No tocás |
|---|---|---|
| sumar una estrategia | un módulo en `pipeline/estrategias/` + una entrada en `produccion.yaml` + `make imagen` | infra, reporte |
| cambiar la campeona o el corte | una línea de `produccion.yaml` + `make imagen` | todo lo demás |
| un modelo nuevo | `make entrenar` → versión nueva en el catálogo → subirla en `produccion.yaml` | código de producción |
| features nuevas | `comun/features.py` + subir `FE_VERSION` → reentrenar (la carga lo exige) | infra |
| otro FE al lado del actual | un módulo en `comun/` + su entrada en `FES` (`comun/catalogo.py`) + un caso en `_features` (ADR 0023) | infra, estrategias |
| tratar archivos rotos | una regla en `pipeline/reparar.py` | FE, modelos |
| más CPU o memoria | `job_cpu` / `job_memoria` en Terraform | código |
