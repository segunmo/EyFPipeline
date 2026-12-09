# 0028. `mc_9s` pasa a `mc_lgbm@v2`, entrenado con la receta de Optuna (T8)

- Estado: Aceptado (el alumno lo aprobó el 2026-12-08)
- Fecha: 2026-12-08
- Decidió: el alumno (pidió el ADR de v2 el 2026-12-08); Claude propone
- Modifica: ADR 0026 (cambia el modelo de `mc_9s`; su rol de estrategia alternativa y su corte no cambian)

## Contexto

`mc_lgbm@v1` (ADR 0026) usa hiperparámetros que no son suyos:
- los de LightGBM salieron del Optuna del base binario, entrenado con todas las filas;
- el peso de las BAJA_1 (0,5) y la fracción de CONTINUA (20 %) se copiaron de Emmanuel Valdez.

T8 los buscó juntos con la etapa `fabrica/optuna_multiclase.py`, en Cloud Batch:
- **Búsqueda:** 60 trials con una semilla, entrenados con 201903–08, con corte temprano mirando la ganancia de 201909.
- **Desempate:** los 5 mejores trials y la receta de hoy se re-entrenaron con 3 semillas que no se usaron en la búsqueda.
- **201910 no se usó para elegir nada.**
- El diseño está en `docs/superpowers/specs/2026-12-08-t8-optuna-multiclase-design.md`.

**Resultados de la búsqueda:**
- Todos los trials cumplieron el límite de tiempo: puntuar en menos de 1,3 veces lo que tarda un modelo de `mc_lgbm@v1`.
- **El desempate cambió el orden.** El mejor trial de la búsqueda (el 33, con 278,2 M) bajó a 266,9 M con las semillas nuevas, por debajo de la receta de hoy. Con una sola semilla se habría elegido un trial que tuvo suerte.
- Ganó el trial 17: 269,4 M en el desempate, contra 267,7 M de la receta de hoy.

| | receta de hoy (`multiclase`) | trial 17 (`multiclase_optuna`) |
|---|---|---|
| `num_leaves` | 116 | 30 |
| `learning_rate` | 0,01 | 0,022 |
| `feature_fraction` | 0,35 | 0,50 |
| `bagging_fraction` | 0,53 | 0,76 |
| `min_gain_to_split` | 0,42 | 0,03 |
| `min_sum_hessian_in_leaf` | 12,8 | 5,7 |
| peso de BAJA_1 | 0,5 | 0,48 |
| CONTINUA conservada | 20 % | 16 % |
| rondas | 1.067 | 841 |
| tiempo de puntuar (un modelo, 201909) | 1 × | ~0,5 × |

La receta quedó en `referencia/recetas_2019.json` como `multiclase_optuna`. Se comparó con `comparar_2019`: 9 semillas, 201903–08, bootstrap pareado por clientes.

| | 201909 | 201910 (mes limpio) |
|---|---|---|
| ganancia máx. del ensamble: base / multiclase / multiclase_optuna | 275,5 / 274,2 / 269,6 M | 292,5 / 297,0 / 299,4 M |
| optuna − multiclase, top 4.500 (IC 90 %) | −1,9 M [−11,0; +6,6] | +3,3 M [−4,4; +12,1] |
| optuna − multiclase, ganancia máx. (IC 90 %) | −2,9 M [−9,6; +4,1] | +2,2 M [−3,6; +8,1] |
| optuna − base, top 4.500 (IC 90 %) | −6,5 M [−15,4; +3,3] | **+15,5 M [+5,5; +25,3]** |
| optuna − base, ganancia máx. (IC 90 %) | −4,5 M [−12,1; +3,7] | **+7,4 M [+0,2; +14,9]** |

Lectura:
- **Contra la multiclase de hoy:** empata. Los intervalos cruzan el 0 en los dos meses y para los dos lados.
- **Contra el base:** repite el patrón de `mc_lgbm@v1`, un poco más marcado. Gana 201910, incluso en ganancia máxima, y pierde algo en 201909, sin que sea significativo.
- **Lo que cambia de verdad es el costo:** árboles de 30 hojas en vez de 116 y menos rondas. Puntuar tarda la mitad.
  - En la nube, los 9 modelos de `mc_9s` tardan hoy ~2,5–3 min por mes, así que el ahorro sería ~1–1,5 min por mes.
  - 202005, el peor mes, tardó 12:50 con las 4 estrategias (nota del ADR 0026).

## Decisión

1. **`mc_9s` usa `mc_lgbm@v2` en vez de `mc_lgbm@v1`.** En `produccion.yaml` cambia solo el modelo: el módulo (`multiclase_lgbm`), el corte top 4.500 y el rol de estrategia alternativa quedan igual. `base_9s` sigue siendo la campeona.
   - El motivo es el tiempo, no la ganancia: da lo mismo que v1 y puntúa en la mitad de tiempo. Eso deja margen para el límite de 15 min sin sacar `br_9s`.
2. **`mc_lgbm@v2` lo entrena la etapa `entrenar_multiclase`, con la receta `multiclase_optuna`.** Usa los mismos meses que v1 (201903–201910, DESVÍO D11), las 9 semillas de producción, float64 y checkpoints por semilla.
   - La etapa pasa a saber qué receta corresponde a cada versión: v1 → `multiclase`, v2 → `multiclase_optuna`. Corre por defecto la versión nueva, porque Batch la lanza sin argumentos.
   - Los checkpoints llevan el nombre de la receta (`multiclase_optuna_seed<s>.txt`), así no se mezclan con los de v1.
3. **Rondas: 841, las mismas que se compararon.** Es el `best_iter` del trial 17, entrenado con 6 meses, y producción entrena con 8. No se escalan.
   - Es lo que se hizo con v1: comparación y producción usan las mismas rondas de la receta.
   - Escalarlas por la cantidad de filas sería un modelo que nadie midió.
4. **El factor de submuestreo (0,159) va en el manifiesto,** como en v1. `multiclase_lgbm` ya lo lee de ahí: la estrategia no cambia.
5. **`mc_lgbm@v1` queda en el catálogo.** Volver atrás es cambiar una línea del yaml.

## Alternativas descartadas

- **Dejar `mc_lgbm@v1`.** Gana lo mismo y es más caro. La única razón para quedarse sería no tocar lo que anda, y el cambio es una línea del yaml con vuelta atrás.
- **Sumar `mc_lgbm@v2` como una quinta estrategia, al lado de v1.** Mediría las dos en 2020, pero suma ~1,5 min por mes en vez de ahorrarlos, con el peor mes ya en 12:50. Además 2020 es informativo y no se elige con él (Q5).
- **Hacer campeona a la multiclase.** Gana 201910 contra el base, pero pierde algo en 201909. Es el mismo argumento del ADR 0026, y el alumno quiso verla correr en 2020 antes de cambiar lo que se entrega.
- **Escalar las rondas a 8 meses (841 × 8/6 ≈ 1.121).** Es una regla práctica común, pero no se midió. Además 201910 entra al entrenamiento, así que no queda mes limpio para verificarla.
- **Elegir el trial 33, el mejor de la búsqueda.** Fue el peor del desempate: su ventaja era suerte de la semilla.

## Consecuencias

- **Tiempo por mes:** `puntuar` baja ~1–1,5 min. Se mide en la corrida de la nube y se actualiza el bloque `tiempos` de `docs/simulacion/pipeline.html`.
- **Ganancia:** se espera la misma que con v1. Los meses de 2020 ya procesados con v1 no se reprocesan solos: si se quiere ver v2 en todos los meses, hay que correr `make reset` y `make simular` en la nube, con el OK del alumno.
- **Código:**
  - `fabrica/entrenar_multiclase.py` gana el mapa versión → receta y el nombre de los checkpoints con la receta, con sus tests.
  - `produccion.yaml` cambia `mc_lgbm@v1` por `mc_lgbm@v2`.
  - La simulación nombra el modelo nuevo.
- **Costo de entrenar:** menos que la hora de v1 en una `e2-highmem-16` spot: en `comparar_2019` cada modelo de la receta nueva tardó ~3 min.
- **Local:** como con v1, los modelos no están en el repo. Para correr el pipeline local hay que entrenarlos con `make entrenar-multiclase` o comentar la línea de `mc_9s`.
- **Lo que queda de T8:** la búsqueda no exploró `continua_conservada` por encima de 0,5. El ganador quedó en 0,16, lejos del borde, así que no hace falta abrir el rango.

> Nota (2026-12-09): medido en la nube con `make simular-nube` 202001–06, con las 4 estrategias. Todos los meses quedaron `ok`.
> - `puntuar` tardó 128–227 s, contra 224–317 s con v1. El job tardó 325–653 s y el mes completo, desde la subida, 6:15–13:14.
> - 202006 fue el más lento: `features`, que no depende del modelo, tardó 286 s contra 126–182 s en los otros meses. Es ruido de la máquina de Cloud Run.
> - Ganancia real 201911–202004 (informativa): `mc_9s` con v2 1.331,0 M, con v1 1.337,6 M, y `base_9s` 1.324,4 M. La diferencia entre v1 y v2 es del orden del ruido, como en 2019.
