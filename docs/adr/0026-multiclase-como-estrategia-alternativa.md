# 0026. La multiclase (`mc_9s`) se suma como estrategia alternativa, no como campeona

- Estado: Aceptado (el alumno lo pidió el 2026-12-07: "como otra estrategia, no como la ganadora"); el modelo de `mc_9s` lo cambia el ADR 0028 (`mc_lgbm@v2`)
- Fecha: 2026-12-07
- Decidió: el alumno; Claude propone
- Modifica: ADR 0025 (suma una estrategia; la campeona y los cortes no cambian)

## Contexto

T7 prueba, de a una, las piezas de la estrategia ganadora de la primera competencia (repo de Emmanuel Valdez). Todas contra el base, con `fabrica/comparar_2019.py`: 9 semillas entrenadas con 201903–08, evaluadas en 201909 y 201910, y un bootstrap pareado por clientes (1.000 remuestreos).

- **Pieza A (FE con tratamiento de drift):** gana en 201910 y pierde en 201909. No se adoptó.
- **Pieza B (receta `multiclase`):** es el modelo del base, con el mismo FE (`equipo-v2`), los mismos params, rondas, semillas y meses. Lo único que cambia es cómo se entrena:
  - tres clases (CONTINUA, BAJA_1, BAJA_2) en vez de BAJA_1 ∪ BAJA_2 contra CONTINUA;
  - las BAJA_1 pesan 0,5;
  - se usan todas las bajas y el 20 % de los CONTINUA, sorteados con la semilla del modelo.
  - El puntaje es P(BAJA_1) + P(BAJA_2), corregido por el submuestreo.

Resultados de la pieza B:

| | 201909 | 201910 |
|---|---|---|
| base: ganancia máx. ensamble / envíos / AUC | 275,5 M / 4.541 / 0,9195 | 292,5 M / 3.682 / 0,9265 |
| multiclase: ganancia máx. ensamble / envíos / AUC | 274,2 M / 4.629 / 0,9199 | 297,0 M / 5.080 / 0,9255 |
| multiclase − base, top 4.500 (IC 90 %) | −4,6 M [−12,1; +3,3] | **+12,1 M [+4,4; +19,8]** |
| multiclase − base, ganancia máx. (IC 90 %) | −1,6 M [−6,8; +3,8] | +5,2 M [−1,0; +11,7] |

Lectura de los resultados:
- **Corte de producción:** en top 4.500 la multiclase gana 201910 con un intervalo lejos del 0. En ganancia máxima el intervalo roza el 0.
- **201909:** no pierde de forma significativa. Además, ese mes favorece al base: con él Optuna eligió los params del base, que es binario.
- **Frente a las otras alternativas:** es el mejor candidato hasta ahora. Bayesian Ridge (`br_9s`, ADR 0023) empata con el base y en 201909 pierde −12,9 M en top 4.500.

## Decisión

1. **`mc_9s` es una estrategia más de `produccion.yaml`:** módulo `multiclase_lgbm`, modelo `mc_lgbm@v1`, corte top 4.500 (el mismo de la campeona, así la comparación en el reporte es de modelo contra modelo).
   - **No es la campeona:** `base_9s` sigue definiendo `output/churn_<m>.csv`.
   - El alumno decide si cambia la campeona después de ver 2020 en el reporte (informativo: con 2020 no se elige, Q5).
2. **Los modelos los entrena la fábrica.** La etapa nueva `fabrica/entrenar_multiclase.py` corre en Cloud Batch con `make entrenar ETAPA=entrenar_multiclase MAQUINA=e2-highmem-16`.
   - Usa la receta `multiclase`, la misma que se comparó, con 201903–201910: los mismos meses que `base_lgbm@v1` (DESVÍO D11). Las features van en float64, como las puntúa producción.
   - Tiene checkpoints por semilla y publica al catálogo con su manifiesto.
3. **El factor de submuestreo (`continua_conservada`) va en el manifiesto,** no en el yaml ni en el código de la estrategia: es una propiedad de cómo se entrenó el modelo. `multiclase_lgbm` lo lee de ahí para corregir la probabilidad. Comparación y producción usan la misma función (`a_probabilidad`).
4. **`br_9s` se queda.** Por la regla del ADR 0025, si un mes se acerca al límite de 15 min se saca primero `br_9s`: es la más cara (su propio FE) y la que peor anduvo en 2019.

## Alternativas descartadas

- **`mc_9s` como campeona.** Es lo que más ganó en 2019, pero en un solo mes limpio y con un intervalo de ganancia máxima que roza el 0. El alumno prefirió verla correr en 2020 junto al base antes de cambiar lo que se entrega.
- **Reemplazar `br_9s` por `mc_9s`.** Ahorraría el FE de Bayesian Ridge (~3–4 min por mes). Se posterga: hoy los meses entran en el presupuesto y la regla del ADR 0025 ya dice qué sacar primero.
- **Tomar también los hiperparámetros y los 3 meses de entrenamiento de Emmanuel.** Son otros ejes. Una búsqueda de hiperparámetros propia para la multiclase queda como paso siguiente posible.

## Consecuencias

- **Tiempo por mes:** no se calcula un FE nuevo, porque `mc_9s` usa el de `base_9s`. `puntuar` suma 9 modelos de 1.067 rondas × 3 árboles, alrededor de 1–2 min más por mes. Se mide en la corrida de la nube. 202006 era el peor mes con 10:15: si con `mc_9s` pasa el margen de 12 min, se saca `br_9s`.
- **Local:** los modelos `mc_lgbm@v1` no están en el repo. Para correr el pipeline local hay que entrenarlos con `make entrenar-multiclase` (~1 h, ~32 GB de RAM) o comentar la línea de `mc_9s`.
- **Probabilidades:** la corrección deshace el submuestreo pero no el peso 0,5 de las BAJA_1. La probabilidad queda en una escala parecida a la del base, no igual. No afecta a un corte top_n; un corte por umbral de probabilidad habría que recalibrarlo.
- **Reporte:** `mc_9s` aparece como una estrategia más en la tabla de resultados y en la ganancia real, cuando madura la clase de cada mes.

> Nota (2026-12-08): en la corrida en la nube con las 4 estrategias, 202005 tardó 12:50, más que el margen de 12 min y menos que el límite de 15. El alumno decidió **no sacar `br_9s`**: prefiere tener más estrategias y considera que el tiempo alcanza. `br_9s` se saca solo si un mes se acerca al límite de 15 min (la regla del ADR 0025), no por pasar el margen.
