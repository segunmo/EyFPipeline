# CLAUDE.md — EyFPipeline

Repo del equipo para DMEyF 2026 (UBA): el pipeline productivo de la Segunda Competencia (fábrica de modelos en Google Cloud + producción mensual en ≤15 min) y el Experimento Colaborativo (features de Random Forest sobre el LightGBM baseline).

**Antes de hacer nada, leé `HANDOFF.md`**: alcance, mapa del repo, datos, consignas, requisitos, arquitectura propuesta, preguntas abiertas y estado. Actualizá su sección "Estado" al terminar cada tarea.

**Tareas pendientes: `TASKS.md`** (backlog con contexto, pasos, criterios de aceptación y las decisiones que esperan al alumno). Al terminar una, actualizá su estado ahí y en HANDOFF.

**Decisiones de arquitectura: `docs/adr/`.** Antes de diseñar o cambiar el pipeline, leé los ADR vigentes (índice en `docs/adr/README.md`). Toda decisión técnica nueva que cambie cómo se construye u opera el pipeline se escribe como un ADR nuevo (Contexto, Decisión, Alternativas, Consecuencias) y se suma al índice. Los ADR no se reescriben: si una decisión cambia, el ADR nuevo reemplaza al viejo y el viejo pasa a `Reemplazado por NNNN`. Las decisiones las aprueba el alumno antes de que se marquen como `Aceptado`.

**Simulación de la arquitectura: `docs/simulacion/pipeline.html`.** Es parte de la documentación de la arquitectura y se mantiene al día como `docs/arquitectura.md`. En el mismo commit que cambia la infraestructura (Terraform), los pasos del job (`PASOS` en `pipeline/produccion.py`), un ADR (uno nuevo o un cambio de estado) o los tiempos medidos, se actualizan sus bloques JSON (`arquitectura` y `tiempos`, al principio del archivo). `tests/test_simulacion.py` la compara con Terraform, con `PASOS` y con el índice de ADR: si falla, se arregla la simulación, no el test. Los escenarios animados (el JS) se revisan a mano cuando cambia el flujo de un mes.

Idioma: español rioplatense; los términos técnicos quedan en inglés.

## Reglas cortas (el detalle está en HANDOFF.md §3 y §6)
- `docs/catedra/` son las consignas y no se editan. **Excepción, el baseline:** si el baseline del equipo (`docs/baseline/`) difiere de las notas de la cátedra, se mantiene el del equipo y la diferencia se anota en `docs/DESVIOS_BASELINE.md`. En el código va un comentario `# DESVÍO D<n>` en la línea que la implementa. `docs/equipo/` y `referencia/` son insumos del equipo: se leen, no se reescriben.
- Meses: estrategias y modelos solo con 201901–201912. Colaborativo: test en 201910, y 201911–12 no se usan. Desde 202001, el crudo solo sirve para simular `input/`; lo posterior a 202006 no se toca. El código lo tiene que hacer cumplir.
- Determinismo: orden de filas fijo (`ORDER BY foto_mes, numero_de_cliente`), `deterministic=True` + `force_row_wise=True` en LightGBM, la semilla pasada a todo el azar, versiones fijadas. Dos corridas en la misma plataforma tienen que dar las mismas huellas; la de referencia es linux/amd64, la de la imagen (ADR 0021).
- Semillas solo desde la configuración, nunca escritas a mano en el código (por ahora las del equipo: 12 y 1977…2007; pueden cambiar).
- Orden de trabajo: primero el colaborativo (A): la parte del alumno es la variante 1, RF hojas + regresión logística (HANDOFF §4.2). Después, el pipeline (B), con el calendario de las notas de la cátedra. El baseline a reproducir es `docs/baseline/modelo_baseline.ipynb` (HANDOFF §4.1).
- Las features se calculan con el mismo código en entrenamiento y en producción.
- Ceteris paribus: un experimento = una configuración que cambia un solo eje respecto del baseline.
- Repo público y compartido: nada de datos (`data/`, `input/`, `output/`), modelos, credenciales, tokens ni rutas absolutas en git. Única excepción: los modelos que Pedro ya había pusheado (los 9 `trial7_seed*.txt` de `experimentos/base/`, y los 9 `trial27_seed*.txt` y el `imputador.joblib` de `experimentos/bayesian_ridge/`; Q6 de `TASKS.md`, ADR 0022).
- Código simple y comentado con el porqué: hay un examen sin LLMs y todo el equipo tiene que poder operar el pipeline.
- `../EyF` es el repo personal del alumno: se lee como referencia, no se modifica. Este repo tiene que funcionar solo desde un clon.
- Commits chicos; no crear remotos ni hacer push sin pedido explícito.
