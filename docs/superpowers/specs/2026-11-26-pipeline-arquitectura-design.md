# Diseño: arquitectura del pipeline productivo (Segunda Competencia)

Fecha: 2026-11-26. Estado: **borrador para aprobar**. Las decisiones aprobadas pasan a `docs/adr/`.

## 1. Intención

Construir el esqueleto productivo de la Segunda Competencia en Google Cloud. El objetivo es que alguien del equipo suba `input/<yyyymm>.csv` (el archivo que entrega el tutor) a un bucket y que, sin que nadie haga nada más, en ≤15 minutos aparezcan `output/churn_<yyyymm>.csv` y el reporte acumulativo actualizado. Todo corre en la nube; la laptop solo se usa para presentar (subir el archivo, mirar los logs, abrir el tablero).

Hoy importa la **arquitectura**: el camino de punta a punta, la forma de bajarlo y levantarlo de nuevo, y un contrato claro para enchufar modelos y estrategias. Los modelos y las estrategias de verdad vienen después, sobre este esqueleto. El diseño tiene que dejar escrito qué se toca cuando se suma una estrategia, se cambia un modelo o se cambian las features (§8).

Para quién: el alumno (Segundo) arma la infraestructura y sabe Terraform y arquitectura cloud (sobre todo AWS). Pedro Bosch y Pedro Franz saben cloud básico y tienen **acceso completo**: tienen que poder operarlo todo (levantar, bajar, reprocesar, entrenar) con comandos documentados y explicarlo en el examen sin LLMs. Los tutores **no tienen cuenta en el proyecto**: le dan el archivo al equipo y uno de los tres lo sube desde su laptop (`make subir MES=202007`). El tablero se muestra desde esa laptop.

## 2. Objetivos, no objetivos, anti-objetivos

**Objetivos**
- Disparo automático: subir el archivo al bucket alcanza para que corra todo.
- Cada mes se procesa **una sola vez**, aunque el evento llegue dos veces.
- ≤15 min medidos desde la subida hasta la salida y el reporte, con el tiempo de cada paso registrado.
- ≥2 estrategias corriendo por mes, una sola recomendación por cliente y las alternativas comparadas en el reporte.
- Reporte acumulativo con las métricas que hay sin clase (drift, distribución de scores, solapamiento entre estrategias, tiempos) y las que aparecen cuando la clase madura dos meses después (ganancia real, AUC, lift).
- La infraestructura se crea y se destruye con Terraform, y un `reset` deja los datos como estaban antes de 202001 para volver a correr la secuencia 202001→202006.
- La fábrica de modelos (entrenamiento) corre en la nube con la misma imagen y escribe en el catálogo.
- El mismo código corre en la laptop contra carpetas locales (para desarrollo y tests), sin GCP.

**No objetivos (por ahora)**
- Modelos buenos: en el esqueleto, las estrategias usan lo que ya existe (§7.4).
- Reentrenar dentro de la corrida mensual: el diseño deja el lugar (§8), pero no se implementa.
- CI/CD, varios ambientes y Terragrunt.

**Anti-objetivos** (cosas que lo harían fracasar aunque funcione)
- Que solo el alumno lo pueda operar o explicar.
- Que un evento duplicado o un reintento produzca dos salidas distintas para el mismo mes, o pise la historia.
- Que entrenamiento y producción calculen las features con código distinto.
- Que un dato de 2020 entre al entrenamiento o a una decisión de modelado.
- Costo fijo alto: nada debería cobrar mientras no corre (salvo el storage).

## 3. Restricciones

- Consigna: `docs/catedra/consigna_pipeline_productivo.md` y `pipeline_competencia_2.html` (entrada `<yyyymm>.csv` con `,` y encabezado, sin clase; salida con `numero_de_cliente`, `probabilidad` y `enviar`).
- Meses (CLAUDE.md, HANDOFF §3): estrategias y modelos solo con 201901–201912. Desde 202001, el crudo solo sirve para generar los CSV de `input/`; lo posterior a 202006 no se toca. 202007–202009 llegan de la cátedra en la clase.
- Determinismo (HANDOFF §6.1): orden de filas fijo, `deterministic=True` + `force_row_wise=True`, semillas desde la configuración, versiones fijadas (`requirements.txt`, Python 3.14.2).
- **Proyecto GCP personal, dentro de los US$300 de la prueba gratuita**, en la región más barata: **`us-central1`** (tier 1 de precios, con Cloud Run, Batch, Workflows y Eventarc disponibles). Hay una alerta de presupuesto en Terraform. Mientras la cuenta esté en prueba gratuita, Compute Engine limita a **8 vCPU simultáneas en total** (lo confirmamos al crear el proyecto): eso acota la VM de la fábrica. Si hace falta más, se pasa la cuenta a pago (los créditos que quedan se conservan) o se usan máquinas de 8 vCPU con más memoria.
- Repo público: ni datos, ni modelos, ni credenciales, ni IDs de proyecto, ni `terraform.tfvars` en git.
- Código simple y comentado con el porqué.

## 4. Enfoques considerados

| Enfoque | Qué es | A favor | En contra |
|---|---|---|---|
| **A. Job de contenedor serverless (elegido)** | GCS → Pub/Sub → Eventarc → Cloud Workflows → Cloud Run Job | Arranca en segundos y no cobra mientras no corre; la cola es explícita; el workflow se ve en la consola; el contenedor también corre local | Tope de 8 vCPU / 32 GiB por tarea (alcanza para puntuar, hay que medirlo); una pieza más (Workflows) porque Eventarc no dispara un Job directamente |
| B. Worker en una VM | Pub/Sub → VM (siempre prendida o MIG 0→1) que corre el script | Es lo que enseña la materia (VM + bucket montado) | Paga siempre, o gasta 1–3 min de arranque de los 15; el SO, la supervisión y los reintentos quedan a cargo nuestro |
| Descartados | Cloud Composer/Airflow, Vertex Pipelines, Cloud Function con todo el pipeline | — | Composer: ~US$300/mes y minutos de arranque. Vertex: demasiado para el examen. Function: límites de memoria y de tiempo |

Decisiones del alumno (2026-11-26): **A**, historia en **Parquet + DuckDB**, **Terraform plano**.
- Parquet + DuckDB en vez de BigQuery o Cloud SQL: el FE del equipo ya es DuckDB, así que entrenamiento y producción comparten un solo código de features (paridad). No cobra en reposo y corre en cualquier lado. BigQuery obligaría a reescribir el FE en su SQL o a copiar datos en cada corrida, y Cloud SQL guarda por filas, lo que no sirve para escanear 150k × 760 columnas.
- Terraform plano en vez de Terragrunt: es un solo proyecto y un solo ambiente, así que la capa DRY de Terragrunt no paga y sería una herramienta más para aprender.

## 5. Arquitectura

```
 laptop de un integrante (el tutor le pasa el archivo)
   │ gcloud storage cp 202007.csv gs://<p>-entrada/input/
   ▼
 [GCS <p>-entrada]  input/<yyyymm>.csv
   │ notificación OBJECT_FINALIZE (prefijo input/)
   ▼
 [Pub/Sub tema "meses-nuevos"] ──(no entregados)──▶ [tema dead-letter]
   │ Eventarc (trigger de Pub/Sub)
   ▼
 [Cloud Workflows "despachar-mes"]
   │ 1. valida el nombre (input/\d{6}\.csv) → si no, termina y loguea
   │ 2. corre el Cloud Run Job con args = [yyyymm] y espera
   │ 3. loguea el resultado (ok / falló / ya procesado)
   ▼
 [Cloud Run Job "produccion"]  imagen de Artifact Registry, 8 vCPU / 32 GiB, 0 reintentos
   python -m pipeline.produccion <yyyymm>
   │ lee/escribe
   ├──▶ [GCS <p>-datos]    historia, clase reconstruida, features, scores, métricas, ledger
   ├──▶ [GCS <p>-modelos]  catálogo (solo lectura para producción)
   └──▶ [GCS <p>-salidas]  output/churn_<yyyymm>.csv, reporte/index.html + CSV

 Fábrica (a mano): Cloud Batch, VM spot, misma imagen
   python -m fabrica.<etapa> ...  ──▶ [GCS <p>-modelos] (y checkpoints en <p>-datos)
```

### 5.1 Buckets (cuatro, separados por permisos)

| Bucket | Qué guarda | Quién escribe | Quién lee | Notas |
|---|---|---|---|---|
| `<p>-entrada` | `input/<yyyymm>.csv` | equipo | job de producción | dispara la notificación |
| `<p>-datos` | historia y estado (layout abajo) | job de producción, fábrica | ídem | la "base de datos" |
| `<p>-modelos` | catálogo de modelos | fábrica | job de producción (solo lectura) | versionado de objetos y `prevent_destroy`: entrenar cuesta horas |
| `<p>-salidas` | `output/`, `reporte/` | job de producción | equipo | lo que se muestra |

`<p>` es un prefijo configurable (por ejemplo, el ID del proyecto). Separar los buckets deja claro qué es cada cosa, permite que cada service account toque solo lo suyo (el job de producción solo lee `modelos`) y permite destruir y recrear todo menos los modelos.

Layout de `<p>-datos` (Parquet particionado por mes, estilo Hive, para que DuckDB lea solo lo necesario):
```
historia/crudo/foto_mes=YYYYMM/data.parquet      # crudo validado: 2019 sembrado + cada mes de input
historia/clase/foto_mes=YYYYMM/data.parquet      # clase_ternaria reconstruida, se completa cuando llegan t+1 y t+2
historia/features/v=<fe_version>/foto_mes=YYYYMM/data.parquet   # features en caché por versión de FE
scores/foto_mes=YYYYMM/estrategia=<id>/data.parquet             # el score de CADA estrategia, no solo la elegida
metricas/<tabla>.parquet                          # tablas del reporte (una fila por mes × estrategia, etc.)
ledger/<yyyymm>.json                              # el registro de "procesado una vez" (§5.3)
corridas/<yyyymm>/<timestamp>.json                # tiempos por paso, versiones, huellas de la salida
```

Layout de `<p>-modelos`:
```
catalogo/<modelo_id>/<version>/
    manifest.json      # meses de ajuste, fe_version, features, params, semillas, sha256 de cada archivo, commit de git, corte
    *.txt / *.joblib   # los artefactos
```

### 5.2 El orquestador del mes (dentro del job)

`pipeline/produccion.py` es un script con pasos explícitos, en orden y sin framework. Cada paso es una función que recibe y devuelve objetos simples, se cronometra y deja una línea de log. Si un paso falla, el mes queda marcado como fallido y no se escribe la salida.

| # | Paso | Qué hace |
|---|---|---|
| 0 | `reclamar` | toma el ledger del mes (§5.3); si ya estaba procesado, termina sin error |
| 1 | `validar_entrada` | esquema contra el esperado (columnas, tipos), sin columna de clase, `foto_mes` igual al nombre del archivo, clave única, mes = el siguiente al último procesado |
| 2 | `agregar_historia` | escribe `historia/crudo/foto_mes=<m>` (sobrescribe el mismo mes: es idempotente) |
| 3 | `reconstruir_clase` | con el mes nuevo ya se sabe BAJA_1 de m−1 y BAJA_2/CONTINUA de m−2: actualiza `historia/clase` |
| 4 | `features` | calcula las features del mes con el **mismo módulo** que usa la fábrica (lee m−2…m de la historia) |
| 5 | `drift` | PSI del mes contra la referencia de entrenamiento y contra m−1, nulos y rangos por variable |
| 6 | `puntuar` | corre cada estrategia activa → `scores/foto_mes=<m>/estrategia=<id>` |
| 7 | `elegir` | la estrategia campeona define `probabilidad` y `enviar` → `output/churn_<m>.csv` (más columnas opcionales: `estrategia`, `ranking`) |
| 8 | `madurar` | para los meses cuya clase ya se completó, calcula la ganancia real, el AUC y la curva de cada estrategia |
| 9 | `reporte` | reescribe las tablas de `metricas/` y `reporte/index.html` desde cero, con todos los meses |
| 10 | `cerrar` | marca el ledger como `ok` y escribe `corridas/<m>/...json` |

Corre igual local o en la nube. Un único módulo de I/O (`comun/almacen.py`) resuelve las rutas a `gs://` o a carpetas locales según la configuración (variables de entorno), y DuckDB lee `gs://` con su extensión `httpfs` y las credenciales del service account.

### 5.3 "Cada archivo se procesa una sola vez"

Pub/Sub entrega *al menos* una vez, así que la garantía está en el paso `reclamar`. Crea `ledger/<m>.json` con la precondición `ifGenerationMatch=0`, que GCS evalúa de forma atómica: si el objeto ya existe, la escritura falla con 412 y el job termina sin hacer nada. El ledger registra el estado (`en_curso`, `ok`, `fallido`), la hora y el objeto de entrada (con su generación).
- Un `fallido` no se reintenta solo. Se reprocesa a mano con `make reprocesar MES=<m>`, que borra el ledger y vuelve a lanzar el job. Así, que algo se procese dos veces es siempre una decisión de alguien.
- La garantía vive en Python, no en el workflow, para que también se cumpla en las corridas locales y se pueda testear.

### 5.4 El tiempo (≤15 min)

El presupuesto empieza al subir el archivo: la notificación, Eventarc y Workflows tardan segundos; el arranque del job (bajar la imagen, de unos 600 MB) unos 10–40 s. Lo demás es nuestro. El job usa un timeout de 30 min, **no de 15**: si cortara a los 15 no quedaría nada que mirar. Cada corrida registra el tiempo total (desde la hora de creación del objeto de entrada hasta `cerrar`) y el de cada paso, y el reporte avisa si se pasó de 15.

### 5.5 Reporte

El reporte es un `index.html` estático, regenerado entero en cada corrida, con gráficos PNG de matplotlib embebidos y tablas. Las mismas tablas van como CSV al lado (la consigna dice que un Excel puede tener la nota máxima). Contenido inicial:
- **Operación:** meses procesados, tiempo por paso y total contra los 15 min, versión de cada modelo y de las features.
- **Datos:** filas, clientes nuevos y perdidos, nulos, PSI de las variables con más drift (contra entrenamiento y contra el mes anterior).
- **Scores, sin clase:** distribución por estrategia, cantidad de envíos, solapamiento del top-N entre estrategias (Jaccard).
- **Con clase madura (m−2):** ganancia real al corte de cada estrategia, curva de ganancia, AUC y lift, y la evolución mes a mes. Es lo que mira quien decide si reentrenar.

Acceso: los tres del equipo lo abren con la URL autenticada de la consola (`storage.cloud.google.com/...`) o con `make tablero`, que lo baja y lo abre en la laptop. Nada es público. Los tutores lo ven en la laptop durante la clase.

### 5.6 Fábrica de modelos (entrenamiento)

Usa la misma imagen y otro entrypoint (`python -m fabrica.<etapa>`). Se lanza a mano con `make entrenar ETAPA=...`, que manda un job de Cloud Batch a una VM spot (el tamaño de máquina es un parámetro). Las etapas son idempotentes y dejan checkpoints en `<p>-datos/fabrica/`, así que si se interrumpe la spot, Batch reintenta la tarea y la etapa retoma donde estaba. La base SQLite de Optuna vive en el disco local y se copia al bucket después de cada trial (SQLite sobre gcsfuse no es confiable). La salida es una versión nueva en el catálogo con su `manifest.json`. Las etapas en sí (armado, FE, BO, final, evaluación) son trabajo posterior. Este diseño fija solo el contrato: imagen, entrypoint, dónde escribe y qué manifiesto deja.

### 5.7 Siembra de datos y simulación de `input/`

`make sembrar` corre un script de una sola vez (local o como job) que, desde `data/competencia_02_crudo.csv.gz`:
1. arma `historia/crudo` de 201901–201912 y `historia/clase` (reconstruida y verificada contra `target_y_filas_por_mes.csv`);
2. genera `input/202001.csv` … `input/202006.csv` **sin clase**, en una carpeta local o en un prefijo de staging, **no** en `input/`, para que subirlos sea un acto explícito.

La guarda de meses gana un uso nuevo (`produccion`): el script de siembra se niega a escribir en la historia algo posterior a 201912 y a generar algo posterior a 202006. Los meses de 2020 entran a la historia solo por el camino de `input/`.

## 6. Infraestructura como código

`infra/terraform/` (Terraform plano, un solo estado, backend en GCS):
- `bootstrap/`: crea el bucket del tfstate y habilita las APIs. Se aplica una sola vez, con estado local.
- `main/`: los 4 buckets, la notificación a Pub/Sub, los temas (principal y dead-letter), el trigger de Eventarc, el workflow, el Cloud Run Job, Artifact Registry, los service accounts con permisos mínimos (uno por pieza: job, workflow, fábrica), el rol `roles/owner` del proyecto para los tres integrantes (hace falta para aplicar Terraform, que gestiona IAM) y una alerta de presupuesto (50/90/100 % de un monto configurable).
- Variables en `terraform.tfvars` (en `.gitignore`), con un `terraform.tfvars.example` versionado: proyecto, región (por defecto `us-central1`), prefijo, emails de los integrantes, monto del presupuesto.

Imagen: `make imagen` la construye con `gcloud builds submit` (Cloud Build construye en linux/amd64; la Mac M4 es arm64 y armar la imagen ahí invita a diferencias). La imagen fija Python 3.14.2 y `requirements.txt`.

### 6.1 Bajar y levantar

| Comando | Qué hace | Qué no toca |
|---|---|---|
| `make reset` | borra la historia y las features desde 202001, `scores/`, `metricas/`, `ledger/`, `corridas/`, `output/`, `reporte/` y `input/` | 2019 sembrado, modelos |
| `make destruir` | `terraform destroy` (los buckets de datos, entrada y salidas tienen `force_destroy`) | el bucket de modelos (`prevent_destroy`) y el tfstate |
| `make levantar` | `terraform apply` + `make imagen` + `make sembrar` | — |
| `make simular DESDE=202001 HASTA=202006` | sube los CSV de a uno y espera cada `ok` antes del siguiente | — |

## 7. Contrato para estrategias y modelos

### 7.1 Estrategia

Una estrategia es la unidad que compara el reporte: uno o más modelos del catálogo, una forma de combinarlos y una regla de corte. Cada una es un módulo en `pipeline/estrategias/<id>.py` con dos funciones:
```python
def puntuar(features: pd.DataFrame, artefactos: dict) -> np.ndarray   # probabilidad por fila, mismo orden
def cortar(probabilidad: np.ndarray) -> np.ndarray                     # enviar 0/1
```

### 7.2 Configuración de producción

`pipeline/produccion.yaml`, versionada en git y empaquetada en la imagen:
```yaml
campeona: baseline_6s
estrategias:
  baseline_6s:  {modulo: promedio_lgbm, modelos: [baseline_lgbm@v1], corte: {tipo: top_n, n: 4500}}
  hibrido_rf_lr: {modulo: hibrido, modelos: [v1_rf109_lr@v1],   corte: {tipo: top_n, n: 4000}}
```
Cambiar la campeona o sumar una estrategia es un commit y `make imagen`, así queda registrado en git qué corrió cada mes.

### 7.3 Chequeos al cargar

Producción se niega a usar un modelo cuyo `manifest.json` no coincida con la imagen: sha256 distinto, `fe_version` distinta de la del módulo de features actual, o meses de ajuste fuera de 2019. Así se evita la falla silenciosa de las slides ("si una feature se calcula distinto en producción, el modelo no avisa").

### 7.4 Estrategias del esqueleto

Son provisorias: el equipo las va a reemplazar por modelos entrenados con 2019 y medidos sobre 2020, como pide la consigna. Para probar la tubería alcanzan las dos que ya existen:
1. `baseline_6s`: los 6 LightGBM del baseline (`data/modelos_baseline_equipo/`), promediados, top-4.500.
2. `hibrido_rf_lr`: el brazo A de la variante 1 (RF-109 hojas + LR), que hay que **guardar**: `final.py` hoy no persiste los modelos.

Riesgo conocido: los dos usan `foto_mes` y `numero_de_cliente` como features (D5). En 2020, `foto_mes` cae fuera del rango de entrenamiento y LightGBM lo trata como el último mes. Para el esqueleto sirve; para los modelos de verdad, sacarlos es lo primero de §8.

## 8. Cómo evoluciona (qué se toca en cada caso)

| Cambio | Qué se toca | Qué no |
|---|---|---|
| Sumar una estrategia con modelos que ya existen | un módulo en `pipeline/estrategias/` + una entrada en `produccion.yaml` + `make imagen` | infra, fábrica, reporte (el reporte itera las estrategias) |
| Cambiar la campeona o el corte | una línea de `produccion.yaml` | todo lo demás |
| Modelo nuevo con las mismas features | `make entrenar` → versión nueva en el catálogo → subir la versión en `produccion.yaml` | código de producción |
| Features nuevas | el módulo de features compartido (`comun/features.py`) + subir `fe_version` → reentrenar todo lo que lo use (§7.3 lo obliga) → recalcular la caché | infra |
| Sacar `foto_mes` / `numero_de_cliente` (D5) | es una "feature nueva": va por la fila de arriba | — |
| Recalibrar o ajustar el corte con meses ya madurados | un paso dentro de la estrategia que lee `historia/clase`; cuenta para los 15 min | infra |
| Reentrenar dentro del mes | un paso opcional `reentrenar` antes de `puntuar`, con presupuesto de tiempo propio; si no entra, más CPU en el job (variable de Terraform) o volver a la fábrica | resto del pipeline |
| Escalar (más estrategias, más filas) | `cpu`/`memoria` del job en Terraform; si no alcanza, estrategias en tareas paralelas del mismo job | código de pasos |

## 9. Pruebas

1. **Unitarias** (pytest, local): ledger (la segunda reclamación falla), guarda de meses del uso `produccion`, reconstrucción de la clase contra los conteos, paridad de features (el módulo nuevo contra `data/features/competencia_02_202006_fe.parquet` en 2019), chequeos del manifiesto.
2. **Punta a punta local:** `make simular` contra carpetas locales, 202001→202006, con tiempos.
3. **Punta a punta en la nube:** lo mismo subiendo a `<p>-entrada`; medir la latencia del evento y el total por mes.
4. **Idempotencia:** volver a subir 202003 → el ledger lo frena y las salidas no cambian.
5. **Determinismo:** dos secuencias completas (con `make reset` en el medio) dan las mismas huellas de `output/` y `scores/`.
6. **Bajar y levantar:** `make destruir` + `make levantar` + `make simular` desde cero.

## 10. Decisiones tomadas por Claude (a revisar por el alumno)

- **Correcciones del FE en 2020.** Las reglas por mes del FE del equipo se aplican solo en los meses en que están definidas (todos de 2019). El cambio de signo de `mactivos_margen`, que el FE aplica en todos los meses, se aplica también en 2020. No se inventan reglas nuevas: si aparece un mes roto (ceros masivos, una variable vacía), el paso `drift` lo marca en el reporte y la corrección se decide a mano, como `fe_version` nueva. Va como ADR, y como `DESVÍO` si se aparta del FE del equipo (que excluye 2020 entero).
- **Validación de los archivos de la clase (202007–09).** No sabemos si vienen idénticos al crudo. Hay que fallar ante lo que rompe en silencio (clave duplicada o nula, `foto_mes` distinto del nombre, mes que no sigue al último procesado, faltan columnas que usa algún modelo, tipos que no se pueden convertir) y tolerar lo cosmético (orden de columnas, columnas de más, codificación de nulos), dejándolo anotado en el reporte. `make reprocesar` acepta `--forzar-secuencia` para el caso extremo.
- **Modelos del `hibrido_rf_lr`.** Se reentrenan con la misma configuración del final de la variante 1 (brazo A, 201903–08, las 6 semillas), y esta vez se guardan con manifiesto. Así el score de producción es el mismo modelo que se midió en 201910.
- **El ledger en Python y no en Workflows** (§5.3), y **timeout de 30 min** (§5.4).

## 11. Lo que queda para quien construye

- Nombres concretos de recursos, módulos internos y helpers.
- Cómo se dibujan los gráficos del reporte y el estilo del HTML.
- La lista exacta de variables para el PSI y la referencia de drift (sugerido: 201912, el último mes de la historia sembrada).
- Si `make simular` vive en el Makefile o en un script de Python (tiene que poder correrlo cualquiera del equipo).
- Tamaño de máquina de la fábrica y de Batch.
