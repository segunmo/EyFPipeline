# Atajos del pipeline local. Todo corre con el .venv del repo y los almacenes de work/local
# (o los que digan las variables EYF_ENTRADA/EYF_DATOS/EYF_MODELOS/EYF_SALIDAS).
PY := .venv/bin/python

.PHONY: test test-todo sembrar publicar-base publicar-br entrenar-multiclase retroactivo simular reset reprocesar estado tablero

test:               ## tests rápidos (sin data/)
	$(PY) -m pytest -q -m "not datos"

test-todo:          ## todos los tests, incluidos los que leen data/ (~4 min)
	$(PY) -m pytest -q

sembrar:            ## historia 2019 + input/ simulados 202001–202006 (desde data/competencia_02_crudo.csv.gz)
	$(PY) -m pipeline.sembrar

publicar-base:      ## los 9 LightGBM de experimentos/base/ al catálogo como base_lgbm@v1 (ADR 0019)
	$(PY) -m fabrica.publicar_base

entrenar-multiclase: ## entrena los 9 LightGBM multiclase y los publica como mc_lgbm@v2 (ADR 0026 y 0028; <1 h, ~32 GB de RAM)
	$(PY) -m fabrica.entrenar_multiclase

publicar-br:        ## los 9 LightGBM + el imputador de experimentos/bayesian_ridge/ como br_lgbm@v1 (ADR 0023)
	$(PY) -m fabrica.publicar_base --modelo br

retroactivo:        ## puntúa 201911 y 201912 para el reporte (una vez, antes de simular; ADR 0022)
	$(PY) -m pipeline.operar retroactivo

simular:            ## procesa 202001 → 202006 de a uno
	$(PY) -m pipeline.operar simular

reset:              ## vuelve los datos a 2019 (pide confirmación)
	$(PY) -m pipeline.operar reset

reprocesar:         ## make reprocesar MES=202003
	$(PY) -m pipeline.operar reprocesar --mes $(MES)

estado:             ## estado de cada mes según el ledger
	$(PY) -m pipeline.operar estado

tablero:            ## abre las dos versiones del reporte local
	open work/local/salidas/reporte/index.html work/local/salidas/reporte/nueva/index.html

include nube.mk
