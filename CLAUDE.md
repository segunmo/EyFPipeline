# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

# EyFPipeline

Repo del equipo para DMEyF 2026 (UBA): el pipeline productivo de la Segunda Competencia (fábrica de modelos en Google Cloud + producción mensual en menos de 5 min por mes, ADR 0005) y el Experimento Colaborativo (features de Random Forest sobre el LightGBM baseline).

**Antes de hacer nada, leé `HANDOFF.md`**: alcance, mapa del repo, datos, consignas, requisitos, arquitectura propuesta, preguntas abiertas y estado. Actualizá su sección "Estado" (§12) al terminar cada tarea.

**Decisiones de arquitectura: `docs/adr/`.** Antes de diseñar o cambiar el pipeline, leé los ADR vigentes (índice en `docs/adr/README.md`). Toda decisión técnica nueva que cambie cómo se construye u opera el pipeline se escribe como un ADR nuevo (Contexto, Decisión, Alternativas, Consecuencias) y se suma al índice. Los ADR no se reescriben: si una decisión cambia, el ADR nuevo reemplaza al viejo y el viejo pasa a `Reemplazado por NNNN`. Las decisiones las aprueba el alumno antes de que se marquen como `Aceptado`.

Idioma: español rioplatense; los términos técnicos quedan en inglés.

## Comandos

Setup: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`. El `Makefile` y los docstrings asumen un venv POSIX (`.venv/bin/python`); en Windows el intérprete es `.venv/Scripts/python`.

- `make test`: tests rápidos con el mundo sintético de `tests/conftest.py`, sin `data/` (`pytest -m "not datos"`, ~20 s).
- `make test-todo`: también los marcados `@pytest.mark.datos`, que leen `data/` real y se saltean si falta (~4 min).
- Un test: `.venv/bin/python -m pytest tests/test_produccion.py::<nombre> -q`.
- Pipeline local, en orden: `make sembrar` → `make publicar-baseline` → `make paridad` → `make simular`. Para operar: `make estado`, `make reprocesar MES=202003`, `make reset` (pide confirmación). La tabla con lo que hace cada uno y cuánto tarda está en `README.md`.
- Un mes a mano: `.venv/bin/python -m pipeline.produccion 202001` (lee `work/local/entrada/input/202001.csv`; si el ledger dice `ok`, no hace nada).
- Experimentos: `.venv/bin/python -m experimentos.v1_rf_lr.{desarrollo,final,graficos_desarrollo,medir_costo}` y `-m experimentos.baseline.referencia`. `final --verificar` compara contra las huellas versionadas en `resultados/`.

## Arquitectura

- **`comun/`** es el código que comparten la fábrica, producción y los experimentos: `config.py` (rutas, columnas, ganancia y las **únicas** semillas del repo), `meses.py` (los `verificar_mes_*` que hacen cumplir las reglas de meses), `features.py` (el FE del equipo, el mismo en entrenamiento y en producción, ADR 0009), `clase.py`, `catalogo.py` (modelos versionados `nombre@vN` con manifiesto y sha256) y `almacen.py`.
- **Almacenes (ADR 0006, 0016):** todo el I/O del pipeline pasa por `Almacen`. Es una carpeta local o un `gs://`, y el backend se elige por el prefijo. Son cuatro (`entrada`, `datos`, `modelos`, `salidas`) y salen de `EYF_ENTRADA/EYF_DATOS/EYF_MODELOS/EYF_SALIDAS`, o de `work/local/*` si esas variables no están. DuckDB y LightGBM trabajan sobre copias en un temporal. Las escrituras son atómicas y `escribir_si_no_existe` es el candado del ledger. Los experimentos usan otras rutas: `config.DATA`/`config.WORK` (`EYF_DATA`/`EYF_WORK`).
- **El orquestador del mes** es `pipeline/produccion.py` (ADR 0007). Corre pasos explícitos y cronometrados: reclamar → validar_entrada → reparar → agregar_historia → reconstruir_clase → features → drift → puntuar → elegir → madurar → reporte → cerrar. El ledger (`pipeline/ledger.py`, ADR 0004) garantiza que cada mes se procese una sola vez: deja el mes `ok`, `fallido` (con el paso y el error) o `en_curso`. La historia queda en parquet particionado `historia/{tipo}/foto_mes=<m>/` (ADR 0002). La clase de un mes madura dos meses después (`madurar.py`) y recién ahí el reporte muestra la ganancia real.
- **Estrategias (ADR 0010, 0011):** cada una es un módulo en `pipeline/estrategias/` con `puntuar(features, artefactos, params) -> np.ndarray` más una regla de corte. `pipeline/produccion.yaml` elige cuáles corren y cuál es la `campeona`, que define `output/churn_<m>.csv`. Las demás solo se comparan en el reporte (`reporte.py`, HTML estático, ADR 0014). Sumar una estrategia es escribir el módulo y sumarla al yaml.
- **`fabrica/`** entrena offline y publica al catálogo. Por ahora solo hay `publicar_baseline.py`.
- **`experimentos/`** es el colaborativo. Lo pesado va a `work/`, que no se versiona. En `resultados/` se versionan solo tablas agregadas y huellas, nunca filas de clientes.
- La nube (Terraform, Pub/Sub/Eventarc, Cloud Run/Build: ADR 0001, 0003, 0012, 0013, 0015) es la parte 2 y sigue pendiente. Los planes están en `docs/superpowers/plans/`.

## Reglas cortas (el detalle está en HANDOFF.md §3 y §6)
- `docs/catedra/` son las consignas y no se editan. **Excepción, el baseline:** si el baseline del equipo (`docs/baseline/`) difiere de las notas de la cátedra, se mantiene el del equipo y la diferencia se anota en `docs/DESVIOS_BASELINE.md`. En el código va un comentario `# DESVÍO D<n>` en la línea que la implementa. `docs/equipo/` y `referencia/` son insumos del equipo: se leen, no se reescriben.
- Meses: estrategias y modelos solo con 201901–201912. Colaborativo: test en 201910, y 201911–12 no se usan. Desde 202001, el crudo solo sirve para simular `input/`; lo posterior a 202006 no se toca. El código lo tiene que hacer cumplir (`comun/meses.py`).
- Determinismo: orden de filas fijo (`ORDER BY foto_mes, numero_de_cliente`), `deterministic=True` + `force_row_wise=True` en LightGBM, la semilla pasada a todo el azar, versiones fijadas. Dos corridas tienen que dar las mismas huellas.
- Semillas solo desde `comun/config.py`, nunca escritas a mano en el código (por ahora las del equipo: 12 y 1977…2007; pueden cambiar).
- Orden de trabajo: primero el colaborativo (A): la parte del alumno es la variante 1, RF hojas + regresión logística (HANDOFF §4.2). Después, el pipeline (B), con el calendario de las notas de la cátedra. El baseline a reproducir es `docs/baseline/modelo_baseline.ipynb` (HANDOFF §4.1).
- Las features se calculan con el mismo código en entrenamiento y en producción.
- Ceteris paribus: un experimento = una configuración que cambia un solo eje respecto del baseline.
- Repo público y compartido: nada de datos (`data/`, `input/`, `output/`, `work/`), modelos, credenciales, tokens ni rutas absolutas en git.
- Código simple y comentado con el porqué: hay un examen sin LLMs y todo el equipo tiene que poder operar el pipeline.
- `../EyF` es el repo personal del alumno: se lee como referencia, no se modifica. Este repo tiene que funcionar solo desde un clon.
- Commits chicos; no crear remotos ni hacer push sin pedido explícito.
