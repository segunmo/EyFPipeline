# Pipeline productivo, parte 2: la nube (Terraform, imagen, eventos, fábrica) — plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Que subir `input/<yyyymm>.csv` a `gs://<p>-entrada` dispare solo el job de producción en Cloud Run, con toda la infraestructura en Terraform. También, que se pueda bajar y levantar con un comando y lanzar la fábrica en Cloud Batch.

**Architecture:** GCS → Pub/Sub → Eventarc → Cloud Workflows → Cloud Run Job (ADR 0001), cuatro buckets (ADR 0006), Terraform plano con backend GCS (ADR 0003) y la imagen construida con Cloud Build (ADR 0015). El código Python es el de la parte 1, sin cambios de lógica: acá solo cambian las variables de entorno `EYF_*`, que apuntan a `gs://`.

**Tech Stack:** Terraform ≥ 1.9 con el provider `hashicorp/google` (fijar la versión exacta en `versions.tf`), `gcloud`, Cloud Build, Artifact Registry, Cloud Run Jobs, Pub/Sub, Eventarc, Workflows, Cloud Batch, Billing Budgets.

**Spec:** `docs/superpowers/specs/2026-11-26-pipeline-arquitectura-design.md`, `docs/adr/`. **Requiere** la parte 1 terminada (`docs/superpowers/plans/2026-11-26-pipeline-1-local.md`).

## Global Constraints

- Todas las de la parte 1.
- Región `us-central1` (ADR 0013). Proyecto personal en la prueba gratuita: **no más de 8 vCPU simultáneas en Compute Engine**. Cloud Run Job de 8 vCPU / 32 GiB, timeout de 1800 s, `max_retries = 0`.
- Nada del proyecto en git: `infra/terraform/*/terraform.tfvars` y `*.tfstate*` van a `.gitignore`. Se versiona `terraform.tfvars.example`.
- Variables: `proyecto`, `region` (por defecto `us-central1`), `prefijo`, `integrantes` (lista de emails → `roles/owner`), `cuenta_facturacion`, `presupuesto_usd` (por defecto 300).
- Nombres: buckets `${prefijo}-entrada`, `-datos`, `-modelos` y `-salidas`; tema `meses-nuevos` y `meses-nuevos-dlq`; workflow `despachar-mes`; job `produccion`; repositorio de Artifact Registry `pipeline`.
- `${prefijo}-modelos`: `versioning { enabled = true }` y `lifecycle { prevent_destroy = true }`. Los otros tres: `force_destroy = true`. Todos con `uniform_bucket_level_access = true` y `public_access_prevention = "enforced"`.
- Service accounts con permisos mínimos:
  - `sa-produccion`: `objectAdmin` en datos y salidas, `objectViewer` en entrada y modelos.
  - `sa-workflow`: `run.developer` para ejecutar el job, y `run.invoker`.
  - `sa-eventarc`: `workflows.invoker` + `eventarc.eventReceiver`.
  - `sa-fabrica`: `objectAdmin` en datos y modelos, y lo que Batch pida para sus logs.
- El agente de servicio de GCS necesita `pubsub.publisher` sobre el tema para que la notificación funcione.
- Credenciales: siempre ADC (`gcloud auth application-default login`) o la service account adjunta; nunca un JSON.

## Review Focus

1. **Subir un archivo con otro nombre** (`input/202007 (1).csv`, `input/notas.txt`, `otra/202007.csv`): el workflow termina sin lanzar el job y deja un log que dice por qué (Task 4, paso de verificación).
2. **El mismo archivo subido dos veces seguidas, mientras la primera corrida sigue en curso:** el segundo job ve `en_curso` en el ledger y termina sin efectos (Task 6, verificación de idempotencia).
3. **`terraform destroy` con modelos publicados:** falla en el bucket de modelos, a propósito. `make destruir` lo saca del destroy (`-target` sobre todo lo demás o `terraform state rm`) y lo dice en la salida (Task 5).
4. **Un integrante sin `gcloud auth application-default login`:** `make` falla temprano con un mensaje que dice qué comando correr (Task 5).
5. **La primera subida después de `make levantar`:** el job se lanza aunque la imagen sea nueva. `make levantar` construye la imagen **antes** del `apply` del job, o el job apunta a `:latest` y el `apply` espera a que exista (Task 5).

---

## Mapa de archivos

```
Dockerfile, .dockerignore
infra/terraform/bootstrap/{main,variables,outputs,versions}.tf     bucket de tfstate + APIs
infra/terraform/main/{versions,variables,outputs}.tf
infra/terraform/main/buckets.tf        4 buckets + IAM de buckets
infra/terraform/main/iam.tf            service accounts + roles/owner de integrantes
infra/terraform/main/eventos.tf        Pub/Sub + notificación + Eventarc
infra/terraform/main/workflow.tf       + workflows/despachar_mes.yaml
infra/terraform/main/job.tf            Artifact Registry + Cloud Run Job
infra/terraform/main/presupuesto.tf    alerta de presupuesto
infra/terraform/*/terraform.tfvars.example
infra/batch/entrenar.json.tpl          plantilla de job de Cloud Batch
fabrica/__main__.py                    entrypoint: python -m fabrica <etapa>
pipeline/operar.py                     (+) modo nube de simular/reprocesar/estado/tablero
Makefile                               (+) objetivos de nube
docs/OPERACION.md                      guía de operación para el equipo
```

---

### Task 1: Imagen de contenedor

**Files:**
- Create: `Dockerfile`, `.dockerignore`

**Interfaces:**
- Produces: una imagen `python:3.14.2-slim` (linux/amd64) con `requirements.txt` instalado, el repo copiado sin `data/`, `work/`, `.venv/`, `.git/`, `input/` ni `output/`, `ENTRYPOINT ["python", "-m"]` y `CMD ["pipeline.produccion", "--help"]`. Así la fábrica usa la misma imagen con otros argumentos (`fabrica <etapa>`). Corre con un usuario sin privilegios.

- [ ] **Step 1:** `docker build --platform linux/amd64 -t eyf-pipeline .` (local, solo para probar; la imagen de verdad la construye Cloud Build en la Task 3).
- [ ] **Step 2: Verificar el contenedor con almacenes locales montados.** Correr
  ```
  docker run --rm -v $PWD/work/local:/w \
    -e EYF_ENTRADA=/w/entrada -e EYF_DATOS=/w/datos -e EYF_MODELOS=/w/modelos -e EYF_SALIDAS=/w/salidas \
    eyf-pipeline pipeline.produccion 202001
  ```
  después de `make reset && make sembrar && make publicar-baseline` y de copiar `202001.csv` a `work/local/entrada/input/`. Para que pase, termina con `ok` y escribe `churn_202001.csv`.
- [ ] **Step 3:** Verificar que en la imagen no quedaron datos: `docker run --rm --entrypoint sh eyf-pipeline -c 'find / -name "*.parquet" -o -name "*.csv.gz" 2>/dev/null | grep -v site-packages'` no imprime nada.
- [ ] **Step 4: Commit** `"Dockerfile del pipeline (producción y fábrica en la misma imagen)"`

---

### Task 2: Terraform bootstrap

**Files:**
- Create: `infra/terraform/bootstrap/*.tf`, `infra/terraform/bootstrap/terraform.tfvars.example`
- Modify: `.gitignore` (`*.tfstate*`, `.terraform/`, `terraform.tfvars`, `.terraform.lock.hcl` **no**: el lock sí se versiona)

**Interfaces:**
- Produces: el bucket `${prefijo}-tfstate` (versionado, `prevent_destroy`) y las APIs habilitadas: `run`, `workflows`, `eventarc`, `pubsub`, `storage`, `artifactregistry`, `cloudbuild`, `batch`, `compute`, `logging`, `billingbudgets`, `iam`, `cloudresourcemanager`. El output `bucket_tfstate`.

- [ ] **Step 1:** Escribir los `.tf` con estado local (`infra/terraform/bootstrap/terraform.tfstate`, ignorado por git).
- [ ] **Step 2: Verificar:** `terraform -chdir=infra/terraform/bootstrap init && terraform -chdir=infra/terraform/bootstrap apply`. Para que pase, `gcloud storage ls` muestra `gs://<prefijo>-tfstate/` y `gcloud services list --enabled` incluye las 13 APIs.
- [ ] **Step 3: Verificar la cuota:** `gcloud compute regions describe us-central1 --format="value(quotas)"` y anotar el límite de CPUS en `docs/OPERACION.md` (lo confirma o lo corrige respecto de las 8 vCPU).
- [ ] **Step 4: Commit** `"Terraform bootstrap: bucket de estado y APIs"`

---

### Task 3: Terraform main: buckets, IAM, Artifact Registry y el job

**Files:**
- Create: `infra/terraform/main/{versions,variables,outputs,buckets,iam,job}.tf`, `infra/terraform/main/terraform.tfvars.example`
- Modify: `Makefile` (objetivo `imagen`)

**Interfaces:**
- Consumes: el bucket del tfstate (backend `gcs`, `prefix = "main"`, configurado por `-backend-config=bucket=...` para que el nombre no quede en git).
- Produces:
  - Los 4 buckets, las 4 service accounts y los permisos de las Global Constraints.
  - `roles/owner` para cada `integrantes`.
  - Artifact Registry `pipeline`.
  - El Cloud Run Job `produccion`: imagen `${region}-docker.pkg.dev/${proyecto}/pipeline/eyf:latest`, `sa-produccion`, 8 CPU, `32Gi`, `timeout = "1800s"`, `max_retries = 0`, `task_count = 1`, `args = ["pipeline.produccion"]` y las env `EYF_ENTRADA=gs://${prefijo}-entrada`, `EYF_DATOS`, `EYF_MODELOS` y `EYF_SALIDAS`.
  - Outputs: los nombres de los buckets, el del job y el de la imagen.
  - `make imagen`: `gcloud builds submit --tag <imagen> .`.

- [ ] **Step 1:** Escribir los `.tf`. **Step 2:** `make imagen` → la imagen existe en Artifact Registry.
- [ ] **Step 3: Verificar:** `terraform -chdir=infra/terraform/main apply`. Después, `gcloud run jobs execute produccion --region us-central1 --args=pipeline.produccion,201912 --wait` tiene que fallar con el mensaje de la guarda de meses (prueba que la imagen, la service account y los buckets están conectados sin datos todavía).
- [ ] **Step 4: Commit** `"Terraform: buckets, service accounts, Artifact Registry y Cloud Run Job"`

---

### Task 4: Eventos: notificación, Pub/Sub, Eventarc y Workflow

**Files:**
- Create: `infra/terraform/main/eventos.tf`, `infra/terraform/main/workflow.tf`, `infra/terraform/main/workflows/despachar_mes.yaml`

**Interfaces:**
- Produces:
  - `google_storage_notification` sobre `${prefijo}-entrada`: `event_types = ["OBJECT_FINALIZE"]`, `object_name_prefix = "input/"`, `payload_format = "JSON_API_V1"` → tema `meses-nuevos`.
  - La suscripción que crea Eventarc lleva `dead_letter_policy` → `meses-nuevos-dlq`, con 5 intentos. Si el recurso de Eventarc no expone eso, se crea una suscripción push propia hacia el workflow, con DLQ. Elegir una de las dos y anotarla en el ADR 0001 como consecuencia.
  - El trigger de Eventarc (`google.cloud.pubsub.topic.v1.messagePublished`) → workflow `despachar-mes`, con `sa-eventarc`.
  - `despachar_mes.yaml`:
    1. decodifica `event.data.message.data` (base64 → JSON) y toma `name`;
    2. si `name` no coincide con `^input/[0-9]{6}\.csv$`, `sys.log` "ignorado: <name>" y `return`;
    3. `mes = text.substring(name, 6, 12)`;
    4. llama `googleapis.run.v2.projects.locations.jobs.run` con `overrides.containerOverrides[0].args = ["pipeline.produccion", mes]` (el conector espera a que termine);
    5. `sys.log` con el resultado; si el job falló, `raise` para que la ejecución quede en rojo en la consola.

- [ ] **Step 1:** Escribir los `.tf` y el YAML. **Step 2:** `terraform apply`.
- [ ] **Step 3: Verificar el filtro.** `gcloud storage cp README.md gs://<p>-entrada/input/notas.txt`. Para que pase, en `gcloud workflows executions list despachar-mes` aparece una ejecución `SUCCEEDED` con el log "ignorado" y **no** hay ejecuciones nuevas del job (`gcloud run jobs executions list --job produccion`).
- [ ] **Step 4: Verificar el camino feliz.** `make sembrar-nube` (Task 5) y después subir `202001.csv`. Para que pase, `churn_202001.csv` aparece en `gs://<p>-salidas/output/` y el ledger dice `ok`. Anotar el `total` de `corridas/202001/*.json` y la latencia del evento (la creación del objeto contra la creación de la ejecución del job).
- [ ] **Step 5: Commit** `"Eventos: notificación de GCS → Pub/Sub → Eventarc → workflow despachar-mes"`

---

### Task 5: Operar la nube: levantar, bajar, sembrar, simular

**Files:**
- Modify: `Makefile`, `pipeline/operar.py`
- Create: `infra/terraform/main/presupuesto.tf`
- Test: `tests/test_operar.py` (el modo nube con un `Almacen` local que simula `gs://`: `simular` sube y espera el ledger sin llamar a `procesar_mes`)

**Interfaces:**
- Produces:
  - `presupuesto.tf`: `google_billing_budget` sobre `cuenta_facturacion` y el proyecto, `presupuesto_usd`, umbrales 0,5 / 0,9 / 1,0, aviso por email a los integrantes.
  - `operar simular` en modo nube (los almacenes son `gs://`): sube cada CSV y consulta `ledger/<m>.json` cada 10 s hasta `ok` (sigue) o `fallido` (corta y muestra el error), con un límite de 1800 s.
  - `operar reprocesar --mes M` en modo nube: `ledger.liberar` + `gcloud run jobs execute produccion --args=pipeline.produccion,M --wait` (por `subprocess`; el comando se imprime antes de correr).
  - `operar tablero`: baja `reporte/index.html` a `work/tablero/` y lo abre (`webbrowser`).
  - `operar estado`: igual que en local, leyendo `gs://`.
  - Makefile de nube. Cada objetivo lee los nombres de `terraform output -json`, no a mano:
    - `chequear` (verifica `gcloud`, ADC y `terraform`, y dice qué falta);
    - `levantar` = `chequear` + bootstrap `apply` + `imagen` + main `apply` + `sembrar-nube` + `publicar-baseline-nube`;
    - `destruir` = `terraform destroy` de todo menos `google_storage_bucket.modelos` (con `-target` explícitos generados desde `terraform state list`), que avisa que el bucket de modelos y el tfstate quedan;
    - `sembrar-nube` (la siembra local corre con `EYF_*` apuntando a `gs://`);
    - `publicar-baseline-nube`;
    - `subir MES=` (`gcloud storage cp work/simulacion/input/$(MES).csv gs://<p>-entrada/input/`);
    - `simular-nube`, `reset-nube`, `reprocesar-nube MES=`, `estado-nube`, `tablero`;
    - `logs MES=` (`gcloud logging read` filtrado por el job y `[<MES>]`).

- [ ] **Step 1:** Test del modo nube de `simular` → FAIL. **Step 2:** Implement. **Step 3:** → PASS.
- [ ] **Step 4: Verificar:** `make chequear` en una terminal sin ADC sugiere `gcloud auth application-default login`.
- [ ] **Step 5: Commit** `"Operación de la nube: levantar, destruir, sembrar, simular, reprocesar, tablero y presupuesto"`

---

### Task 6: La fábrica en Cloud Batch

**Files:**
- Create: `fabrica/__main__.py`, `infra/batch/entrenar.json.tpl`
- Modify: `Makefile` (objetivo `entrenar ETAPA= MAQUINA=`), `infra/terraform/main/iam.tf` (`sa-fabrica`)

**Interfaces:**
- Produces:
  - `python -m fabrica <etapa> [args]` despacha a `fabrica.<etapa>.main(args)`. Por ahora la única etapa es `publicar_baseline`. Las de verdad (armado, FE, BO, final) son trabajo posterior y siguen el mismo contrato: idempotentes, con checkpoints en `gs://<p>-datos/fabrica/<etapa>/` y la salida en el catálogo con manifiesto.
  - Para que `publicar_baseline` corra en Batch, primero hay que subir los modelos crudos a `gs://<p>-datos/fabrica/insumos/modelos_baseline_equipo/`. `publicar_baseline` acepta `--origen` (una ruta local o `gs://`).
  - `entrenar.json.tpl`: un job de Batch con un task:
    - contenedor = la imagen del pipeline, `entrypoint` = `python`, `commands` = `["-m","fabrica","${ETAPA}"]`;
    - `provisioningModel: SPOT`, `machineType` = `${MAQUINA}` (por defecto `e2-standard-8`, que entra en las 8 vCPU);
    - `maxRetryCount: 3`, con `lifecyclePolicies` que reintentan ante preemption (código 50001);
    - `serviceAccount` = `sa-fabrica`, logs a Cloud Logging.
  - `make entrenar ETAPA=publicar_baseline`: llena la plantilla con `envsubst` y corre `gcloud batch jobs submit`.

- [ ] **Step 1:** Implement. **Step 2: Verificar:** `make entrenar ETAPA=publicar_baseline` sobre un catálogo sin `baseline_lgbm@v1` (por ejemplo, con `--version v1-batch`). Para que pase, el job de Batch termina `SUCCEEDED`, la versión aparece en `gs://<p>-modelos/catalogo/` y `cargar_modelo` la acepta.
- [ ] **Step 3: Commit** `"Fábrica en Cloud Batch spot con la misma imagen"`

---

### Task 7: Aceptación en la nube y guía de operación

**Files:**
- Create: `docs/OPERACION.md` (para el equipo: requisitos, `make chequear`, levantar, simular, mirar logs y tablero, reprocesar, reset, destruir, entrenar, qué hacer si falla un mes, la clase paso a paso)
- Modify: `README.md` (link a la guía), `HANDOFF.md` (Estado), `docs/adr/` (los ADR que haya que sumar o reemplazar por lo aprendido, por ejemplo la DLQ)

- [ ] **Step 1: Secuencia completa.** `make reset-nube && make simular-nube` (202001→202006). Para que pase:
  - los 6 meses quedan `ok`;
  - cada `total` es menor a 300 s (anotar el peor mes y el paso más lento);
  - el tablero muestra la ganancia real de 202001–202004.
- [ ] **Step 2: Idempotencia.** `make subir MES=202003` dos veces mientras corre la primera: hay un solo `ok` y las huellas de `output/churn_202003.csv` no cambian.
- [ ] **Step 3: Determinismo en la nube.** Correr `make reset-nube && make simular-nube` otra vez: las huellas de `output/` y `scores/` tienen que ser iguales a las del Step 1 (se comparan entre corridas de la nube, no contra la Mac).
- [ ] **Step 4: Bajar y levantar.** `make destruir`, `make levantar`, `make simular-nube`: termina igual que el Step 1, sin volver a publicar modelos a mano.
- [ ] **Step 5: Ensayo de la clase.** Un integrante que no sea el alumno sigue `docs/OPERACION.md` desde su laptop y procesa 202001 a 202003 sin ayuda. Se anota lo que no se entendió y se corrige la guía.
- [ ] **Step 6:** Estado en `HANDOFF.md` con los tiempos y el costo de la prueba (lo que muestra Billing).
- [ ] **Step 7: Commit** `"Aceptación en la nube y guía de operación del equipo"`
