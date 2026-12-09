# --- Nube (parte 2): lo incluye el Makefile ----------------------------------------
# Los nombres salen de `terraform output`, nunca escritos a mano. Requisitos: gcloud, terraform,
# `gcloud auth login` y `gcloud auth application-default login` (make chequear lo verifica).
# OJO: levantar, destruir, imagen, sembrar-nube, publicar-base-nube, publicar-br-nube, retroactivo-nube, subir, simular-nube,
# reset-nube, reprocesar-nube y entrenar CREAN, CAMBIAN o BORRAN cosas en el proyecto.
# Solo leen: chequear, tf-init, plan, estado-nube, tablero-nube, logs, comparacion-nube.
TF_BOOT := terraform -chdir=infra/terraform/bootstrap
TF := terraform -chdir=infra/terraform/main
out = $(shell $(TF) output -raw $(1))
NUBE = EYF_ENTRADA=gs://$(call out,bucket_entrada) EYF_DATOS=gs://$(call out,bucket_datos) \
	   EYF_MODELOS=gs://$(call out,bucket_modelos) EYF_SALIDAS=gs://$(call out,bucket_salidas)
MAQUINA ?= e2-standard-8

.PHONY: chequear tf-init plan levantar destruir imagen imagen-build sembrar-nube \
	    publicar-base-nube publicar-br-nube retroactivo-nube subir simular-nube reset-nube reprocesar-nube estado-nube \
	    tablero-nube logs entrenar comparacion-nube

chequear:           ## verifica herramientas y credenciales, y dice qué falta
	@command -v gcloud >/dev/null || (echo "falta gcloud: https://cloud.google.com/sdk/docs/install" && exit 1)
	@command -v terraform >/dev/null || (echo "falta terraform: brew install hashicorp/tap/terraform" && exit 1)
	@gcloud auth print-access-token >/dev/null 2>&1 || (echo "corré: gcloud auth login" && exit 1)
	@gcloud auth application-default print-access-token >/dev/null 2>&1 || (echo "corré: gcloud auth application-default login" && exit 1)
	@test -f infra/terraform/main/terraform.tfvars || (echo "falta infra/terraform/main/terraform.tfvars (copiar del .example)" && exit 1)
	@echo "ok: gcloud, terraform, credenciales y tfvars"

tf-init: chequear   ## init de los dos estados (no crea recursos; main necesita el bootstrap aplicado)
	$(TF_BOOT) init
	$(TF) init -backend-config=bucket=$$($(TF_BOOT) output -raw bucket_tfstate)

plan: chequear      ## muestra qué cambiaría en la nube, sin cambiar nada
	$(TF_BOOT) plan
	$(TF) plan

levantar: chequear  ## CREA todo: bootstrap, registry, imagen, resto, siembra y modelos
	$(TF_BOOT) apply
	$(TF) init -backend-config=bucket=$$($(TF_BOOT) output -raw bucket_tfstate)
	$(TF) apply -target=google_artifact_registry_repository.pipeline
	$(MAKE) imagen-build
	$(TF) apply
	$(MAKE) sembrar-nube publicar-base-nube publicar-br-nube

imagen-build:       ## construye y publica la imagen con Cloud Build (linux/amd64, ADR 0015)
	gcloud builds submit --region $(call out,region) --config cloudbuild.yaml \
	  --substitutions=_IMAGEN=$(call out,imagen),_SA_BUILD=$(call out,sa_build) .

imagen: imagen-build  ## imagen nueva + el job pasa a usarla (Cloud Run fija la imagen al desplegar)
	gcloud run jobs update $(call out,job) --region $(call out,region) --image $(call out,imagen)

destruir: chequear  ## BORRA todo menos el bucket de modelos y el tfstate
	$(TF) destroy $$($(TF) state list | grep -v '^google_storage_bucket.modelos$$' | grep -v '^data\.' | sed 's/^/-target=/')
	@echo "quedan: el bucket de modelos y el tfstate"

sembrar-nube:       ## historia 2019 al bucket de datos (desde data/ local)
	$(NUBE) $(PY) -m pipeline.sembrar

publicar-base-nube: ## los 9 LightGBM de experimentos/base/ al catálogo del bucket de modelos
	$(NUBE) $(PY) -m fabrica.publicar_base

publicar-br-nube:   ## los 9 LightGBM + el imputador de experimentos/bayesian_ridge/ al bucket de modelos
	$(NUBE) $(PY) -m fabrica.publicar_base --modelo br

retroactivo-nube:   ## puntúa 201911 y 201912 para el reporte, en el job de Cloud Run (ADR 0022, 0024)
	gcloud run jobs execute $(call out,job) --region $(call out,region) --args=pipeline.operar,retroactivo --wait

subir:              ## make subir MES=202007 [ARCHIVO=ruta.csv]: dispara el pipeline
	gcloud storage cp $(or $(ARCHIVO),work/simulacion/input/$(MES).csv) gs://$(call out,bucket_entrada)/input/$(MES).csv

simular-nube:       ## sube 202001..202006 de a uno y espera el ok de cada uno
	$(NUBE) $(PY) -m pipeline.operar simular

reset-nube:         ## vuelve los buckets a 2019 (pide confirmación)
	$(NUBE) $(PY) -m pipeline.operar reset

reprocesar-nube:    ## make reprocesar-nube MES=202003
	$(NUBE) EYF_JOB=$(call out,job) EYF_REGION=$(call out,region) $(PY) -m pipeline.operar reprocesar --mes $(MES)

estado-nube:        ## estado de cada mes según el ledger del bucket
	$(NUBE) $(PY) -m pipeline.operar estado

tablero-nube:       ## baja las dos versiones del reporte y las abre
	mkdir -p work/tablero && gcloud storage cp -r "gs://$(call out,bucket_salidas)/reporte/*" work/tablero/ && open work/tablero/index.html work/tablero/nueva/index.html

logs:               ## make logs MES=202003: las líneas del job para ese mes
	gcloud logging read 'resource.type="cloud_run_job" AND textPayload:"[$(MES)]"' --limit 200 --format 'value(textPayload)' --order asc

comparacion-nube:   ## imprime el resumen de la etapa comparar_2019 (solo lee)
	$(NUBE) $(PY) -m fabrica.comparar_2019 --ver

entrenar:           ## make entrenar ETAPA=<etapa> [MAQUINA=e2-standard-8]: Batch en spot
	IMAGEN=$(call out,imagen) ETAPA=$(ETAPA) MAQUINA=$(MAQUINA) SA_FABRICA=$(call out,sa_fabrica) \
	BUCKET_ENTRADA=$(call out,bucket_entrada) BUCKET_DATOS=$(call out,bucket_datos) \
	BUCKET_MODELOS=$(call out,bucket_modelos) BUCKET_SALIDAS=$(call out,bucket_salidas) \
	envsubst < infra/batch/entrenar.json.tpl > infra/batch/entrenar.json
	gcloud batch jobs submit entrenar-$$(date +%Y%m%d-%H%M%S) --location $(call out,region) --config infra/batch/entrenar.json
