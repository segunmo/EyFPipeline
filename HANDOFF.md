# HANDOFF — EyFPipeline (Experimento Colaborativo, DMEyF 2026)

Documento de traspaso para el agente que trabaje en este repo. Escrito el 2026-11-18 desde el repo hermano `../EyF` (el espacio de trabajo personal del alumno en la materia). Ese repo es de **solo lectura** para vos: consultalo, no lo modifiques salvo pedido explícito.

Idioma: español rioplatense; los términos técnicos quedan en inglés.

---

## 1. Qué es esto y para qué

Repo **compartido con compañeros** para el *Experimento Colaborativo* (20% de la nota de la materia Data Mining en Economía y Finanzas, UBA). Tiene que pasar de un **notebook baseline** a un **pipeline de scripts** que corra de punta a punta en **Google Cloud**.

Objetivo de este repo, en orden:
1. Convertir el notebook baseline de la cátedra en scripts ejecutables, modulares y configurables (sin cambiar los resultados).
2. Armar el pipeline completo para Google Cloud: datos en un bucket, corrida en una VM, resultados de vuelta al bucket, todo reanudable y reproducible.
3. Dejarlo listo para que cada integrante corra **experimentos ceteris paribus** sobre el baseline (un archivo de configuración por experimento, cambiando un solo eje).

## 2. Insumos que el alumno va a agregar (todavía NO están)

| Insumo | Dónde va | Estado |
|---|---|---|
| Guía de la tarea (documento del alumno) | `docs/guia/` | pendiente |
| Notebook baseline de la cátedra | `docs/baseline/` (original, sin tocar) | pendiente |

**La guía manda.** Si algo de este handoff contradice la guía, gana la guía; anotá la diferencia en la sección 9 de este archivo. Si los insumos no están cuando arranques, frená y pedíselos al alumno: no inventes el baseline.

## 3. El problema (resumen; detalle en `../EyF/CLAUDE.md`)

- Dataset cliente-mes de un banco argentino (`numero_de_cliente`, `foto_mes`), titulares de Paquete Premium. Se predice la baja (churn).
- `clase_ternaria`: `CONTINUA`, `BAJA+1` (no está en t+1), `BAJA+2` (está en t+1 pero no en t+2; es el positivo de negocio). Se construye con window functions `lead()` (ver `../EyF/clases/z101_target_sql.ipynb` y `../EyF/competencia/preparar_datos.py`). Los 2 últimos meses quedan sin clase.
- Ganancia: estimular a un BAJA+2 = **+1.072.500**; a cualquier otro = **−27.500**. Umbral de equilibrio 0.025. Implementación de referencia: `../EyF/competencia/src/ganancia.py`.
- La ganancia es **ruidosa**: se comparan distribuciones sobre varias semillas, nunca un número suelto.

## 4. El baseline (lo que se sabe antes de ver el notebook)

Según lo que comunicó la cátedra (nov-2026) y lo que replicó un compañero (`../EyF/research/Baseline y features RF.html`). **Verificar todo contra el notebook**:

| Etapa | Baseline |
|---|---|
| Datos | Solo meses de 2019. El target se calcula **después** de recortar a 2019 (201911 queda solo con BAJA+1, 201912 sin clase). |
| Features | 152 variables originales + lag 1, lag 2, delta 1 y delta 2 de cada una (≈760 columnas). |
| Train | 201903–201906 completos, **sin undersampling**. Positivo = BAJA+1 ∪ BAJA+2. |
| Validación | 201908. El **AUC de BAJA+2** ordena los trials de Optuna y hace early stopping. |
| Hiperparámetros | Optuna (BO) sobre `num_leaves`, `learning_rate`, `min_data_in_leaf`, `feature_fraction`, `bagging_fraction`; `bagging_freq = 1`. |
| Test | **201910**, medido por ganancia. Solo para la comparación final, nunca para elegir nada. |
| Prohibido | 201911 y 201912 (no usarlos para nada). |

Números de referencia del compañero (para chequear que la conversión reproduce): 100 trials ≈ 2 h 20 min; mejor trial AUC 0.9147 en 201908; 201910 = **282.78M** con 5.450 envíos; con 5 semillas el desvío es ≈0.89M. Esos números dependen de sus semillas, así que con otras semillas solo deberían quedar cerca.

Ojo: el libro (`../EyF/docs/DMEyF_2026.md` §8.11) habla de un "workflow-inicial" que entrena con **18 meses**. Eso no coincide con el baseline 2019 de arriba. Preguntale al alumno cuál vale (ver §9).

## 5. El tema del alumno dentro del colaborativo

Usar variables derivadas de un **Random Forest** como features de LightGBM (score, dispersión entre árboles, hojas, proximidades, perfiles de hojas, lags del score). Se inspira en el paper de Facebook 2014 (GBDT → LR); la lectura del alumno está en `docs/referencias/06_paper_facebook_ctr_2014.md`. La regresión logística queda descartada.

Lo que ya se sabe:
- El tutor advirtió que esto es un ensamble de segundo orden: hay que mostrar qué aporta el RF que **no** aporte una iteración más de LightGBM.
- En la Primera Competencia (`../EyF/competencia/experimentos/037*`), usar las hojas de RF como features **perdió** −46M (como categóricas) y −12M (como numéricas).
- Un compañero ya corrió x001 (prob. del RF, +3.1M), x002 (+ dispersión, +2.9M) y x003 (control sin target, +3.4M): el **control empata**, así que no hay efecto atribuible al RF. Lección de diseño: siempre incluir controles (embedding sin target, blend y stacking con un LGBM-OOF) y OOF agrupado por cliente para evitar leakage.

**Esto no es lo primero que hay que hacer.** Primero va el pipeline (secciones 6 y 7). El pipeline tiene que permitir enchufar "features extra" como una etapa configurable, pero no implementes los experimentos RF hasta que el alumno lo pida.

## 6. Requisitos no negociables

1. **Reproducible y determinista.** Mismas semillas + mismo entorno = mismo resultado, bit a bit. Lo que aprendimos en `../EyF` (ver `../EyF/competencia/REPRODUCIR.md` §0 y la regla 8 de `../EyF/CLAUDE.md`):
   - Orden de filas fijo al cargar (`ORDER BY foto_mes, numero_de_cliente`). El orden por defecto de DuckDB cambia entre corridas, y cualquier sorteo por posición (sampling, folds) se rompe.
   - LightGBM con `deterministic=True` y `force_row_wise=True` (ver `PARAMS_BASE` en `../EyF/competencia/src/validacion.py`).
   - La semilla se pasa a **todo** el azar (LightGBM, Optuna sampler, RF, particiones, sampling).
   - Versiones fijadas (`requirements-lock.txt`) y un script corto que verifique el determinismo (modelo: `../EyF/competencia/verificar_determinismo.py`).
   - Guardar modelos y predicciones con huella SHA-256 en un manifiesto versionado (modelo: `../EyF/competencia/src/modelos.py`).
2. **Semillas por integrante, nunca escritas a mano en el código.** Como el repo es compartido, cada integrante usa las suyas: van en la configuración (por ejemplo `configs/semillas/<alias>.yaml`) como lista explícita. Las del alumno están en `../EyF/competencia/src/config.py` (`SEMILLAS`). Nunca generarlas al vuelo ni usar las de ejemplo de la cátedra.
3. **Ceteris paribus.** Un experimento = un archivo de configuración que hereda del baseline y cambia **un solo eje**. El resto de las etapas queda idéntico.
4. **El repo va a ser público.** Nunca commitear datos, modelos, credenciales de GCP (JSON de service account), tokens de GitHub ni el `.env`. Nada de rutas absolutas ni nombres de proyecto, bucket o usuario hardcodeados: todo eso va en configuración local o en variables de entorno.
5. **Código simple y explicado.** El alumno rinde un examen oral o escrito, sin LLMs, donde le preguntan por cada línea y cada decisión. Nada de cajas negras ni abstracciones de más: funciones cortas, comentarios con el *porqué*, y cada decisión documentada.
6. **Fidelidad al notebook.** La primera versión de los scripts tiene que reproducir el notebook (mismos datos, features, splits y métrica). Las mejoras van después, cada una como un cambio separado y documentado.
7. **Integridad de los meses.** 201910 solo para la comparación final; 201911 y 201912 nunca. Que el código lo haga cumplir (falla si se configura algo prohibido), no solo la documentación.

## 7. Pipeline propuesto (confirmar contra la guía)

Etapas como scripts independientes e **idempotentes**: cada una lee la salida de la anterior, escribe la suya, y si su salida ya existe (con la misma configuración) no la rehace. Así una VM que se cae, o una spot VM que se interrumpe, retoma donde quedó.

| # | Etapa | Entrada → salida |
|---|---|---|
| 0 | Entorno | VM con Python, dependencias fijadas, repo clonado |
| 1 | Datos | dataset crudo (bucket) → parquet con `clase_ternaria`, recortado a los meses del baseline |
| 2 | Features | parquet → parquet con lags/deltas (+ futuras "features extra") |
| 3 | Optimización (BO) | train/valid → base Optuna (SQLite, en el bucket para poder reanudar) + mejores hiperparámetros |
| 4 | Entrenamiento final | mejores hiperparámetros × N semillas → modelos + predicciones + manifiesto de huellas |
| 5 | Evaluación | predicciones de 201910 → ganancia por semilla, curva de ganancia vs envíos, AUC |
| 6 | Reporte | resultados → tabla comparativa contra el baseline (Δ pareado por semilla) |

Un solo punto de entrada, por ejemplo `python -m pipeline.main --config configs/exp/b000_baseline.yaml [--desde etapa]`.

Google Cloud (propuesta, la guía de la cátedra o del alumno puede fijar otra cosa):
- **Bucket de GCS** para el dataset y todas las salidas; la VM es descartable.
- **Compute Engine**: una VM grande (en `../EyF`, LightGBM con ~1M filas × 850 columnas usaba ~30–90 min por modelo en una laptop). Evaluar spot VMs: más baratas, pero se interrumpen, y por eso las etapas tienen que ser reanudables.
- Script de arranque/instalación versionado (`gcp/`), corrida en `tmux` o `nohup` con logs al bucket, y **apagado automático** de la VM al terminar o al fallar, para no gastar créditos.
- Credenciales: la cuenta de servicio de la VM o `gcloud auth` del usuario. **Nunca** un JSON de clave dentro del repo.
- Probar todo primero en local con un modo chico (`--muestra`: pocos clientes, 2–3 trials) antes de gastar horas de VM.

## 8. Lecciones de `../EyF` que aplican

- Medir cuánto tarda **un** modelo antes de comprometerse a horas de cómputo: en la Primera Competencia las estimaciones de tiempo se erraron hasta por 2×.
- Fijar las reglas de decisión antes de ver los resultados.
- Registrar también lo que no funcionó (la cátedra lo valora).
- Con varios meses disponibles, conviene validar en más de un mes (el compañero midió todo en un solo mes, 201910, y su conclusión quedó débil por eso). Esto es para los experimentos; el baseline se respeta tal cual.

## 9. Preguntas abiertas para el alumno

1. ¿Dónde está el notebook baseline y la guía? (van en `docs/baseline/` y `docs/guia/`)
2. ¿Baseline 2019 (201903–06) o el "workflow-inicial" de 18 meses del libro?
3. Proyecto de GCP, región, tipo de VM y presupuesto de créditos. ¿Cada integrante usa su propio proyecto?
4. ¿De dónde se baja el dataset de la Última Competencia (URL o bucket de la cátedra) y cómo se llama el archivo?
5. ¿Quiénes son los compañeros del repo y qué alias usa cada uno (para los archivos de semillas)?
6. El compañero tiene un pipeline propio (`competencia_2`, ver los comandos al final de `../EyF/research/Baseline y features RF.html`). ¿Se reutiliza o se arranca de cero? Si se reutiliza, conseguir acceso a ese repo.
7. ¿Remoto en GitHub? (crear el repo público y hacer push es una acción del alumno; no lo hagas sin que te lo pida)

## 10. Mapa de referencias en `../EyF`

| Archivo | Para qué |
|---|---|
| `../EyF/CLAUDE.md` | contexto completo de la materia, reglas de integridad y forma de trabajo |
| `../EyF/docs/DMEyF_2026.md` | libro de la materia; cap. 8 = Experimentos Colaborativos (Grupos A/B, ceteris paribus, plantilla de slides) |
| `../EyF/research/Baseline y features RF.html` | informe de un compañero: baseline b000/b001 y x001–x003 |
| `../EyF/research/06_paper_facebook_ctr_2014.md` | lectura del paper de Facebook (copiada en `docs/referencias/`) |
| `../EyF/competencia/REPRODUCIR.md` | cómo se logró la reproducibilidad determinista y qué falló antes |
| `../EyF/competencia/preparar_datos.py` | descarga del dataset y construcción de `clase_ternaria` |
| `../EyF/competencia/src/` | `ganancia.py`, `historia.py` (lags con orden fijo), `validacion.py` (`PARAMS_BASE`), `modelos.py` (guardado + huellas), `config.py` (semillas) |
| `../EyF/competencia/verificar_determinismo.py` | modelo de chequeo rápido de determinismo |
| `../EyF/competencia/experimentos/037*` | antecedente de RF como features (perdió) |
| `../EyF/clases/z401_Fuego_contra_fuego.ipynb`, `z501_cluster_rf.py` | Random Forest de la cátedra |

Podés copiar y adaptar código de `../EyF/competencia/src/`, pero este repo tiene que funcionar solo, desde un clon y sin `../EyF`.

## 11. Cómo saber que está terminado (primera entrega)

- [ ] `docs/baseline/` y `docs/guia/` con los insumos originales.
- [ ] Scripts que reproducen el notebook: con las mismas semillas que el notebook, se obtiene la misma métrica (o una diferencia explicada).
- [ ] Dos corridas independientes dan las mismas huellas.
- [ ] Modo chico (`--muestra`) que corre en local en minutos.
- [ ] Corrida completa en GCP: VM levantada por script, datos y salidas en el bucket, reanudable y con apagado automático.
- [ ] `README.md` con cómo correrlo (local y GCP) para los compañeros, y `REPRODUCIR.md` con la receta.
- [ ] Nada sensible en git (`git log -p | grep -i -E "key|token|secret"` limpio).

## 12. Estado

| Fecha | Qué |
|---|---|
| 2026-11-18 | Repo creado con este handoff, `CLAUDE.md`, `README.md`, `.gitignore` y la lectura del paper. Sin código. Faltan los insumos de §2. |
