# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

# EyFPipeline

Repo del equipo para DMEyF 2026 (UBA): el pipeline productivo de la Segunda Competencia (fábrica de modelos en Google Cloud + producción mensual en hasta 15 min por mes, ADR 0018) y el Experimento Colaborativo (features de Random Forest sobre el LightGBM baseline).

**Antes de hacer nada, leé `HANDOFF.md`**: alcance, mapa del repo, datos, consignas, requisitos, arquitectura propuesta, preguntas abiertas y estado. Actualizá su sección "Estado" (§12) al terminar cada tarea.

**Tareas pendientes: `TASKS.md`** (backlog con contexto, pasos, criterios de aceptación y las decisiones que esperan al alumno). Al terminar una, actualizá su estado ahí y en HANDOFF.

**Decisiones de arquitectura: `docs/adr/`.** Antes de diseñar o cambiar el pipeline, leé los ADR vigentes (índice en `docs/adr/README.md`). Toda decisión técnica nueva que cambie cómo se construye u opera el pipeline se escribe como un ADR nuevo (Contexto, Decisión, Alternativas, Consecuencias) y se suma al índice. Los ADR no se reescriben: si una decisión cambia, el ADR nuevo reemplaza al viejo y el viejo pasa a `Reemplazado por NNNN`. Las decisiones las aprueba el alumno antes de que se marquen como `Aceptado`.

**Simulación de la arquitectura: `docs/simulacion/pipeline.html`.** Es parte de la documentación de la arquitectura y se mantiene al día como `docs/arquitectura.md`. En el mismo commit que cambia la infraestructura (Terraform), los pasos del job (`PASOS` en `pipeline/produccion.py`), un ADR (uno nuevo o un cambio de estado) o los tiempos medidos, se actualizan sus bloques JSON (`arquitectura` y `tiempos`, al principio del archivo). `tests/test_simulacion.py` la compara con Terraform, con `PASOS` y con el índice de ADR: si falla, se arregla la simulación, no el test. Los escenarios animados (el JS) se revisan a mano cuando cambia el flujo de un mes.

Idioma: español rioplatense; los términos técnicos quedan en inglés.

## Comandos

Setup: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`. El `Makefile` y los docstrings asumen un venv POSIX (`.venv/bin/python`); en Windows el intérprete es `.venv/Scripts/python`.

- `make test`: tests rápidos con el mundo sintético de `tests/conftest.py`, sin `data/` (`pytest -m "not datos"`, ~20 s).
- `make test-todo`: también los marcados `@pytest.mark.datos`, que leen `data/` real y se saltean si falta (~4 min).
- Un test: `.venv/bin/python -m pytest tests/test_produccion.py::<nombre> -q`.
- Pipeline local, en orden: `make sembrar` → `make publicar-base` → `make retroactivo` → `make simular`. Para operar: `make estado`, `make reprocesar MES=202003`, `make reset` (pide confirmación). La tabla con lo que hace cada uno y cuánto tarda está en `README.md`.
- Un mes a mano: `.venv/bin/python -m pipeline.produccion 202001` (lee `work/local/entrada/input/202001.csv`; si el ledger dice `ok`, no hace nada). `--evento` lo pasa solo el workflow de la nube: hace que la espera desde la subida cuente en el total.
- Nube: los targets están en `nube.mk` y la guía en `docs/OPERACION.md`. Casi todos crean, cambian o borran cosas en el proyecto de GCP: se corren solo con el OK del alumno.
- Experimentos: `.venv/bin/python -m experimentos.v1_rf_lr.{desarrollo,final,graficos_desarrollo,medir_costo}` y `-m experimentos.baseline.referencia`. `final --verificar` compara contra las huellas versionadas en `resultados/`.

## Arquitectura

- **`comun/`** es el código que comparten la fábrica, producción y los experimentos: `config.py` (rutas, columnas, ganancia y las **únicas** semillas del repo), `meses.py` (los `verificar_mes_*` que hacen cumplir las reglas de meses), `features.py` (el FE del equipo, `equipo-v2`, 1.514 columnas, el mismo en entrenamiento y en producción, ADR 0009 y 0019; usa toda la historia desde 201901), `clase.py`, `catalogo.py` (modelos versionados `nombre@vN` con manifiesto y sha256) y `almacen.py`.
- **Almacenes (ADR 0006, 0016):** todo el I/O del pipeline pasa por `Almacen`. Es una carpeta local o un `gs://`, y el backend se elige por el prefijo. Son cuatro (`entrada`, `datos`, `modelos`, `salidas`) y salen de `EYF_ENTRADA/EYF_DATOS/EYF_MODELOS/EYF_SALIDAS`, o de `work/local/*` si esas variables no están. DuckDB y LightGBM trabajan sobre copias en un temporal. Las escrituras son atómicas y `escribir_si_no_existe` es el candado del ledger. Los experimentos usan otras rutas: `config.DATA`/`config.WORK` (`EYF_DATA`/`EYF_WORK`).
- **El orquestador del mes** es `pipeline/produccion.py` (ADR 0007). Corre pasos explícitos y cronometrados: reclamar → validar_entrada → reparar → agregar_historia → reconstruir_clase → features → drift → puntuar → elegir → madurar → reporte → cerrar. El ledger (`pipeline/ledger.py`, ADR 0004) garantiza que cada mes se procese una sola vez: deja el mes `ok`, `fallido` (con el paso y el error) o `en_curso`. La historia queda en parquet particionado `historia/{tipo}/foto_mes=<m>/` (ADR 0002). La clase de un mes madura dos meses después (`madurar.py`) y recién ahí el reporte muestra la ganancia real.
- **Estrategias (ADR 0010, 0019):** cada una es un módulo en `pipeline/estrategias/` con `puntuar(features, artefactos, params) -> np.ndarray` más una regla de corte. `pipeline/produccion.yaml` elige cuáles corren y cuál es la `campeona`, que define `output/churn_<m>.csv`. Las demás solo se comparan en el reporte. Sumar una estrategia es escribir el módulo y sumarla al yaml. El presupuesto de tiempo también está en ese yaml (`tiempo`, ADR 0018).
- **Reporte (ADR 0014, 0027):** hay dos versiones hasta que el equipo elija una, armadas cada mes con los mismos datos. La actual (`reporte_actual.py` y `reporte_actual_metricas.py`, congelada) queda en `reporte/index.html`; la nueva, en `reporte/nueva/index.html`. En la nueva, `reporte_datos.py` lee lo guardado y calcula las tablas (tratamiento por estrategia, drift contra el ajuste, bootstrap), con lo caro guardado por mes en `metricas/reporte/`; si una falla, el mes no se frena. `reporte_metricas.py` tiene las reglas de lectura y sus umbrales (artefactos de drift, alertas, comparación), como funciones puras; `reporte.py` solo dibuja. Es un HTML autocontenido, sin JavaScript. Se explica en vivo en menos de 15 minutos: 4 secciones (resumen, resultados por estrategia, calidad de datos, tiempos) con una conclusión y lo mínimo a la vista; el detalle va plegado o en el anexo. Una regla nueva en `reparar.py` se explica también en `QUE_LLEGO`/`QUE_SE_HIZO`. 201911 y 201912 se puntúan aparte (`operar retroactivo`, ADR 0022) y figuran como `RETROACTIVO`: no se suman a la ganancia de producción.
- **`fabrica/`** entrena offline y publica al catálogo. Por ahora solo hay `publicar_base.py` (los 9 modelos de `experimentos/base/`).
- **`experimentos/`** es el colaborativo. Lo pesado va a `work/`, que no se versiona. En `resultados/` se versionan solo tablas agregadas y huellas, nunca filas de clientes.
- **Nube:** subir `input/<m>.csv` al bucket dispara Pub/Sub → Eventarc → Workflows → Cloud Run Job (ADR 0001, 0020). El Terraform está en `infra/terraform/` y los diagramas en `docs/arquitectura.md`.

## Reglas cortas (el detalle está en HANDOFF.md §3 y §6)
- `docs/catedra/` son las consignas y no se editan. **Excepción, el baseline:** si el baseline del equipo (`docs/baseline/`) difiere de las notas de la cátedra, se mantiene el del equipo y la diferencia se anota en `docs/DESVIOS_BASELINE.md`. En el código va un comentario `# DESVÍO D<n>` en la línea que la implementa. `docs/equipo/` y `referencia/` son insumos del equipo: se leen, no se reescriben.
- Meses: estrategias y modelos solo con 201901–201912. Colaborativo: test en 201910, y 201911–12 no se usan. Desde 202001, el crudo solo sirve para simular `input/`; lo posterior a 202006 no se toca. El código lo tiene que hacer cumplir (`comun/meses.py`).
- Determinismo: orden de filas fijo (`ORDER BY foto_mes, numero_de_cliente`), `deterministic=True` + `force_row_wise=True` en LightGBM, la semilla pasada a todo el azar, versiones fijadas. Dos corridas en la misma plataforma tienen que dar las mismas huellas; la de referencia es linux/amd64, la de la imagen (ADR 0021).
- Semillas solo desde `comun/config.py`, nunca escritas a mano en el código (por ahora las del equipo: 12 y 1977…2007; pueden cambiar).
- Orden de trabajo: primero el colaborativo (A): la parte del alumno es la variante 1, RF hojas + regresión logística (HANDOFF §4.2). Después, el pipeline (B), con el calendario de las notas de la cátedra. El baseline a reproducir es `docs/baseline/modelo_baseline.ipynb` (HANDOFF §4.1).
- Las features se calculan con el mismo código en entrenamiento y en producción.
- Ceteris paribus: un experimento = una configuración que cambia un solo eje respecto del baseline.
- Repo público y compartido: nada de datos (`data/`, `input/`, `output/`, `work/`), modelos, credenciales, tokens ni rutas absolutas en git. Única excepción: los modelos que Pedro ya había pusheado (los 9 `trial7_seed*.txt` de `experimentos/base/`, y los 9 `trial27_seed*.txt` y el `imputador.joblib` de `experimentos/bayesian_ridge/`; Q6 de `TASKS.md`, ADR 0023).
- Código simple y comentado con el porqué: hay un examen sin LLMs y todo el equipo tiene que poder operar el pipeline.
- `../EyF` es el repo personal del alumno: se lee como referencia, no se modifica. Este repo tiene que funcionar solo desde un clon.
- Commits chicos; no crear remotos ni hacer push sin pedido explícito.
