# Desvíos del baseline: notas de la cátedra vs. baseline del equipo

**Regla del equipo:** cuando el baseline del equipo (`docs/baseline/modelo_baseline.ipynb`) difiere de las notas de la cátedra (`docs/catedra/notas_baseline_colaborativo.md`), **se mantiene el del equipo** y la diferencia se anota acá. Las notas dicen que el baseline "es una referencia" y que cada experimento lo puede adaptar.

Este archivo sirve para:
- Tener a mano las diferencias para el video y para la charla con el tutor (sección "Limitaciones" o "Diseño").
- Que nadie las "corrija" sin querer al portar el código.

Cuando aparezca una diferencia nueva, sumá una fila. En el código, comentá la línea que la implementa con `# DESVÍO D<n>: ver docs/DESVIOS_BASELINE.md`.

| # | Aspecto | Notas de la cátedra | Baseline del equipo (lo que se usa) | Impacto / comentario | ¿Avisado al tutor? |
|---|---|---|---|---|---|
| D1 | `learning_rate` | se optimiza con Optuna | fijo en 0.005 | Menos dimensiones en la BO; muchas más rondas (2.689) y trials más lentos (≈10 min) | pendiente |
| D2 | `min_data_in_leaf` | se optimiza con Optuna | fijo en 0; el tamaño de hoja lo controla `min_sum_hessian_in_leaf` (1–150, log) | Otra forma de regularizar el tamaño de las hojas | pendiente |
| D3 | Hiperparámetros extra | solo los 5 listados + `bagging_freq` ≥ 1 | además se busca `min_gain_to_split` (0.01–0.85) y quedan fijos `feature_fraction_bynode=0.2`, `max_bin=31` e `is_unbalance=True` | Más regularización; `is_unbalance` cambia la escala de las probabilidades (afecta la calibración, no el ranking) | pendiente |
| D4 | Meses del modelo final | train 201903–201906 (no dice que haya que reentrenar) | después de la BO, los 6 modelos finales se reentrenan con **201903–201908** y las rondas fijas del mejor trial | Más datos para el final; 201907–08 no se usan para elegir nada después de la BO | pendiente |
| D5 | Predictores | no especifica | `numero_de_cliente` y `foto_mes` entran como features | El id no generaliza y el mes cambia en producción. En el colaborativo se mantiene por ceteris paribus; para el pipeline B, evaluar sacarlos como un cambio aparte | pendiente |
| D6 | Corte de envíos | no especifica ("en test usar ganancia") | 4.500 envíos (el máximo de la ganancia en 201908) en el notebook; las slides del equipo usan 4.000 | Unificar con el equipo. El pipeline lo calcula desde agosto, sin escribirlo a mano | pendiente |
| D7 | Semillas | la materia pide semillas propias | las del equipo: 12 (Optuna y RF) y 1977, 1978, 2000, 2001, 2003, 2007 (finales) | Decisión provisoria; pueden cambiar (HANDOFF §6.2) | pendiente |
| D8 | Cantidad de semillas finales | no especifica | 6 semillas; se informa la **media de las 6 ganancias** al mismo corte (no la ganancia del promedio de predicciones) | Hay que mantener la misma definición en todas las variantes | — |
| D9 | Meses del final de la variante 1 (hojas + LR) | no aplica (las notas no prevén un modelo en dos etapas) | los meses del desarrollo **desplazados hasta 201908**, como el baseline final (D4). Brazo A (RF-109, "mismos"): generador y LR con 201903–08. Brazo B (LGBM-12, "separado"): generador 201903–07 y LR 201908 | Mismo período total que el baseline final. En B la LR ve un solo mes que el generador no vio. C y corte fijados en el desarrollo de 201908 (`experimentos/v1_rf_lr/config.py`, `FINALES`) | pendiente |
