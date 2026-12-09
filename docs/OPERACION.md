# Operación del pipeline en la nube

Guía para cualquiera de los tres integrantes. Todo se hace desde la raíz del repo con `make`. Arquitectura y decisiones: [docs/adr/](adr/README.md).

```
make subir MES=202007 → gs://<prefijo>-entrada/input/202007.csv
  → Pub/Sub "meses-nuevos" → Eventarc → workflow "despachar-mes" → Cloud Run Job "produccion"
  → gs://<prefijo>-salidas/output/churn_202007.csv + reporte/index.html
```

## 1. Una sola vez por laptop

1. Instalar `gcloud` (https://cloud.google.com/sdk/docs/install) y `terraform` (`brew install hashicorp/tap/terraform`).
2. `gcloud auth login` y `gcloud auth application-default login`, con la cuenta que tiene `owner` en el proyecto.
3. `gcloud config set project <id-del-proyecto>`.
4. Copiar `infra/terraform/bootstrap/terraform.tfvars.example` y `infra/terraform/main/terraform.tfvars.example` a `terraform.tfvars` en cada carpeta y completarlos. Están en `.gitignore`: **no se commitean**.
5. `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`. Para sembrar hace falta, además, el crudo en `data/competencia_02_crudo.csv.gz`. Los modelos de producción vienen en el repo (`experimentos/base/`).
6. `make chequear` tiene que decir `ok`.
7. `make tf-init`, si la infraestructura ya existe (otro integrante la levantó).

## 2. Comandos

Solo leen:

| Comando | Qué hace |
|---|---|
| `make chequear` | herramientas, credenciales y tfvars |
| `make plan` | qué cambiaría Terraform, sin cambiar nada |
| `make estado-nube` | una línea por mes: `ok`, `fallido` (con el paso y el error) o `en_curso` (con la hora de inicio) |
| `make tablero-nube` | baja las dos versiones del reporte y las abre: la actual (`reporte/index.html`) y la nueva (`reporte/nueva/index.html`), hasta que el equipo elija (ADR 0027) |
| `make logs MES=202003` | las líneas del job para ese mes |

Crean, cambian o borran cosas en el proyecto:

| Comando | Qué hace |
|---|---|
| `make levantar` | bootstrap, registry, imagen, el resto de la infra, la siembra de 2019 y los modelos (base y Bayesian Ridge) |
| `make imagen` | construye la imagen con Cloud Build y hace que el job la use. Va **después de cada cambio de código**: Cloud Run fija la imagen al desplegar |
| `make subir MES=202007 [ARCHIVO=ruta.csv]` | sube el mes y **dispara el pipeline** |
| `make retroactivo-nube` | puntúa 201911 y 201912 para que el reporte los mida (ADR 0022), en el job de Cloud Run (ADR 0024; necesita `make imagen` al día). Una vez, antes de cargar 202001 y después de cada `reset-nube` |
| `make simular-nube` | sube 202001 → 202006 de a uno, espera el `ok` de cada uno y frena en el primero que no termina bien |
| `make reprocesar-nube MES=202003` | libera el ledger y relanza el job (sin volver a subir el archivo) |
| `make publicar-br-nube` | publica `br_lgbm@v1` (los 9 LightGBM y el imputador de `experimentos/bayesian_ridge/`, ADR 0023) en el bucket de modelos. Una sola vez; `make levantar` ya lo hace |
| `make entrenar ETAPA=entrenar_multiclase MAQUINA=e2-highmem-16` | entrena en Cloud Batch los 9 LightGBM multiclase y publica `mc_lgbm@v2` (la alternativa `mc_9s`, ADR 0026 y 0028; `--version v1` es la receta anterior). Una sola vez, menos de 1 h; si el spot corta, retoma desde la última semilla. `make levantar` NO lo hace |
| `make reset-nube` | vuelve los datos a 2019 (borra todo lo de 2020, también la historia imputada de 2020; no toca los modelos) |
| `make destruir` | borra toda la infra menos el bucket de modelos y el estado de Terraform |
| `make entrenar ETAPA=<etapa>` | un job de Cloud Batch en una VM spot, con la misma imagen |

## 3. Si algo sale mal

- **El mes quedó `fallido`.** `make estado-nube` dice en qué paso y con qué error, y `make logs MES=<m>` muestra el stack. Se corrige la causa (y `make imagen` si fue código) y después `make reprocesar-nube MES=<m>`.
- **El mes quedó `en_curso` y no avanza** (el job murió por timeout, memoria o un kill). `make reprocesar-nube MES=<m>`.
- **Subí un archivo con otro nombre** (`notas.txt`, `202007 (1).csv`). El workflow lo ignora y lo deja en su log. No corre nada.
- **Subí dos veces el mismo mes.** El segundo job ve el ledger y termina sin hacer nada (ADR 0004). Si el archivo nuevo es una corrección, `make reprocesar-nube`.
- **Un mes tardó más de 15 min.** El reporte lo marca `SUPERA 15 MIN` (y `SIN MARGEN` desde los 12). La sección Tiempos dice cuál fue el paso más lento. La salida es válida: no hay que reprocesar.
- **Llegaron variables rotas** (una columna que falta, toda en cero, vacía, con texto o de más). El mes no falla: `reparar` la deja en nulo, o la descarta si está de más. La sección Calidad de datos dice cuáles fueron y qué hizo cada estrategia con ellas. Si el origen manda el archivo corregido, se sube y se corre `make reprocesar-nube MES=<m>`.
- **`CALIDAD DE DATOS` en rojo** (10 o más variables rotas y los scores corridos). La salida existe, pero es poco confiable: pedir el archivo corregido y reprocesar.
- **Llegó un mes salteado** (202008 sin 202007). Falla en `validar_entrada`, sin escribir salida. Se procesa el que falta y después `make reprocesar-nube MES=202008`.
- **El archivo no trae `numero_de_cliente`, tiene clientes repetidos, trae la clase u otro `foto_mes`.** Falla en `validar_entrada`: seguir daría un resultado equivocado. Hay que pedir otro archivo, subirlo y reprocesar.
- **Baja el AUC, hay `DRIFT REAL` o `EVALUAR REENTRENO`.** No se toca nada en el momento. El anexo B del reporte muestra las tres señales y dice si conviene evaluar un reentreno.
- **`POSIBLE ROTURA PARCIAL`.** Una variable cambió fuerte el mismo mes en que otras de su familia llegaron rotas. El dato no se tocó: preguntar por ella al pedir el archivo corregido.
- **`HISTORIA ROTA`.** El mes llegó bien, pero sus features miran un mes anterior roto. La salida es válida. Se arregla reprocesando el mes roto y los siguientes.
- **El reporte nuevo dice `NO DISPONIBLE`, o no se actualizó.** No se pudo calcular una de sus tablas. Los envíos del mes son válidos: no hay que reprocesar por eso.
- **Hay que cambiar la campeona, el corte o sumar una estrategia.** Se edita `pipeline/produccion.yaml` y se corre `make imagen`. Vale desde el mes siguiente.
- **Falla `imputar` con "no coincide con el sha256"** o **"no existe en el catálogo" para `br_lgbm@v1`**. Falta publicar el modelo (`make publicar-br-nube`) o el imputador del bucket no es el revisado. Si no hay tiempo de arreglarlo, sacar `br_9s` de `produccion.yaml` y `make imagen`: el base no lo necesita.
- **Falla `puntuar` con "no existe en el catálogo" para `mc_lgbm@v2`**. Falta entrenar la multiclase (`make entrenar ETAPA=entrenar_multiclase MAQUINA=e2-highmem-16`). Si no hay tiempo, sacar `mc_9s` de `produccion.yaml` y `make imagen`.
- **Dos corridas dan huellas distintas.** Comparalas dentro de la misma plataforma: la nube (linux/amd64) y una Mac (arm64) difieren un poco en `hist_pendiente`, y eso es esperado (ADR 0021). `metricas/huellas_fe/foto_mes=<m>/<fe>.json` (una por FE) tiene el sha256 de cada columna de las features y dice en cuáles está la diferencia.

En local es lo mismo, con los comandos sin `-nube`.

## 4. La clase, paso a paso

**Tiempos esperados** (medidos en Cloud Run el 2026-12-05, `make simular-nube` 202001–06, ADR 0020):

| Tramo | Cuánto | Comentario |
|---|---|---|
| Espera: subida → arranque del job | 30 s – 2,5 min | Eventarc + workflow + arranque del contenedor. Varía mucho de un mes a otro |
| `features` | 1 – 2 min | crece ~10 s por cada mes de historia (todos los meses desde 201901) |
| `puntuar` | ~1 min | los 9 LightGBM de `base_lgbm@v1` |
| Resto de los pasos | ~20 s | |
| **Total por mes** | **3,5 – 5 min** (estimado 5–6 min en 202009) | el margen es de 12 min y el límite, de 15 |

**Con `br_9s` (ADR 0023) los tiempos son otros.** Medido en Cloud Run el 2026-12-06 (`make simular-nube` 202001–06, T6):

| Tramo | Cuánto | Comentario |
|---|---|---|
| Espera: subida → arranque del job | 1 – 2,5 min | igual que antes |
| `imputar` | ~20–40 s | la primera vez que corre (202001), ~2 min: imputa también 2019 |
| `features` | 2 – 4 min | dos FE (base y Bayesian Ridge) |
| `puntuar` | 1,5 – 2,5 min | 18 modelos |
| **Total por mes** | **6 – 9,5 min** (estimado ~11 min en 202009) | el margen es de 12 min y el límite, de 15 |

Con estos tiempos, en la clase el `ok` llega cerca del minuto 9. Si un mes pasa los 12 min, el reporte lo marca `SIN MARGEN`: no hay que hacer nada en el momento, pero hay que avisar y revisar T6 (lo natural es dejar en producción solo el FE de la campeona).

**Antes de la clase (el día anterior):**
1. El corte de envíos está definido (Q3 cerrada, ADR 0025): `base_9s`, `br_9s` y `mc_9s` (ADR 0026) top 4.500, `base_9s_prop` el 3,5 % de los clientes. Si alguien vuelve a marcar un corte `provisorio: true`, el reporte lo muestra en el recuadro `PENDIENTE`.
2. Cada cambio de código o de `produccion.yaml` está desplegado: `make imagen`.
3. `make estado-nube` muestra 202001–202006 `ok`. Si falta alguno, 202007 no puede entrar: `validar_entrada` exige que cada mes siga al último `ok`.
4. `make tablero-nube` abre el reporte sin errores.

**Durante la clase, por cada mes (202007, después 202008, después 202009):**
1. El tutor pasa el archivo → `make subir MES=202007 ARCHIVO=<ruta>`. El reloj de 15 min arranca ahí.
2. Entre 30 s y 2,5 min después arranca el job. Se sigue con `make logs MES=202007` o en la consola: Cloud Run → Jobs → produccion. Cada paso deja una línea `[202007] <paso> <segundos>s`.
3. Al minuto ~9 (~5 sin `br_9s`): `make estado-nube` tiene que decir `202007 ok`. Mostrar `make tablero-nube`: la salida está en `gs://<prefijo>-salidas/output/churn_202007.csv`.
4. **Recién con el `ok`** se sube el mes siguiente. Si se sube antes, el job del mes siguiente falla en `validar_entrada` (todavía no hay un `ok` del mes anterior) y después hay que reprocesarlo.

**Si un mes se complica:**
- **Va por el minuto 10 y no terminó:** `make logs MES=<m>` dice en qué paso está. Si está en `features` o `puntuar`, esperar: el timeout del job es de 30 min (red de seguridad, ADR 0018).
- **Quedó `fallido`:** `make estado-nube` dice el paso y el error. Si es de datos (un archivo raro que `reparar` no cubre), se corrige, `make imagen` y `make reprocesar-nube MES=<m>`. El tiempo del reproceso mide solo el job: la demora cuenta igual para la consigna, así que conviene avisarle al tutor.
- **El job no arrancó a los 3 min:** en la consola, Workflows → despachar-mes muestra si el evento llegó. Si el nombre del archivo no era `input/<yyyymm>.csv`, el workflow lo ignoró: volver a subirlo con `make subir`, que siempre pone el nombre correcto.
- **Resultados con clase:** la ganancia de un mes se mide dos cargas después. Con 202007 aparece la de 202005; con 202008, la de 202006; con 202009, la de 202007. La de 202008 y 202009 todavía no se puede medir. 201911 y 201912 se miden si antes se corrió `make retroactivo-nube` (ADR 0022).
