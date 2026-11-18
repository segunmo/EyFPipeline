# CLAUDE.md — EyFPipeline

Pipeline compartido para el Experimento Colaborativo de DMEyF 2026 (UBA): el notebook baseline de la cátedra convertido en scripts que corren de punta a punta en Google Cloud.

**Antes de hacer nada, leé `HANDOFF.md`**: contexto, requisitos, pipeline propuesto, preguntas abiertas y estado. Actualizá su sección "Estado" al terminar cada tarea.

Idioma: español rioplatense; los términos técnicos quedan en inglés.

## Reglas cortas (el detalle está en HANDOFF.md §6)
- `docs/guia/` (la guía del alumno) manda sobre todo lo demás. `docs/baseline/` tiene el notebook original: no se edita.
- Determinismo: orden de filas fijo, `deterministic=True` + `force_row_wise=True` en LightGBM, la semilla pasada a todo el azar, versiones fijadas. Dos corridas tienen que dar las mismas huellas.
- Semillas solo desde la configuración de cada integrante (`configs/semillas/`), nunca escritas a mano en el código.
- Ceteris paribus: un experimento = una configuración que cambia un solo eje respecto del baseline.
- 201910 solo para la comparación final; 201911 y 201912 prohibidos. El código lo tiene que hacer cumplir.
- Repo público y compartido: nada de datos, modelos, credenciales, tokens, rutas absolutas ni nombres personales de proyecto o bucket en git.
- Código simple y comentado con el porqué: el alumno rinde un examen sin LLMs sobre cada decisión.
- `../EyF` es el repo personal del alumno: se lee como referencia, no se modifica. Este repo tiene que funcionar solo desde un clon.
- Commits chicos; no crear remotos ni hacer push sin pedido explícito.
