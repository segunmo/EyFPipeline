# EyFPipeline

Repo del equipo para la Segunda Competencia de Data Mining en Economía y Finanzas (DMEyF 2026, UBA). Tiene dos partes:

- **Pipeline productivo.** Una fábrica de modelos que entrena offline en Google Cloud y un pipeline de producción que procesa cada mes nuevo (`input/<yyyymm>.csv` → `output/churn_<yyyymm>.csv` + reporte) en menos de 15 minutos.
- **Experimento Colaborativo.** ¿Las features supervisadas sacadas de un Random Forest mejoran al LightGBM baseline?

**Estado:** en armado. Todavía no hay código; el plan está en [HANDOFF.md](HANDOFF.md).

## Estructura

```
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

## Reglas para quienes contribuyen
- Nunca commitear datos, modelos, credenciales de GCP ni tokens: el repo es público.
- Un experimento = un archivo de configuración que cambia una sola cosa respecto del baseline.
- Para entrenar y decidir se usan solo los meses de 2019.
