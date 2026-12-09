# TASKS — tareas pendientes del pipeline

Backlog para los agentes (o integrantes) que siguen. Cada tarea se puede tomar sola: dice qué hay que hacer, qué ya se sabe, qué tiene que decidir el alumno y cuándo está terminada.

**Cómo usarlo**
1. Antes de tomar una tarea: `CLAUDE.md`, `HANDOFF.md` y los ADR vigentes (`docs/adr/README.md`).
2. Marcá la tarea `en curso` en la tabla de abajo, con la fecha.
3. Si la tarea cambia cómo se construye u opera el pipeline, la decisión va en un ADR nuevo (`Propuesto`) y la aprueba el alumno antes de implementarla.
4. Al terminar: la tarea pasa a `hecha`, se agrega una fila en la §12 "Estado" del `HANDOFF.md` y se anota lo aprendido en la tarea misma (sección "Notas al cerrar").
5. Si la tarea cambió la arquitectura (Terraform, pasos del job, ADR) o midió tiempos nuevos, se actualiza la simulación `docs/simulacion/pipeline.html` en el mismo commit (HANDOFF §6.9). `tests/test_simulacion.py` tiene que quedar en verde.

Escrito el 2026-12-05 sobre `main` en `2ea411c` (pipeline local + nube levantada, todavía con el baseline v1).

## Tablero

| # | Tarea | Depende de | Estado |
|---|---|---|---|
| T1 | Simulación animada de la arquitectura (HTML) | — (se actualiza al cerrar T3) | hecha (2026-12-05) |
| T2 | Pasar producción al baseline nuevo del equipo (`experimentos/base/`) | — | hecha (2026-12-05, ADR 0019); pasos 7–8 diferidos |
| T3 | Capacidad de cómputo: ¿alcanza un Cloud Run Job de 8 vCPU? | mediciones de T2 | hecha (2026-12-05, ADR 0020 y 0021) |
| T4 | Presupuesto de tiempo: 15 min por mes (ADR que reemplaza al 0005) y docs de ejecución | T4a: nada; T4b: T3 | hecha (T4a 2026-12-05, ADR 0018; T4b 2026-12-06) |
| T5 | Reentreno dentro de la ventana de 15 min, con la receta fijada en 2019 | T2, T3, T4a | pendiente (después de T6) |
| T6 | Bayesian Ridge de Pedro como estrategia retadora (ADR 0023) y comparación con el base en 2019 | T2, T3 | hecha (2026-12-07, ADR 0025): BR empata con el base; `base_9s` campeona, cortes fijados; desplegado en la nube |
| T7 | Ideas de la estrategia ganadora de la primera competencia (Emmanuel Valdez), de a un eje por vez. Experimento A: FE con tratamiento de drift | T6 | en curso (2026-12-07): A no se adopta (gana 201910, pierde 201909); B adoptada como alternativa `mc_9s` (ADR 0026), corrida en la nube (202005 tardó 12:50; `br_9s` se queda); siguiente candidato: promedio base + multiclase |
| T8 | Búsqueda de hiperparámetros (Optuna) para la multiclase, en Cloud Batch | T7 (pieza B) | hecha (2026-12-08): empata con la multiclase de hoy y puntúa en la mitad de tiempo; `mc_9s` pasa a `mc_lgbm@v2` (ADR 0028); medido en la nube el 2026-12-09: `puntuar` 128–227 s (antes 224–317) |
| T9 | Probar el modelo "target" de Pedro Bosch (`experimentos/target/`) contra el base en 2019 | T8 (`comparar_2019`) | pendiente (pedido por el alumno el 2026-12-08) |
| T10 | Probar entradas problemáticas en la nube: mes salteado, archivo corrupto, mes con columnas de menos | — | pendiente (pedido por el alumno el 2026-12-08) |

Orden sugerido: **T4a** (es una decisión corta y cambia los criterios de T2 y T3) y **T1** en paralelo → **T2** → **T3** → **T5** → **T4b** y la actualización final de T1.

## Decisiones que necesitan al alumno (juntas acá para no perderlas)

| # | Pregunta | Tarea |
|---|---|---|
| Q1 | **Decidido (2026-12-05):** cada mes usa de verdad ≥ 10 min de los 15. Si la inferencia ya los ocupa, bien. Si sobra tiempo, se usa para reentrenar (T5); Optuna no entra en la ventana. Nada de esperas de relleno. | T4, T5 |
| Q2 | **Decidido (2026-12-05):** los modelos de Pedro (`trial7_seed*.txt`) se usan **tal cual** por ahora. Si hace falta corregirlos (determinismo, `numero_de_cliente`/`foto_mes` como features), se ve después. | T2 |
| Q3 | **Decidido (2026-12-07, ADR 0025):** con la comparación de 2019 (ensamble de 9 semillas, suma de 201909 y 201910): `base_9s` y `br_9s` top 4.500; `base_9s_prop` el 3,5 % de los clientes del mes. Sin `provisorio`. *Antes (2026-12-05): abierta, con 4.500 provisorio.* | T2, T6 |
| Q4 | **Decidido (2026-12-05):** el v1 **no** se mantiene. El FE pasa a ser el de Pedro (`experimentos/base/fe_base.py`) y se actualiza `comun/features.py`. Puede haber varias estrategias, pero todas con el mismo FE: producción soporta una sola versión de FE. **Modificado (2026-12-06, ADR 0023):** cada modelo declara su FE y producción calcula los que usen las estrategias activas (para sumar Bayesian Ridge). | T2, T6 |
| Q5 | **Decidido (2026-12-05):** todas las *decisiones* (FE, hiperparámetros, rondas, ventana de meses, corte, campeona) se toman solo con 2019. El pipeline puede reentrenar en la ventana aplicando esa receta fija a los meses que ya maduraron, incluidos los de 2020, con la clase que reconstruye el propio pipeline. Hay que reescribir la regla de meses de `CLAUDE.md` en ese sentido, con un ADR aprobado por el alumno. | T5 |
| Q6 | **Decidido (2026-12-05):** los 9 `.txt` de `experimentos/base/` ya estaban pusheados (`87a473f`, en `origin/main`), así que se quedan. Es una excepción anotada en `CLAUDE.md`: los modelos nuevos no van a git. **Ampliado (2026-12-06):** el mismo criterio para los 9 `trial27_seed*.txt` y el `imputador.joblib` de `experimentos/bayesian_ridge/` (`5761653`). | T2, T6 |

---

## T1. Simulación animada de la arquitectura (HTML)

**Objetivo.** Un HTML autocontenido que muestre cómo fluye un mes por el pipeline, para entender la arquitectura (el equipo, el examen, la presentación). No se conecta a nada: es una maqueta animada.

**Dónde.** `docs/simulacion/pipeline.html`, un solo archivo, sin dependencias de red (se abre con doble clic, `file://`). Link desde `README.md` y `docs/arquitectura.md`.

**Qué tiene que mostrar.** Los nombres salen de `infra/terraform/main/*.tf`, `nube.mk` y `docs/arquitectura.md`; verificalos ahí, no los inventes:
- Producción: `make subir` → bucket `<prefijo>-entrada` (`input/<yyyymm>.csv`) → notificación de GCS → tema Pub/Sub `meses-nuevos` → trigger de Eventarc `mes-nuevo` → workflow `despachar-mes` (filtra el nombre del archivo) → Cloud Run Job `produccion` → buckets `<prefijo>-datos` (historia, ledger, scores, corridas), `<prefijo>-modelos` (catálogo, solo lectura), `<prefijo>-salidas` (`output/churn_<m>.csv`, reporte).
- Dentro del job, los pasos de `pipeline/produccion.py`: reclamar → validar_entrada → reparar → agregar_historia → reconstruir_clase → features → drift → puntuar → elegir → madurar → reporte → cerrar.
- Fábrica y soporte: Cloud Build (`sa-build`) → Artifact Registry `pipeline` (imagen `eyf`), Cloud Batch spot (`make entrenar`), las cuentas de servicio (`sa-produccion`, `sa-workflow`, `sa-eventarc`, `sa-fabrica`, `sa-build`), el presupuesto `eyf-pipeline`, el bucket de tfstate del bootstrap.

**Interacción.**
- Animación del "token" del mes recorriendo las piezas, con play/pausa/paso a paso y velocidad.
- Zoom y paneo (rueda + arrastre, botones +/−/encuadrar). Al hacer zoom sobre el job se ven sus 12 pasos.
- Clic en una pieza → panel lateral con: qué es, el nombre real del recurso, el archivo de Terraform que lo crea, el ADR que lo justifica, qué permisos tiene su cuenta de servicio.
- Escenarios (selector): (1) mes normal; (2) archivo con otro nombre (`notas.txt`): el workflow lo ignora; (3) el mismo mes subido dos veces: el ledger frena el segundo job (ADR 0004); (4) un paso falla → `fallido` → `make reprocesar-nube`; (5) clase que madura dos meses después (`madurar`).
- Una línea de tiempo con los segundos de cada paso. Los tiempos van en un objeto JSON al principio del archivo, para actualizarlos con las mediciones reales de T2/T3.

**Criterios de aceptación.**
- Se abre sin red en Chrome y Safari, y se lee en tema claro y oscuro.
- Cada pieza nombrada existe en Terraform o en el código (chequeo cruzado manual, anotado en "Notas al cerrar").
- No contiene IDs de proyecto, cuentas de facturación ni nombres reales de buckets: usa `<prefijo>`.
- Texto en español rioplatense; términos técnicos en inglés.

**Fuera de alcance.** Conectarse a GCP, leer el ledger real.

**Al cerrar T3:** si la arquitectura cambia (más jobs, una VM), actualizar la simulación.

### Notas al cerrar (2026-12-05)

- **Dónde quedó:** `docs/simulacion/pipeline.html`, linkeada desde `README.md` y `docs/arquitectura.md`.
- **Cómo está armada:** todo sale de dos bloques JSON al principio del archivo. `arquitectura` tiene los nodos (con recurso, direcciones de Terraform, archivos, ADR, cuenta y permisos), las aristas, los 12 pasos y el índice de ADR con su estado. `tiempos` tiene los segundos por paso y los límites. El JS dibuja el SVG y corre los escenarios como una lista de "beats" (mover el token, correr un paso, una nota).
- **Chequeo cruzado:** no es manual; lo hace `tests/test_simulacion.py`. Controla que (1) cada `resource` de `infra/terraform/{main,bootstrap}` aparezca en un nodo o en un permiso y que la simulación no nombre recursos que no existen; (2) los nombres visibles (`meses-nuevos`, `mes-nuevo`, `despachar-mes`, `produccion`, `pipeline`, `eyf-pipeline`, `sa-*`) estén en la infra; (3) los archivos citados existan; (4) los pasos sean `reclamar` + `PASOS` + `cerrar`, en orden; (5) el índice de ADR y sus estados coincidan con `docs/adr/README.md`; (6) CPU, memoria y timeout del job coincidan con Terraform; (7) no haya cuentas de facturación ni los valores reales de `terraform.tfvars`. Se probó que falla quitando un recurso y cambiando el estado de un ADR.
- **Lo que no es Terraform y se muestra igual:** Cloud Build (`cloudbuild.yaml` + `sa-build`), Cloud Batch (`infra/batch/entrenar.json.tpl`, lo crea `make entrenar`) y el agente de servicio de GCS. En la ficha dice "no lo crea Terraform".
- **Tiempos:** son el promedio local de 202001–06 con el baseline v1 (`work/local/datos/corridas/`). `reclamar`, `cerrar` y las tres latencias de la nube (notificación, Eventarc + workflow, arranque del job) son **estimadas** y en el Gantt aparecen rayadas. T3 tiene que reemplazarlas con mediciones de Cloud Run.
- **Verificado en Chrome headless:** los 5 escenarios corren completos sin errores de JS (modo `#…&instantaneo`), con capturas en tema claro, oscuro y con zoom sobre el job. El alumno la abrió y funciona bien (2026-12-05). Usa `color-mix()` y `auto-start-reverse`, que piden Safari ≥ 16.2.
- **Pendientes para T4a:** cuando el ADR nuevo reemplace al 0005, hay que cambiar `limites_s.objetivo_vigente` y `limite_vigente_adr` en el bloque `tiempos`. El test obliga a actualizar el estado del 0005 en el índice de la simulación, pero no el límite.

---

## T2. Pasar producción al baseline nuevo del equipo

**Objetivo.** Que la estrategia campeona de producción sea el baseline nuevo de Pedro (`experimentos/base/`, commit `87a473f`), con el FE nuevo portado a `comun/` y verificado, y los modelos publicados en el catálogo.

### Qué se sabe (leído el 2026-12-05)

**El FE nuevo** (`experimentos/base/fe_base.py`, doc en `FEATURE_ENGINEERING_base.md`) es bastante más grande que el que portamos (`comun/features.py`, `FE_VERSION = "equipo-v1"`, 762 columnas):
- Mismas correcciones por mes que el v1, más el cambio de signo de `mactivos_margen`.
- **6 variables de negocio nuevas**: `c_payrroll` (sic), `m_payroll`, `m_prestamos`, `balance_net`, `ratio_prestamos_payroll`, `ratio_saldo_payroll`.
- **10 indicadores macro hardcodeados** (`MACRO_DATA`, 201901–202012): `Riesgo_Pais`, `Empleo_Piv`, `IPC`, `PIB`, `Emae`, `TC`, `Consumo_Piv`, `RIPTE`, `Desempleo`, `Badlar`. Si llega un mes sin macro, falla. Cubre 202007–09, que son los meses de la clase.
- **8 transformaciones por variable** (antes eran 4): `lag_1`, `lag_2`, `delta_1`, `delta_2` y, nuevas, `hist_max`, `hist_min`, `hist_media` y `hist_pendiente` (OLS contra el índice de mes). Usan **toda la historia del cliente hasta el mes actual inclusive**, sin ventana.
- Salida: **1.514 columnas** de modelo (`ensamble.json` → `columnas`), con `numero_de_cliente` y `foto_mes` incluidos como features (mismo problema que el desvío D5).

**Los modelos** (`ensamble.json` + 9 `trial7_seed*.txt`, ~14 MB cada uno):
- Trial 7 de Optuna (estudio `base_v1_0_prueba4`): optimiza con 201903–08 y valida en 201909. LightGBM `binary`, `num_leaves` 116, `learning_rate` 0,01, **1.067 árboles**, `max_bin` 31.
- Peso: BAJA_2 → 1,00002, BAJA_1 → 1,00001 (para la ganancia). Target: BAJA_1 + BAJA_2.
- Final: 201903–201910, **9 semillas** (1977, 1978, 2000, 2001, 2003, 2007, 2004, 2005, 2026), con ajustes manuales (`min_sum_hessian_in_leaf` × 1,33, `min_gain_to_split` × 1,2). Cada semilla tardó ~10 min en la VM de Pedro.
- **Sin** `deterministic=True` ni `force_row_wise=True`: no cumple la regla de determinismo del repo.
- El final entrena con octubre, así que el ensamble **no tiene mes de evaluación limpio** en 2019. La única medición es la del trial con una semilla, entrenado con 201903–08: 201910, corte óptimo 3.286, ganancia 292.435.000, AUC 0,925.

**Lo que choca con el código actual.**
- `comun/catalogo.py` rechaza un modelo cuyo `fe_version` no sea **el** `FE_VERSION` del módulo. Hoy producción soporta una sola versión de FE a la vez. Si v1 y v2 tienen que convivir (Q4), hay que cambiar eso.
- `comun/config.py` → `SEMILLAS_FINALES` tiene 6 semillas; el nuevo usa 9. Las semillas van solo en la configuración.
- `hist_*` necesita toda la historia por cliente. La historia sembrada empieza en 201901 (`comun/meses.py` → `PRIMER_MES`) y en producción crece con cada mes, así que el FE de cada mes es más caro que el anterior. Alternativa: guardar agregados por cliente (max, min, suma, n y las sumas del OLS) y actualizarlos de a un mes. Así el costo de cada mes no crece con la historia, y es "estado entre meses", que la consigna valora. Requiere un test de paridad contra el cálculo completo.
- `fe_base.py` lee y escribe rutas `/home/ds/...`. Al portarlo, eso pasa a configuración (regla 6 del HANDOFF).

### Pasos

1. **Comparar** `fe_base.py` con `comun/features.py` y `referencia/fe_duckdb/` y listar todas las diferencias. Las que choquen con `docs/baseline/` o las notas de la cátedra van a `docs/DESVIOS_BASELINE.md` (D10, D11…), con `# DESVÍO` en el código.
2. ~~**Conseguir de Pedro**, para verificar paridad:~~ **No hace falta por ahora (decidido el 2026-12-05):** no se hace test de paridad contra el parquet de Pedro. Se mantiene un test de que el FE portado da las mismas columnas que `ensamble.json`. Texto original: el parquet de FE que usó (`fe_20261202T230402_969624Z/competencia_02_202006_fe.parquet`), o al menos `integridad.json` y un par de meses. Sin eso, la paridad se verifica más débil: mismas predicciones en un mes con nuestro FE y con el suyo.
3. **Portar** el FE como `FE_VERSION = "equipo-v2"`, con el mismo código para siembra, fábrica y producción. Test de paridad contra el parquet de Pedro (mismas columnas, valores iguales o dentro de tolerancia en `hist_media`/`hist_pendiente`).
4. **Catálogo**: `fabrica/publicar_baseline.py` (o una etapa nueva, `publicar_ensamble`) publica `baseline_lgbm@v2` con los 9 modelos, sus SHA-256 y el `fe_version` nuevo. Las huellas de referencia van a `referencia/` como el manifiesto v1.
5. **Estrategias**: `pipeline/produccion.yaml` con la campeona nueva (por ejemplo `base_v2_9s`) y una segunda estrategia (Q4: el v1, o el v2 con 1 semilla). Corte según Q3.
6. **Medir** en local: `make simular` 202001–06 con el pipeline nuevo, tiempos por paso (en `corridas/`), pico de memoria y tamaño de la historia. Estos números alimentan T3.
7. **Reentreno determinista (si Q2 lo pide)**: etapa de fábrica que reproduce el trial 7 con `deterministic=True` + `force_row_wise=True`, semillas desde config, en Cloud Batch spot (~90 min de CPU con 9 semillas). Huellas de dos corridas iguales. Esto es otro cambio, después de que lo de Pedro corra tal cual.
8. **D5** (opcional, exploración): una variante sin `numero_de_cliente` ni `foto_mes` como estrategia aparte. Ceteris paribus: cambia solo ese eje.

**Criterios de aceptación.**
- Test de paridad del FE v2 en verde; tests existentes en verde.
- `make simular` 202001–06 deja los 6 meses `ok` con el v2 como campeona, y el reporte compara las estrategias.
- Huellas iguales en dos corridas (`reset` en el medio).
- HANDOFF §4.1 actualizado: el baseline vigente es el de `experimentos/base/`, y `docs/baseline/` queda como histórico.
- ADR nuevo para el cambio de baseline y de FE (reemplaza o modifica 0009 y 0011).

### Notas al cerrar (2026-12-05)

- **Decisiones del alumno (Q2–Q4, Q6) y ADR 0019 aceptado.** El FE de Pedro reemplaza al v1 en producción; los 9 modelos se usan tal cual; no hay v1 ni test de paridad. El corte es provisorio.
- **Paso 1, comparación:** las correcciones por mes son idénticas; lo que cambia es negocio (6), macro (10) y las 8 transformaciones con `hist_*`. La tabla completa está en el ADR 0019. Desvíos nuevos: D10–D13 en `docs/DESVIOS_BASELINE.md`.
- **Paso 3, port:** `comun/features.py` (`FE_VERSION = "equipo-v2"`) y `comun/macro.py`. El FE exige la historia completa desde 201901 y el macro del mes. Tests (`tests/test_features.py`): las 1.514 columnas de `ensamble.json` en orden, sobre el esquema real; la semántica de `hist_*`, de negocio y de macro; varios meses juntos dan lo mismo que de a uno.
- **Se probó una alternativa a la ventana** (`GROUP BY` sobre las filas del cliente hasta m): tardó lo mismo (150 s contra 152 s) y usó más memoria. Se quedó la ventana, que es la lógica de Pedro.
- **Paso 4, catálogo:** `fabrica/publicar_base.py` publica `base_lgbm@v1` y verifica el sha256 (`referencia/modelos_base_manifiesto.csv`) y que las features de cada modelo sean las de `ensamble.json`. Los targets nuevos son `make publicar-base` y `make publicar-base-nube`. Se borraron `publicar_baseline.py`, `verificar_paridad.py` y `make paridad`.
- **Paso 5, estrategias:** `base_9s` (campeona) y `base_1s`. El corte de top 4.500 es **PROVISORIO**: en `produccion.yaml` va `provisorio: true` y el reporte lo muestra en un recuadro "PENDIENTE". Q3 sigue abierta.
- **Paso 6, medido en local** (M4, `make simular` 202001–06, dos corridas): los 6 meses `ok` las dos veces y **huellas idénticas** de `output/` y `scores/`. Total por mes: 130–191 s. `features` toma 93–143 s y crece unos 10 s por mes de historia (en 202009 se estima ~4 min el mes completo); `puntuar` ~52–61 s. El pico de memoria fue de 7,9–9,0 GB (el job de Cloud Run tiene 32 GiB). En la corrida 1, el total de 202006 dio 1.649 s porque la Mac se suspendió: los pasos sumaban 220 s. El ledger registra el tiempo de reloj, y así tiene que ser.
- **Los resultados de 2020 se miran para monitorear, no para decidir:** el corte definitivo (Q3) se fija con 2019.
- **Diferidos:** el paso 7 (reentreno determinista; Q2 lo dejó para después) y el paso 8 (variante sin `numero_de_cliente`/`foto_mes`, D5).
- **Para T3:** el cuello de botella pasó de `puntuar` a `features`, y la memoria ronda los 9 GB. Cada mes baja toda la historia (unos 21 parquet en 202009, ~25 MB cada uno).

---

## T3. Capacidad de cómputo: ¿alcanza un Cloud Run Job de 8 vCPU?

**Objetivo.** Decidir con mediciones, no a ojo, dónde corre producción, y dejarlo en un ADR con pros y contras.

### Qué se sabe

- Hoy: un Cloud Run Job, `task_count = 1`, **8 vCPU y 32 GiB** (`infra/terraform/main/variables.tf`), timeout 1.800 s. En Cloud Run, `/tmp` vive en memoria: lo que DuckDB y LightGBM bajan a disco local consume los mismos 32 GiB.
- Medido en local (M4) con el baseline v1: 143–187 s por mes; puntuar (7 predicciones LightGBM de 2.689 árboles, en paralelo) es ~140 s. **En Cloud Run todavía no se midió un mes real** (la corrida 202001–06 en la nube está pendiente).
- El v2 cambia el perfil: menos árboles por modelo (9 × 1.067 = 9.603, contra 7 × 2.689 = 18.823 hoy), pero el doble de columnas y un FE con `hist_*` sobre toda la historia. Puede que el cuello pase de puntuar al FE, y la memoria preocupa más que la CPU.

### Medido en la nube (2026-12-05, FE v2, `make simular-nube` 202001–06)

Primero se hizo `make imagen`, `make publicar-base-nube` y `reset-nube`, con el OK del alumno. No hizo falta destruir ni volver a sembrar: la historia 2019 no depende del FE.

| Mes | Espera (subida → job) | Job | `features` | `puntuar` | Total real |
|---|---|---|---|---|---|
| 202001 | 144 s | 158 s | 74 s | 63 s | ~302 s (registró 158: bug 1) |
| 202002 | 101 s | 126 s | 65 s | 44 s | 227 s |
| 202003 | 132 s | 134 s | 69 s | 44 s | ~266 s (registró 134: bug 1) |
| 202004 | 31 s | 207 s | 110 s | 68 s | 237 s |
| 202005 | 53 s | 225 s | 124 s | 70 s | 278 s |
| 202006 | 37 s | 160 s | 87 s | 46 s | 197 s |

- El trabajo del job en Cloud Run (8 vCPU) es parecido al de la M4. Los meses quedan entre 3,3 y 5 min, contra un margen de 12.
- **La espera** (Eventarc + workflow + arranque del job) varía entre 31 y 144 s, no los ~30 s estimados.
- **Bug 1, total subestimado:** `MAX_ESPERA_EVENTO = 120` supone que una espera de más de 120 s no viene de una subida (sería un reproceso), y entonces la descarta. Con las latencias reales, eso falla. Arreglo: que el job sepa si lo lanzó el workflow (un argumento que le pasa el workflow), en vez de adivinarlo.
- **Problema 2, determinismo entre máquinas:** los `churn_<m>.csv` de la nube y de la M4 tienen huellas distintas. En 202006 la probabilidad difiere hasta en 0,0075 y 6 clientes cambian `enviar`. En la misma máquina sí es determinista (dos corridas locales dieron huellas idénticas). Se sospecha del orden de las sumas de DuckDB en los `hist_*`, que depende de los hilos y de la arquitectura.

### Pasos

1. **Medir antes de decidir.** Con la imagen de T2 en la nube: `make simular-nube` 202001–06. Juntar de `corridas/` los tiempos por paso y, de Cloud Monitoring, la CPU y la memoria del job. Medir también la latencia de punta a punta: desde que se crea el objeto hasta el arranque del job (Eventarc + workflow + cold start + bajada de la imagen).
2. **Comparar opciones** con esos números:

| Opción | A favor | En contra |
|---|---|---|
| **A. Un job de Cloud Run, 8 vCPU / 32 GiB (hoy)** | Ya está andando; simple de operar y de explicar; se paga por segundo | Tope de 8 vCPU y 32 GiB por tarea; `/tmp` en memoria |
| **B. Un job con varias tareas en paralelo** (`task_count` > 1, cada tarea toma una estrategia o un grupo de modelos por `CLOUD_RUN_TASK_INDEX`) + un paso final que elige y arma el reporte | Escala la parte de puntuar casi sin cambiar la infra | El FE se calcula una vez y se comparte por GCS; el ledger y la idea de "un paso que falla" se complican; el workflow tiene que encadenar FE → puntuar ×N → cerrar |
| **C. Varios jobs** (uno por estrategia) orquestados por el workflow | Cada estrategia aislada, con recursos propios | Más Terraform y más cuentas; el mismo problema de estado compartido que B |
| **D. VM de Compute Engine más grande** (por ejemplo 32–64 vCPU, 128+ GiB), prendida por el workflow o encendida durante la clase | Sin tope de 8 vCPU; disco real; se parece al "en una laptop" de la consigna | Arranque de 1–2 min si se prende por mes; si queda prendida, costo y riesgo de olvidarla; hay que operar la VM (imagen, startup script, apagado) |
| **E. Cloud Batch también para producción** | Ya se usa en la fábrica, con la misma imagen | Aprovisiona en minutos (pesa contra los 15); spot no sirve para producción |

2b. **Si el FE se come el margen: estado incremental de los `hist_*`** (charlado con el alumno el 2026-12-05). Guardar el FE ya calculado no alcanza: max y min se pueden actualizar con el mes nuevo, pero la media y la pendiente necesitan la cantidad y las sumas, que no están entre las 1.514 columnas. La alternativa es guardar por cliente y variable un estado (n, Σx, Σt, Σx·t, Σt², max, min) y actualizarlo de a un mes: el FE pasaría de ~90–230 s (creciendo) a ~10 s fijos. Costos: test de paridad contra el cálculo completo (hay diferencias de redondeo de ~1e-10); reconstruir el estado si se reprocesa un mes del medio o cambia `reparar`; invalidarlo si cambia `FE_VERSION`. El crudo sigue siendo la fuente de verdad. Va en un ADR aparte, solo si la medición lo pide (o si T5 necesita esos minutos).
3. **Criterio**: ¿cuánto entra en el presupuesto de T4 (por ejemplo, ≤ 12 min con margen hasta 15) con la estrategia más pesada que se quiera correr? Si la opción A entra con margen, se queda; la simplicidad pesa en la nota de industrialización y en el examen.
4. **ADR nuevo** con la decisión, que modifica 0001 si cambia la infraestructura. Si se cambia algo, Terraform + `docs/OPERACION.md` + `docs/arquitectura.md` + T1.

### Notas al cerrar (2026-12-05)

- **ADR 0020 aceptado:** producción se queda en un Cloud Run Job de 8 vCPU y 32 GiB, sin cambios en Terraform. El peor mes medido usó ~5 min de los 12 de margen; el pico de memoria es de ~9 GB.
- **Bug 1 arreglado:** el workflow pasa `--evento` (`despachar_mes.yaml`, aplicado con OK: 0/2/0) y `procesar_mes(..., desde_evento)` decide con eso si la espera cuenta. Se borró `MAX_ESPERA_EVENTO`. La simulación local cuenta la espera; `reprocesar`, no. Tests nuevos en `test_produccion.py` y `test_punta_a_punta.py`. **Falta verlo en la nube** con un mes disparado por el workflow: en la próxima `make simular-nube` (después de un `reset-nube`).
- **Problema 2, diagnosticado (ADR 0021 aceptado):** la historia reparada es idéntica en la nube y en local; las huellas del FE por columna (nuevas, en `metricas/huellas_fe/`) muestran que difieren solo 166 `hist_pendiente`. Es ruido de `REGR_SLOPE` (63.652 valores con 0 < |x| < 1e-9 en 202006) que depende de la arquitectura, y LightGBM lo separa de 0 (su umbral de cero es 1e-35). La plataforma de referencia es linux/amd64; las huellas se comparan dentro de una misma plataforma; el FE no se toca.
- **No se averigua** la CPU ni la versión de DuckDB con las que Pedro calculó el FE: el alumno decidió el 2026-12-06 que alcanza con que ande.
- **Para T5:** si se reentrenan los modelos, evaluar llevar a 0 las pendientes con |x| < 1e-9 (ADR 0021, alternativas). Los backtests se corren en la plataforma de referencia.
- Imagen nueva construida y 202006 reprocesado en la nube con OK del alumno: quedó `ok`, con las huellas del FE escritas.

**Criterios de aceptación.**
- Tabla de tiempos y memoria por paso, medida en la nube, en el ADR.
- Decisión aprobada por el alumno.
- Si hay cambio de infra: `make plan` revisado con el alumno; **no se aplica nada sin su OK explícito**.

---

## T4. Presupuesto de tiempo: 15 min por mes y docs de ejecución

**Contexto.** La consigna da **15 min por mes**, desde que se copia el archivo hasta la salida y el reporte (`docs/catedra/consigna_pipeline_productivo.md`). La clase evalúa 3 meses (202007–09), o sea 45 min en total. El ADR 0005 había fijado 5 min por mes (15 para los tres), y eso quedó viejo: el alumno quiere usar la capacidad, apuntando a **≥ 10 min por mes**.

### T4a. La decisión (se puede hacer ya)

1. **ADR nuevo que reemplaza al 0005** (el 0005 pasa a `Reemplazado por NNNN`). Tiene que decir:
   - Límite duro: 15 min por mes, contados desde la creación del objeto en el bucket de entrada (como hoy).
   - Objetivo: ~10–12 min de trabajo útil por mes, con margen hasta 15 para la latencia de Eventarc, el cold start y la variabilidad.
   - En qué se gasta el tiempo extra (Q1, Q5 decididas): primero la inferencia que haga falta; con lo que sobre, el reentreno de T5. Optuna nunca. Rellenar con esperas no cuenta.
   - Timeout del job: hoy 1.800 s. Mantenerlo como red de seguridad o bajarlo; discutirlo en el ADR.
2. **Código**: el umbral sale de configuración, no escrito a mano. También la simulación: `limites_s.objetivo_vigente` y `limite_vigente_adr` en el bloque `tiempos` de `docs/simulacion/pipeline.html`.
   - `pipeline/reporte.py` (`LIMITE_SEGUNDOS = 300`, alerta `SUPERA 5 MIN`).
   - Comentarios en `pipeline/produccion.py` (líneas ~234, 239) y `pipeline/estrategias/promedio_lgbm.py` (~33).
   - `infra/terraform/main/job.tf` (comentario del timeout).
   - Tests del reporte.
   - Opcional: que el reporte muestre también el uso del presupuesto (por ejemplo, "11:20 de 15:00").

#### Notas al cerrar T4a (2026-12-05)

- **ADR 0018 aceptado** (reemplaza al 0005): límite de 900 s desde la subida, margen de 720 s para el trabajo planificado y piso de uso de 600 s. El timeout del job sigue en 1.800 s, como red de seguridad. El alumno aprobó los umbrales 15/12/10 y el timeout.
- **Los umbrales viven en `pipeline/produccion.yaml`** (`tiempo: {limite_s, margen_s, objetivo_uso_s}`). `leer_config` los valida (0 < uso ≤ margen ≤ límite) y los devuelve como `ConfigProduccion.tiempo`. T5 los va a leer de ahí.
- **Reporte:** la columna `uso` dice, por ejemplo, "3:13 de 15:00". La alerta marca "SIN MARGEN" por encima de 720 s y "SUPERA 15 MIN" por encima de 900 s. El gráfico tiene líneas de margen y de límite. Un mes corto no se marca como error.
- **Comentarios corregidos** en `produccion.py`, `promedio_lgbm.py`, `job.tf` (solo el comentario: **no hace falta `apply`**) y `test_estrategias.py`.
- **Simulación:** `limites_s` pasó a `{limite, margen, objetivo_uso, timeout_job}`. Un test nuevo de `test_simulacion.py` controla que coincidan con `produccion.yaml`, así ya no queda el hueco que se había anotado al cerrar T1.
- **Para T4b:** todavía dicen "5 min" `README.md`, `docs/arquitectura.md`, `docs/OPERACION.md` y algunas filas viejas de HANDOFF (estas son históricas y no se tocan).

### T4b. Docs de ejecución (después de T3)

Actualizar todo lo que dice "5 min" o describe la operación:
- `README.md` (líneas 5 y 47), `docs/arquitectura.md` (líneas 7 y 160) y `docs/OPERACION.md`: §3 (la línea "tardó más de 5 min") y §4 "La clase, paso a paso" con los tiempos reales medidos en T3.
- HANDOFF §5 ya dice 15 min; revisar §7 y la §12.
- En `OPERACION.md`, sumar un guion para la clase con los 3 meses: qué mirar mientras corre, qué hacer si un mes pasa de 12 min, y cuándo subir el siguiente (después del `ok` del anterior, porque hay chequeo de secuencia).

#### Notas al cerrar T4b (2026-12-06)

- `docs/OPERACION.md`: §3 explica el presupuesto (`SIN MARGEN` / `SUPERA 15 MIN`, columna `uso`) y qué hacer con huellas distintas entre plataformas (ADR 0021). §4 tiene la tabla de tiempos medidos en Cloud Run (3,5–5 min por mes) y el guion de la clase: qué revisar el día anterior (incluido el corte de Q3), qué hacer por cada mes (subir el siguiente recién con el `ok`) y qué hacer si un mes se complica.
- `README.md` y `docs/arquitectura.md`: sin el límite de 5 min, con el presupuesto de 15 y los tiempos medidos.
- La búsqueda de "5 min" en el código y en las docs propias solo encuentra el nombre del archivo del ADR 0005, que es histórico.

**Criterios de aceptación.**
- `grep -rn "5 min"` sobre código y docs propios (sin `docs/catedra/`) no devuelve restos del límite viejo.
- El reporte marca los meses contra el límite nuevo, que se lee de configuración.
- ADR aprobado por el alumno e índice de `docs/adr/README.md` actualizado.

---

## T5. Reentreno dentro de la ventana de 15 min

**Objetivo.** Que cada mes, después de entregar, el pipeline use el tiempo que sobra para reentrenar con la receta fijada en 2019 y los meses que acaban de madurar. El modelo nuevo sirve para el mes **siguiente**.

**Por qué tiene sentido (y cuándo no).** Reentrenar con los mismos datos de 2019, con semillas fijas y `deterministic=True`, rehace el mismo modelo: no aporta. El reentreno solo suma si entran datos nuevos: cuando llega el mes m, la clase de m−2 ya se conoce (`pipeline/madurar.py`, `comun/clase.py`). La receta no se toca con 2020; solo se le dan datos más frescos.

### Diseño propuesto (a validar en un ADR)

1. **La entrega primero.** Orden dentro del job: … → puntuar → elegir → `output/churn_<m>.csv` → madurar → reporte → **reentrenar** → cerrar. Si el reentreno falla o no termina, el mes igual queda `ok`: el reentreno es un paso aparte en el ledger, por ejemplo `reentreno: ok | sin_tiempo | fallido`.
2. **Corte duro por presupuesto.** Antes de empezar, estimar si entra: rondas × segundos por ronda medidos en T3. Durante el entrenamiento, un callback de LightGBM corta si se llega al límite (por ejemplo, el minuto 13 desde la creación del objeto). Un modelo cortado **no se publica**: queda el anterior.
3. **Receta fija desde configuración.** Hiperparámetros y rondas del trial 7 (o del reentreno de T2), una ventana de N meses maduros (N fijado con 2019), semillas desde la config, `deterministic=True` + `force_row_wise=True`. Sin Optuna. Probablemente 1 semilla, o menos rondas o meses: lo dice T3 (Pedro tardó ~10 min por semilla con 8 meses y 1.067 rondas).
4. **Catálogo.** El modelo nuevo se publica como una versión nueva (por ejemplo `base_v2_reentreno@<m>`), con manifiesto, SHA-256, meses usados y `fe_version`. La estrategia que lo usa toma la última versión publicada **antes** del mes que puntúa.
5. **Campeona.** El reentreno entra como estrategia de comparación en el reporte. Solo puede ser campeona si un backtest en 2019 lo justifica, decidido antes de la clase. Backtest: simular en 2019 el reentreno mes a mes (por ejemplo, entrenar hasta 201908 y predecir 201910, contra el modelo fijo) con el mismo código.
6. **Cache de features** (charlado con el alumno el 2026-12-05). El reentreno necesita las features de muchos meses pasados, y recalcularlas dentro de la ventana no da. Producción puede guardar la salida del FE de cada mes en `features/fe_version=<v>/foto_mes=<m>/`, en el bucket de datos, como **cache**: se invalida si cambia `FE_VERSION` y siempre se puede reconstruir desde el crudo. Si T3 lleva al estado incremental de los `hist_*` (T3, paso 2b), se diseñan juntos.
7. **Permisos.** Hoy `sa-produccion` solo **lee** el bucket de modelos (ADR 0006, bucket protegido). Para publicar, o se le da escritura en un prefijo propio (`reentrenos/`) o el modelo vive en el bucket de datos. Esto va al ADR.

**Criterios de aceptación.**
- ADR nuevo (reentreno en producción + reescritura de la regla de meses de `CLAUDE.md`), aprobado por el alumno.
- Backtest en 2019 con resultados en `resultados/` y la decisión de campeona anotada.
- `make simular` 202001–06: cada mes entrega a tiempo; el reentreno de un mes es la estrategia del siguiente; el reporte muestra el estado del reentreno y su ganancia cuando madura la clase.
- Un test que fuerza "sin tiempo" y verifica que el mes queda `ok` con el modelo anterior.
- Huellas idénticas en dos corridas completas (el reentreno también es determinista).

---

## T6. Bayesian Ridge de Pedro como estrategia retadora

ADR 0023 (aprobado el 2026-12-06). Pedro subió `experimentos/bayesian_ridge/` (`5761653`): un FE que imputa los faltantes con un `IterativeImputer(BayesianRidge)` ajustado en 201903–08 y marca cada uno (3.026 columnas), y 9 LightGBM del trial 27. Con una semilla, en octubre gana 299,2 M contra 292,4 M del base, pero en septiembre y en AUC gana el base: no alcanza para cambiar la campeona.

### Pasos
1. **Hecho (2026-12-06):** el código.
   - `comun/features_br.py` es el port para un mes: `imputar_mes` y `calcular_features_br`, que reusa el SQL de `comun/features.py`.
   - El catálogo acepta los FE de `FES`.
   - `make publicar-br[-nube]` publica `br_lgbm@v1` con el imputador; los sha256 están en `referencia/modelos_br_manifiesto.csv`.
   - Paso nuevo `imputar`, con la historia imputada en `historia/imputado/<huella>/`; `features` y `puntuar` trabajan por FE.
   - Estrategia `br_9s` con corte provisorio.
   - Tests: `tests/test_features_br.py`, `tests/test_br_produccion.py` y los de `test_catalogo`.
2. **Medir en local (M4):** con almacenes aparte, sin tocar `work/local`. Ver "Medido".
3. **Hecho (2026-12-06), ver "Medido".** Medir en la nube: `make imagen`, `make publicar-br-nube`, `make reset-nube` y `make simular-nube`. Hay que confirmar que el peor mes entra en los 12 min de margen y estimar 202009. Si no entra, en este orden: sacar `base_1s`, estado incremental de los `hist_*` o revisar el ADR 0020.
4. **Hecho (2026-12-07), ver "Notas al cerrar".** Comparar en 2019 (necesita OK del alumno para Cloud Batch): base contra Bayesian Ridge, cada uno con sus hiperparámetros, 9 semillas, entrenado con 201903–08 y evaluado en 201910 como ensamble, en linux/amd64 (ADR 0021). Sale la campeona y la curva de ganancia según la cantidad de envíos de cada uno, para fijar Q3 por estrategia.
5. **Hecho (2026-12-07, ADR 0025) salvo `make imagen`:** la campeona y los cortes en `produccion.yaml` (sin `provisorio`). Falta `make imagen` con OK del alumno.

### Medido

**Local (M4, 2026-12-06).** `make simular` 202001–06 con las 3 estrategias, en almacenes aparte (`EYF_*` en el scratchpad), segundos por mes:

| Mes | `imputar` | `features` (2 FE) | `puntuar` (18 modelos) | Job |
|---|---|---|---|---|
| 202001 | 64 (más los 12 meses de 2019, una vez) | 161 | 114 | 349 |
| 202002 | 7 | 175 | 116 | 310 |
| 202003 | 6 | 200 | 120 | 339 |
| 202004 | 7 | 239 | 140 | 400 |
| 202005 | 7 | 267 | 123 | 414 |
| 202006 | 13 | 287 | 118 | 436 |

- **Contra el base solo (130–191 s):** el job suma de 3 a 4 min. `features` crece ~25 s por mes de historia (antes ~10 s).
- **202009, extrapolado:** job ~520 s en la M4. En la nube el job del base dio parecido a la M4; con la espera de hasta 144 s quedaría en **~11 min, justo debajo de los 12 de margen**. Hay que medirlo en la nube (paso 3) antes de la clase.
**Nube (Cloud Run 8 vCPU, 2026-12-06).** Con el OK del alumno: `make publicar-br-nube`, `make imagen`, `make reset-nube` y `make simular-nube` 202001–06. Los 6 meses `ok`. Segundos por mes:

| Mes | Espera | `imputar` | `features` (2 FE) | `puntuar` | Job | **Total** |
|---|---|---|---|---|---|---|
| 202001 | 145 | 112 (incluye 2019, una vez) | 128 | 87 | 346 | **491 (8:11)** |
| 202002 | 98 | 19 | 131 | 88 | 256 | **354 (5:54)** |
| 202003 | 93 | 23 | 247 | 147 | 446 | **538 (8:58)** |
| 202004 | 84 | 23 | 229 | 137 | 418 | **502 (8:22)** |
| 202005 | 106 | 23 | 247 | 157 | 459 | **565 (9:25)** |
| 202006 | 72 | 41 | 244 | 146 | 465 | **537 (8:57)** |

- **`--evento` verificado en la nube:** el total suma la espera desde la subida (pendiente de T3).
- **Peor mes:** 9:25 (202005). Desde 202003 el job está en 420–465 s; 202001–02 salieron más rápidos (variabilidad de Cloud Run, como en T3).
- **202009, estimado:** job ~520 s (`features` +~20 s por mes) + espera de hasta 145 s = **~11 min, contra 12 de margen y 15 de límite**. Entra, con ~1 min de margen en el peor caso.
- **Cómo se recupera margen, si hace falta:** el paso 4 (comparación en 2019) decide la campeona. Si la perdedora sale de producción, el mes vuelve a un solo FE (~5 min). Sacar `base_1s` ahorra poco (un modelo, ~15 s).

- **Chequeo de cordura del port** (no sirve para decidir: es 2020, Q5): en los meses con clase madura, `br_9s` da una AUC de 0,95–0,96, a la par del base. Coincide en ~85% de los elegidos con `base_9s` (Jaccard del top). Un FE mal portado daría una AUC mucho más baja.

### Notas al cerrar T6 (2026-12-07)

**Segunda corrida completa en la nube (después del merge con el tablero, 2026-12-06).** `make imagen`, `make reset-nube`, `make retroactivo-nube` (201911 y 201912 en el job, ADR 0024) y `make simular-nube` 202001–06: todo `ok`. Totales con la espera: 202001 7:38, 202002 6:04, 202003 6:12, 202004 9:20, 202005 9:09, **202006 9:42 (el peor)**. 202009 sigue estimado en ~11 min.

**Comparación de 2019** (`make entrenar ETAPA=comparar_2019`, Cloud Batch e2-highmem-16 spot, ~520 s por semilla del base). Ensamble de 9 semillas entrenado con 201903–08:

| | 201909: ganancia máx. / envíos / AUC | 201910: ganancia máx. / envíos / AUC | Semillas sueltas (09 / 10) |
|---|---|---|---|
| base | 275,5 M / 4.541 / 0,9195 | 292,5 M / 3.682 / 0,9265 | 270,3 ± 2,7 / 290,7 ± 1,7 M |
| Bayesian Ridge | 271,1 M / 5.500 / 0,9184 | 293,8 M / 3.315 / 0,9232 | 268,9 ± 5,0 / 290,4 ± 3,0 M |

- **Bootstrap pareado por clientes** (1.000 remuestreos, BR − base): 201910 +0,7 M, IC 90 % [−6,0; +7,3], BR gana en el 56 %; 201909 −3,6 M, IC 90 % [−11,3; +4,3]. **No se distinguen.** La ventaja de octubre con una semilla (+7 M) era ruido.
- **Corte del base**, suma de 201909 + 201910: 4.250 → 552,8 M; 4.500 → 555,5; 4.750 → 556,0; 5.000 → 551,1. Suavizada (±500), el máximo cae en 4.530. 4.500 da el 96,4 % del máximo en el peor de los dos meses.
- **Corte proporcional del base:** 3,3 % → 555,5 M; 3,4 % → 558,0; **3,5 % → 558,3** (97,5 % del máximo en el peor mes); 3,6 % → 556,4.
- **Decisión (ADR 0025, aprobada por el alumno):**
  - `base_9s` sigue campeona, con top 4.500.
  - `br_9s` queda como retadora, con top 4.500.
  - `base_9s_prop` (3,5 %) reemplaza a `base_1s`, y `puntuar` reusa la probabilidad de `base_9s`.
  - Si 202009 se acerca a 15 min, se saca `br_9s`.
- Tests: `test_estrategias` (corte `proporcion`, config real) y `test_punta_a_punta` (las estrategias que solo cambian el corte puntúan una vez).

**Tercera corrida completa en la nube, con la configuración del ADR 0025 (2026-12-07).** Con OK del alumno: `make imagen`, `reset-nube`, `retroactivo-nube` (12 min los dos meses) y `simular-nube`. Todo `ok`. Segundos por mes (el total incluye la espera desde la subida):

| Mes | `imputar` | `features` (2 FE) | `puntuar` | **Total** |
|---|---|---|---|---|
| 202001 | 21 | 187 | 128 | **463 (7:43)** |
| 202002 | 18 | 135 | 85 | **328 (5:28)** |
| 202003 | 19 | 175 | 86 | **386 (6:26)** |
| 202004 | 22 | 204 | 146 | **463 (7:43)** |
| 202005 | 19 | 181 | 99 | **440 (7:20)** |
| 202006 | 37 | 284 | 153 | **615 (10:15)** |

- El peor mes subió de 9:42 a 10:15 por variabilidad de Cloud Run (`features` 284 s contra ~245; el código de features no cambió). 202009 queda estimado en ~11–12 min: **justo en el margen de 12**. Si el ensayo previo a la clase se pasa, se saca `br_9s` (ADR 0025, punto 4).
- Ganancia real, 201911–202004 (solo informativa: 2020 no decide nada, Q5): `base_9s` 1.324,4 M, `br_9s` 1.321,1 M, `base_9s_prop` 1.303,1 M. `base_9s_prop` pierde sobre todo en 202002 (13,3 contra 27,0 M), el mes de óptimo en 1.265 envíos: mandar más envíos ahí cuesta más.
- El reporte ya no muestra PENDIENTE. Alertas: las mismas de antes (202006 rojo por calidad de datos; 202002 pérdida por corte).

## T7. Ideas de la estrategia ganadora de la primera competencia

**Origen.** El repo de Emmanuel Valdez (`github.com/emavaldez/primeracompetencia`, commit `ec1fa75`), clonado al lado de este para leerlo (no se ejecutó). Su modelo tiene cinco piezas:
- un LightGBM multiclase con los últimos 3 meses, las BAJA+1 a medio peso y el 20 % de los CONTINUA;
- tratamientos de drift: percentil por mes para los montos que derivan y fecha de cierre menos la moda del mes;
- un especialista de deudores (`internet >= 1`) con selección por canaritos;
- una segunda etapa que reordena la franja alrededor del corte;
- un ensamble de 25 semillas.

Se prueban de a una pieza, contra el base, con `fabrica/comparar_2019.py` (ceteris paribus, solo 2019, Q5).

### Experimento A: FE con tratamiento de drift (`equipo-v2-drift`)
- **Qué cambia:** solo el FE (`comun/features_drift.py`). Params, rondas, semillas, meses y columnas son los del base (receta `drift` en `referencia/recetas_2019.json`, verificada por `tests/test_comparar_2019.py`).
  1. 27 montos que derivan con la inflación pasan a percentil dentro del mes, con signo, antes de lags, deltas y `hist_*`. Se eligieron con una regla y solo con 201901–08 del crudo: mediana y p75 de los positivos +10 % o más entre 201901–03 y 201906–08, y al menos 1.000 valores distintos en 201908.
  2. `Visa_fultimo_cierre` y `Master_fultimo_cierre` pasan a valor menos la moda del mes. Reemplaza la corrección del base que anula los valores <= 0 de 201904 y 201907: en esos meses la moda es -1 y 0, así que esa corrección borraba al grupo mayoritario.
- **Probado en local con 2019 real:** mismas 1.514 columnas que el base; cambian 285 (las 29 tratadas, sus derivadas y las de negocio). Preparar la historia tarda ~74 s y las features de un mes lo mismo que el base (~71 s).
- **Salida nueva de la etapa:** `contra_base` en `resumen.json` (bootstrap pareado contra el base) de la ganancia máxima y de la ganancia en top 4.500. Reproduce el resultado de T6 para BR: 201910 +0,7 M [−6,0; +7,3]. En top 4.500, BR pierde en 201909: −12,9 M [−22,0; −4,4].
- **Corrido en Cloud Batch** (2026-12-07, job `entrenar-20261207-143337`, e2-highmem-16 spot, ~1,5 h; base y BR salieron de sus checkpoints).

  | | 201909 | 201910 |
  |---|---|---|
  | base: ganancia máx. ensamble (envíos, AUC) | 275,5 M (4.541, 0,9195) | 292,5 M (3.682, 0,9265) |
  | drift: ganancia máx. ensamble (envíos, AUC) | 272,0 M (4.190, 0,9183) | 296,1 M (3.312, 0,9267) |
  | drift − base, ganancia máx. (IC 90 %, P gana) | −2,0 M [−7,5; +2,8], 27 % | **+4,4 M [+0,1; +9,6], 96 %** |
  | drift − base, top 4.500 (IC 90 %, P gana) | −5,7 M [−12,1; +1,1], 5 % | **+8,7 M [+1,1; +15,4], 97 %** |

- **Lectura:** gana en 201910 con un intervalo que no cruza el 0, pero en 201909 pierde (en top 4.500 gana solo en el 5 % de los remuestreos). Sumando los dos meses queda en +2,4 M (máx.) y +3,0 M (top 4.500): ruido. **No cumple el criterio fijado antes de correrlo** ("gana en 201910 y no pierde en 201909"), así que no se propone ADR. Además, en producción sería un segundo FE completo por mes (~+3 min), y el peor mes ya está en 10:15.
- **Queda:** el código (`comun/features_drift.py`, la receta `drift`) y este resultado, por si una pieza posterior lo vuelve a necesitar.

### Pieza B: multiclase, BAJA_1 a medio peso, 20 % de los CONTINUA (receta `multiclase`)
- **Qué cambia:** solo cómo se entrena (`entrenamiento` en la receta, `multiclase()` en `fabrica/comparar_2019.py`). FE, params, rondas (1.067), semillas y meses (201903–08) son los del base; `tests/test_comparar_2019.py` verifica que el resto de la receta sea igual.
  1. Tres clases (CONTINUA, BAJA_1, BAJA_2) en vez de BAJA_1 ∪ BAJA_2 contra CONTINUA. El puntaje es P(BAJA_1) + P(BAJA_2), como en el repo de Emmanuel.
  2. Las BAJA_1 pesan 0,5.
  3. Quedan todas las bajas y el 20 % de los CONTINUA, elegidos con la semilla del modelo. El puntaje se corrige por ese submuestreo (`q·p / (q·p + 1 − p)`, monótona) para que el ensamble promedie probabilidades en la escala del base.
- **Lo que NO se toma de Emmanuel** (son otros ejes): sus hiperparámetros (31 hojas, 500 rondas, lr 0,027) y los 3 meses de entrenamiento. Los params del base se eligieron para el binario con todas las filas: si B empata, puede ser por eso, y el paso siguiente sería una búsqueda de hiperparámetros para la multiclase.
- **Corrida en Cloud Batch** (2026-12-07, job `entrenar-20261207-163526`, e2-highmem-16 spot, ~2 h 15 con dos reinicios del spot que retomaron desde los checkpoints; ~5 min por semilla).

  | | 201909 | 201910 |
  |---|---|---|
  | base: ganancia máx. ensamble (envíos, AUC) | 275,5 M (4.541, 0,9195) | 292,5 M (3.682, 0,9265) |
  | multiclase: ganancia máx. ensamble (envíos, AUC) | 274,2 M (4.629, 0,9199) | 297,0 M (5.080, 0,9255) |
  | multiclase: media de las semillas | 269,7 ± 2,4 M (base 270,3 ± 2,7) | 297,3 ± 3,9 M (base 290,7 ± 1,7) |
  | multiclase − base, ganancia máx. (IC 90 %, P gana) | −1,6 M [−6,8; +3,8], 30 % | +5,2 M [−1,0; +11,7], 92 % |
  | multiclase − base, top 4.500 (IC 90 %, P gana) | −4,6 M [−12,1; +3,3], 14 % | **+12,1 M [+4,4; +19,8], 100 %** |

- **Lectura:** es el mejor candidato hasta ahora. En el corte de producción (top 4.500) gana en 201910 con un intervalo lejos del 0. En ganancia máxima el intervalo roza el 0. En 201909 no pierde de forma significativa (los dos intervalos cruzan el 0), y 201909 es el mes con el que Optuna eligió los params del base binario, así que lo favorece. Cumple el criterio en top 4.500 y queda en el borde en ganancia máxima. **Decidido (ADR 0026):** se suma como estrategia alternativa `mc_9s` (top 4.500), no como campeona. Los modelos los entrena `fabrica/entrenar_multiclase.py` con 201903–10 (`mc_lgbm@v1`). Entrenados en Cloud Batch el 2026-12-08 (job `entrenar-20261207-233241`, ~7 min por semilla) y publicados como `mc_lgbm@v1`.
- **Corrida completa en la nube con las 4 estrategias** (2026-12-08, `reset` + `retroactivo-nube` + `simular-nube`). Todo `ok`.

  | Mes | espera | features | puntuar | total |
  |---|---|---|---|---|
  | 202001 | 70 | 185 | 285 | 590 s |
  | 202002 | 87 | 200 | 296 | 640 s |
  | 202003 | 61 | 228 | 288 | 634 s |
  | 202004 | 122 | 206 | 317 | 708 s |
  | 202005 | 129 | 250 | 314 | **770 s (12:50)** |
  | 202006 | 50 | 205 | 224 | 553 s |

  `puntuar` pasó de 85–153 s a 224–317 s: los 9 multiclase suman ~2,5–3 min, más que los 1–2 min estimados. **202005 pasó el margen de 12 min** (sigue bajo el límite de 15). Además, `features` crece con la historia: 202007–09 van a estar más cerca del límite.
- **Ganancia real (informativa, 2020 no elige):** 201911–202004 suma `mc_9s` 1.337,6 M, `base_9s` 1.324,4 M, `br_9s` 1.321,1 M, `base_9s_prop` 1.303,1 M. `mc_9s` gana en 201912, 202001 (+7,6 M) y 202004, empata en 201911 y 202002, y pierde por poco en 202003 (−1,2 M).
- **Decidido (2026-12-08):** `br_9s` se queda. El alumno prefiere tener más estrategias y considera que el tiempo alcanza. Se saca solo si un mes se acerca a los 15 min (nota en el ADR 0026).
- **Análisis sin entrenar,** con las predicciones de 2019 que ya están en `fabrica/comparar_2019/predicciones/`, contra el base, bootstrap pareado:

  | | 201909 top 4.500 | 201910 top 4.500 |
  |---|---|---|
  | promedio base + multiclase (probabilidades) | +0,0 M [−4,4; +4,4] | +8,4 M [+2,2; +14,3] |
  | promedio base + multiclase (rankings) | −1,1 M [−5,5; +3,3] | +9,1 M [+3,3; +15,4] |
  | promedio base + multiclase + BR | −4,0 M [−9,9; +2,2] | +3,3 M [−2,2; +9,9] |
  | promedio multiclase + drift | −4,6 M [−9,9; +1,1] | +8,5 M [+2,2; +14,3] |

  El promedio de base y multiclase cumple el criterio con más holgura que la multiclase sola: empata 201909 y gana 201910 con un intervalo que no cruza el 0. Sumar BR empeora. Para la multiclase, el corte top 4.500 también es el mejor de la grilla 3.500–6.000 (sumando 201909 y 201910).
- **Reglas de corte (2026-12-08), con las mismas predicciones de 2019.** Ganancia sumada de 201909 y 201910:

  | regla | base | multiclase | BR |
  |---|---|---|---|
  | top 4.500 (la de hoy) | 555,5 M | 565,4 M | 546,7 M |
  | 3,5 % de los clientes | 558,3 M | 567,1 M | 548,4 M |
  | umbral teórico p > C/(G+C) = 0,025 (= máx. ganancia esperada) | 532,7 M | 558,8 M | 540,4 M |
  | 3 × la suma de las probabilidades | 547,0 M | 529,4 M | 548,9 M |
  | óptimo de cada mes (oráculo, no se puede usar) | 568,1 M | 571,2 M | 565,0 M |

  - Las reglas que usan la probabilidad como si estuviera calibrada (umbral, ganancia esperada, múltiplos de la suma) mandan de más o de menos y pierden contra un número fijo. Los modelos no están calibrados para BAJA_2: su positivo incluye a las BAJA_1, o tienen pesos.
  - Entre una cantidad fija y el oráculo hay 6–13 M en dos meses: la curva es plana cerca del máximo y el corte no es donde está la plata.
  - El 3,5 % le gana a top 4.500 por 2–3 M en 2019, pero en 2020 perdió 13,7 M en 202002 (ADR 0025).
  - **Conclusión:** se mantiene top 4.500 para todas. Lo que puede mover la aguja es el modelo (T8, promedio base + multiclase), no el corte. Una idea que queda sin probar: umbral sobre P(BAJA_2) sola de la multiclase, que sí apunta a la clase que paga (requiere guardar las tres probabilidades).


## T8. Optuna para la multiclase

**Por qué.** La multiclase (`mc_9s`, ADR 0026) usa los hiperparámetros del base, que Optuna eligió para el binario con todas las filas. Con tres clases, las BAJA_1 a medio peso y el 20 % de los CONTINUA, el óptimo seguramente es otro: es la mejora con más potencial de las que quedan (T7).

**Diseño y plan:** `docs/superpowers/specs/2026-12-08-t8-optuna-multiclase-design.md` y `docs/superpowers/plans/2026-12-08-t8-optuna-multiclase.md` (aprobados por el alumno).

**Etapa `fabrica/optuna_multiclase.py`** (armada y probada en local el 2026-12-08):
- **Búsqueda:** 60 trials de Optuna sobre 8 parámetros:
  - los de LightGBM, incluido el learning rate;
  - el peso de las BAJA_1;
  - la fracción de CONTINUA.

  Cada trial usa una semilla, entrena con 201903–08 y corta cuando la ganancia de 201909 deja de mejorar. El trial 0 es la receta de hoy.
- **Desempate:** los 5 mejores que cumplen el límite de tiempo, más la receta de hoy, se re-entrenan con 3 semillas distintas de la de búsqueda. Gana el de mejor ensamble en 201909.
- **Límite de tiempo:** el modelo no puede tardar en puntuar más de 1,3 veces lo que tarda uno de `mc_lgbm@v1` en la misma VM.
- **201910 no entra:** queda para `comparar_2019`.
- **Cortes del spot:** el estudio se guarda en `<datos>/fabrica/optuna_multiclase/estudio.db` después de cada trial y retoma igual que si no se hubiera cortado.
- **Salida:** `resumen.json`, con la receta ganadora, y `trials.csv`.

**Correr:** `make imagen` y después `make entrenar ETAPA=optuna_multiclase MAQUINA=e2-highmem-16` (~8–11 h). Después se pasa a mano la receta ganadora a `referencia/recetas_2019.json` (como `multiclase_optuna`) y se corre `comparar_2019` (~1 h).

**Resultados (2026-12-08, Cloud Batch):**
- **Búsqueda:** 60 trials en ~7 h, todos dentro del límite de tiempo. El corte temprano para en ~400–1.300 rondas.
- **Desempate:** con las semillas nuevas todos bajaron. El mejor de la búsqueda (trial 33, 278,2 M) quedó último en el desempate, con 266,9 M. Ganó el trial 17: 269,4 M contra 267,7 M de la receta de hoy, una diferencia dentro del ruido.
- **Receta ganadora (trial 17):**
  - `num_leaves` 30 (antes 116) y `learning_rate` 0,022 (antes 0,01);
  - 841 rondas;
  - peso de BAJA_1 0,48 y 16 % de CONTINUA, casi los de Emmanuel.
- **`comparar_2019`, 9 semillas, IC 90 %:**
  - Contra `multiclase`: empate. En top 4.500, −1,9 M [−11,0; +6,6] en 201909 y +3,3 M [−4,4; +12,1] en 201910.
  - Contra el base: +15,5 M [+5,5; +25,3] en 201910 (top 4.500) y −6,5 M [−15,4; +3,3] en 201909.
- **Decisión (ADR 0028, aceptado):** `mc_9s` pasa a `mc_lgbm@v2`, con esta receta, 201903–10 y 841 rondas. El motivo es el tiempo, no la ganancia: puntúa en ~0,5 veces el tiempo de v1. Publicado desde Batch (32 min).
- **Medido en la nube (2026-12-09, `simular-nube` 202001–06, todos `ok`):**
  - `puntuar` tardó 128–227 s (antes 224–317) y el mes completo 6:15–13:14.
  - 202006 fue lento en todos los pasos, también en `features`: es ruido de la máquina de Cloud Run.
  - Ganancia real 201911–202004: `mc_9s` 1.331,0 M (con v1 había dado 1.337,6), `base_9s` 1.324,4, `br_9s` 1.321,1 y `base_9s_prop` 1.303,1.
  - La simulación tiene los tiempos nuevos.

## T9. El modelo "target" de Pedro Bosch

**Qué es.** Pedro Bosch subió el 2026-12-08 (`44c8f8a`) un ensamble de 9 LightGBM en `experimentos/target/`: los `trial42_seed*.txt`, su `ensamble.json` y el notebook `LGB_Target_v1_0.ipynb`. Todavía no está en `produccion.yaml`. Según el `ensamble.json`:
- **Target:** BAJA_1 + BAJA_2 + **BAJA_3** contra CONTINUA. Es un binario con una clase que el pipeline no tiene: los que se van a 3 meses. Pesos por clase: BAJA_2 1,0, BAJA_1 0,55, BAJA_3 0,67.
- **Mismo FE que el base:** las 1.514 columnas de `equipo-v2`. No hace falta un FE nuevo.
- **Rondas:** 12.089 por modelo, 11 veces las del base (1.067), con 61 hojas. Es lo que más preocupa: `puntuar` podría pasar del presupuesto de 15 min (ADR 0018).
- **Meses:** Optuna con 201903–05 y validación en 201906. El final está entrenado con 201903–09.
- **Corte:** su propio corte, el 2,68 % de los clientes, elegido en 201906.

**Pasos.**
1. Leer el notebook y anotar las diferencias con el base, un eje por vez (ceteris paribus): target, pesos, params, rondas y corte.
2. Sumar una receta `target` a `referencia/recetas_2019.json`, con un test que la compare con su `ensamble.json`, como hoy `base` y `br`. Para entrenarla, `comparar_2019` necesita armar la clase con BAJA_3. Es un cambio en `comparar_2019.entrenar` (otra forma de `entrenamiento`), no en producción.
3. Medir el tiempo de puntuar un modelo en 201909 (`fabrica/optuna_multiclase.tiempo_puntuar`). Si 9 modelos no entran en el presupuesto, ver con el alumno: menos semillas, menos rondas o un job propio.
4. Con OK del alumno, correr `comparar_2019` en Batch y leer el bootstrap contra el base y contra `multiclase_optuna`, en 201909 y 201910.
5. Si gana o empata y entra en tiempo, escribir un ADR (Propuesto) para sumarla como estrategia: publicar en el catálogo y agregar la línea en `produccion.yaml`.

**Decisiones del alumno.** Si entra como estrategia, con qué corte (el de Pedro o top 4.500) y, si no entra en tiempo, qué se recorta.

**Criterios de aceptación.**
- La receta está en `recetas_2019.json`, con su test.
- La comparación en 2019 está hecha y la decisión anotada acá.
- El tiempo de `puntuar` está medido.
- Avisarle a Pedro Bosch el resultado.

---

## T10. Entradas problemáticas: mes salteado, archivo corrupto, columnas de menos

**Por qué.** En la clase los archivos no van a venir como los de 2019, y el pipeline tiene que responder de forma predecible y explicable. La regla está en el ADR 0008: `validar_entrada` exige solo la clave, el mes y el orden de los meses, y todo lo demás lo arregla `reparar`, que nunca falla. Hay tests unitarios (`tests/test_ledger_validar_reparar.py`), pero falta probarlo de punta a punta en la nube, con el evento real, el ledger, el reporte y la salida.

**Casos a probar** (lo que se espera, según el código de hoy, entre paréntesis):
1. **Llega un mes sin que se haya procesado el anterior.** Por ejemplo, se sube 202003 con 202002 sin procesar. (`validar_entrada` lo rechaza: el mes queda `fallido` con "el último mes procesado es …" y no se escribe `output/`.) Después se sube el mes que faltaba: ¿el salteado se puede reprocesar con `make reprocesar-nube` sin volver a subirlo?
2. **Llega un archivo corrupto.** Hay varias formas: un CSV truncado a la mitad, un gzip roto, un archivo vacío, un separador distinto o basura binaria. (Se espera `fallido` en `validar_entrada` con un error legible. Hay que verificar que ningún caso termine con una salida a medias o con el mes colgado en `en_curso`.)
3. **Un mes al que le faltan columnas.** Puede faltar una columna cualquiera, varias, una que usa mucho el modelo, o justo `numero_de_cliente` o `foto_mes`. (Si faltan la clave o el mes, `fallido`. Si falta cualquier otra columna, `reparar` la completa: el mes sale `ok`, el reporte lo cuenta en "calidad de datos" (`QUE_LLEGO`/`QUE_SE_HIZO`) y se entrega igual.)
4. También vale sumar: columnas de más, un mes repetido (el ledger lo ignora) y filas con el `foto_mes` equivocado.

**Pasos.**
1. Armar los archivos de prueba a partir de `input/` simulado, con un script en `tests/` o en `work/`. Nada de datos al repo.
2. Probar primero en local (`make reset`, `make sembrar` …, `.venv/bin/python -m pipeline.produccion <m>`) y sumar un test por caso que falte en `tests/`.
3. Con OK del alumno, en la nube: `make reset-nube`, subir cada caso con `make subir MES=… ARCHIVO=…`, y mirar `make estado-nube`, `make logs MES=…` y el reporte.
4. Anotar acá, por caso, qué pasó y cómo se recupera el operador. Eso pasa a `docs/OPERACION.md` como guía de problemas.

**Decisiones del alumno.** Si algún caso de hoy no le cierra, por ejemplo que un mes salteado falle en vez de procesarse igual, va un ADR que modifica el 0008.

**Criterios de aceptación.**
- Cada caso está probado en local y en la nube, con el resultado anotado.
- Hay un test automático por caso.
- `docs/OPERACION.md` dice cómo se reconoce y cómo se recupera cada uno.
- Ningún caso deja un mes en `en_curso` ni una salida a medias.

## Pendientes sueltos (no son tareas grandes)

- ~~ADR 0017 (Eventarc sin dead-letter)~~: **aceptado** el 2026-12-05. No se usa dead-letter queue.
- Invitar a Pedro Bosch y Pedro Franz como `owner` del proyecto de GCP, desde la consola.
- Corrida real 202001–06 en la nube (`make simular-nube`): conviene hacerla con el v1 **antes** de T2, para tener la línea de base de tiempos de Cloud Run.
- Avisar al equipo del desvío D9 (sigue pendiente desde la variante 1).
