# EyFPipeline

Repo del equipo para la Segunda Competencia de Data Mining en Economía y Finanzas (DMEyF 2026, UBA). Tiene dos partes:

- **Pipeline productivo.** Una fábrica de modelos que entrena offline en Google Cloud y un pipeline de producción que procesa cada mes nuevo (`input/<yyyymm>.csv` → `output/churn_<yyyymm>.csv` + reporte) dentro de 15 minutos por mes (medido en la nube: 3,5–5 min).
- **Experimento Colaborativo.** ¿Las features supervisadas sacadas de un Random Forest mejoran al LightGBM baseline?

**Estado:** el pipeline de producción corre local de punta a punta (parte 1). La nube (Terraform, eventos) es la parte 2. Arquitectura con diagramas: [docs/arquitectura.md](docs/arquitectura.md); simulación animada (se abre con doble clic): [docs/simulacion/pipeline.html](docs/simulacion/pipeline.html); decisiones: [docs/adr/](docs/adr/README.md); operación en la nube: [docs/OPERACION.md](docs/OPERACION.md). Estado detallado: [HANDOFF.md](HANDOFF.md).

## Estructura

```
comun/             código compartido: almacenes, meses, clase, features (FE del equipo y FE Bayesian Ridge), catálogo, ganancia
pipeline/          producción: orquestador del mes, ledger, validar, reparar, estrategias, drift, reporte
fabrica/           entrenamiento offline: publicar los modelos de experimentos/, comparar candidatos en 2019, entrenar la multiclase y buscar su receta con Optuna
docs/adr/          decisiones de arquitectura (leerlas antes de cambiar el pipeline)
docs/DESVIOS_BASELINE.md  diferencias entre las notas de la cátedra y nuestro baseline (gana el nuestro)
docs/catedra/      consignas de la cátedra (baseline del colaborativo, pipeline productivo)
docs/equipo/       diseño experimental y slides del equipo
docs/referencias/  lecturas de apoyo (paper de Facebook 2014)
docs/baseline/     notebook baseline del equipo (grupo control del colaborativo)
referencia/        feature engineering con DuckDB que ya usó el equipo
data/              dataset crudo y features (fuera de git)
```

## Datos
`data/competencia_02_crudo.csv.gz` (201901–202108, sin clase) no se versiona. Cada integrante lo baja a su `data/` local o lo lee desde el bucket.

## Pipeline productivo: correrlo local

Requisitos: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt` y el crudo en `data/competencia_02_crudo.csv.gz`. Los modelos de producción ya vienen en el repo: los del base en `experimentos/base/` (ADR 0019) y los de Bayesian Ridge en `experimentos/bayesian_ridge/` (ADR 0023). Hay que publicar los dos: `produccion.yaml` tiene estrategias de ambos. La alternativa multiclase (`mc_9s`, ADR 0026 y 0028) no viene en el repo: sus modelos se entrenan con `make entrenar-multiclase` (o, en la nube, con `make entrenar ETAPA=entrenar_multiclase MAQUINA=e2-highmem-16`). Si no se entrenan, los meses fallan en `puntuar`; para probar sin ella, se comenta su línea en `produccion.yaml`.

En orden:

| Comando | Qué hace | Tarda |
|---|---|---|
| `make test` | tests rápidos, sin datos | ~20 s |
| `make sembrar` | historia 2019 en `work/local/datos` + `work/simulacion/input/202001..06.csv` | ~1 min |
| `make publicar-base` | los 9 LightGBM de `experimentos/base/` al catálogo (`base_lgbm@v1`), verificando sus sha256 y sus features | segundos |
| `make publicar-br` | los 9 LightGBM y el imputador de `experimentos/bayesian_ridge/` (`br_lgbm@v1`, la estrategia retadora `br_9s`, ADR 0023) | segundos |
| `make entrenar-multiclase` | entrena los 9 LightGBM multiclase con 201903–201910 y los publica (`mc_lgbm@v2`, la alternativa `mc_9s`, ADR 0026 y 0028). Necesita ~32 GB de RAM | <1 h |
| `make retroactivo` | puntúa 201911 y 201912 para que el reporte los mida (una vez, antes de `simular` y después de cada `reset`; ADR 0022) | ~3 min por mes |
| `make simular` | procesa 202001 → 202006 de a uno | 5–7 min por mes (M4, con los dos FE de las estrategias; crece con la historia) |
| `make estado` | qué meses están `ok`, `fallido` o en curso, y cuánto tardaron | — |
| `make tablero` | abre las dos versiones del reporte: `work/local/salidas/reporte/index.html` (actual) y `reporte/nueva/index.html` (nueva, ADR 0027) | — |
| `make reprocesar MES=202003` | libera el ledger del mes y lo vuelve a correr | 2–3,5 min |
| `make reset` | vuelve a 2019 (borra todo lo de 2020; no toca modelos) | segundos |

Qué mirar: la salida de cada mes está en `work/local/salidas/output/churn_<yyyymm>.csv` (`numero_de_cliente, probabilidad, enviar, estrategia, ranking`). En el reporte, "Operación" muestra cuánto del presupuesto de 15 min usó cada mes y marca `SIN MARGEN` (más de 12 min) o `SUPERA 15 MIN`; arriba de todo, un recuadro `PENDIENTE` muestra lo que falta decidir (hoy, el corte de envíos); "Datos" muestra lo que arregló `reparar` y el drift, y "Resultados con clase" muestra la ganancia real de cada estrategia cuando la clase ya maduró, dos meses después.

Para correr un mes a mano: `.venv/bin/python -m pipeline.produccion 202001`. El archivo tiene que estar en `work/local/entrada/input/202001.csv`. Cada mes se procesa una sola vez: si ya está `ok`, no hace nada.

Si un mes quedó `fallido`, o `en_curso` y no avanza (el proceso murió: Ctrl-C, timeout, falta de memoria), `make estado` lo muestra con su hora de inicio y `make reprocesar MES=<yyyymm>` lo vuelve a correr. `make simular` frena en el primer mes que no termina `ok`. El tiempo de un mes reprocesado mide solo el job, no el tiempo desde la subida original.

## Reglas para quienes contribuyen
- Nunca commitear datos, modelos, credenciales de GCP ni tokens: el repo es público.
- Un experimento = un archivo de configuración que cambia una sola cosa respecto del baseline.
- Para entrenar y decidir se usan solo los meses de 2019.
