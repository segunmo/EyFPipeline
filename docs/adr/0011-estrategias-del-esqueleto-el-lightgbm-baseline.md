# 0011. Estrategias del esqueleto: el LightGBM baseline con 6 semillas y con 1

- Estado: Reemplazado por 0019
- Fecha: 2026-11-26
- Decidió: el alumno, a propuesta de Claude (diseño: `docs/superpowers/specs/2026-11-26-pipeline-arquitectura-design.md`)

## Contexto

En esta iteración importa la estructura del pipeline. Los modelos de verdad (entrenados con 2019 y medidos en 2020) vienen después. La consigna pide al menos 2 estrategias.

## Decisión

Los 6 LightGBM del baseline del equipo se suben tal cual al catálogo (`baseline_lgbm@v1`, con las huellas de `referencia/modelos_baseline_equipo_manifiesto.csv`). Estrategias: `baseline_6s` (campeona: el promedio de los 6, top-4.500) y `baseline_1s` (la semilla 1977, top-4.500). El RF + LR de la variante 1 no entra.

## Alternativas descartadas

Usar el RF + LR como segunda estrategia: habría que reentrenarlo y guardarlo, y no aporta a probar la estructura.

## Consecuencias

Es provisorio: estos modelos usan `foto_mes` y `numero_de_cliente` como features (D5), y en 2020 `foto_mes` cae fuera del rango de entrenamiento. Los modelos nuevos los van a reemplazar.
