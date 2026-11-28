# Atajos del pipeline local. Todo corre con el .venv del repo y los almacenes de work/local
# (o los que digan las variables EYF_ENTRADA/EYF_DATOS/EYF_MODELOS/EYF_SALIDAS).
PY := .venv/bin/python

.PHONY: test test-todo sembrar publicar-baseline paridad simular reset reprocesar estado tablero

test:               ## tests rápidos (sin data/)
	$(PY) -m pytest -q -m "not datos"

test-todo:          ## todos los tests, incluidos los que leen data/ (~4 min)
	$(PY) -m pytest -q

sembrar:            ## historia 2019 + input/ simulados 202001–202006 (desde data/competencia_02_crudo.csv.gz)
	$(PY) -m pipeline.sembrar

publicar-baseline:  ## los 6 LightGBM del baseline al catálogo como baseline_lgbm@v1
	$(PY) -m fabrica.publicar_baseline

paridad:            ## la tubería nueva reproduce la ganancia del baseline en 201910
	$(PY) -m pipeline.verificar_paridad

simular:            ## procesa 202001 → 202006 de a uno
	$(PY) -m pipeline.operar simular

reset:              ## vuelve los datos a 2019 (pide confirmación)
	$(PY) -m pipeline.operar reset

reprocesar:         ## make reprocesar MES=202003
	$(PY) -m pipeline.operar reprocesar --mes $(MES)

estado:             ## estado de cada mes según el ledger
	$(PY) -m pipeline.operar estado

tablero:            ## abre el reporte local
	open work/local/salidas/reporte/index.html

include nube.mk
