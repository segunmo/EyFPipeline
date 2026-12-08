# 0027. Reglas de lectura del reporte: producción aparte, drift contra el ajuste e intervalos

- Estado: Propuesto
- Fecha: 2026-12-08
- Decidió: pendiente del alumno; Claude propone
- Modifica: ADR 0014 (sigue siendo un HTML estático con sus CSV; cambia qué calcula y cómo se lee)

## Contexto

El reporte tenía números que podían engañar: sumaba 201911 y 201912 (retroactivos) a la ganancia de producción, comparaba meses con muchas y pocas bajas sin normalizar, alertaba drift de fechas y de variables que casi no pesan, y contaba "meses ganados" sin decir si la diferencia era azar. Además mostraba una sola regla para las variables rotas, aunque cada estrategia las trata distinto.

## Decisión

Solo cambia el paso `reporte`. Los datos, los scores y los envíos no cambian.

1. **Producción y retroactivos se suman por separado.** La ganancia se muestra también como % del oráculo (enviarles solo a las BAJA+2) y % de la óptima. El AUC principal es el de BAJA+2.
2. **El tratamiento se informa por estrategia** y sale de lo que usó cada una: el registro de reparaciones, el FE, el imputador y los árboles de sus modelos. En los árboles se lee si un nulo se toma como 0.
3. **El drift se mide contra los meses de ajuste** (201903–201910) y contra el mes anterior, sin las fechas de las tarjetas. Se ordena por PSI × peso de la variable en la campeona. Una variable que pesa menos del 0,5 % no dispara alerta.
4. **Evaluar un reentreno mira tres señales:** AUC, PSI del score contra 201911–12 y bajas esperadas contra reales. El AUC solo alcanza; las otras dos tienen que encenderse juntas.
5. **Cada retadora se compara con la campeona con un intervalo del 95 %** (bootstrap pareado, 1.000 remuestreos, semilla de `config`). Se sugiere un cambio solo si todo el intervalo de producción queda arriba de 0.
6. **Los cálculos caros se guardan por mes** en `metricas/reporte/v1/`. El mes que se procesa y los siguientes se recalculan siempre; `reset` borra la carpeta.
7. **Si una tabla nueva falla, el mes no se frena:** el reporte dice `NO DISPONIBLE` y el motivo.

8. **Las dos versiones conviven hasta que el equipo elija.** El paso `reporte` arma las dos con los mismos datos: la actual en `reporte/` y la nueva en `reporte/nueva/`. La actual está congelada (`pipeline/reporte_actual.py` y `reporte_actual_metricas.py`). Si la nueva falla, el mes cierra igual con la actual.

Los umbrales están arriba de `pipeline/reporte_metricas.py`, calibrados con 2019.

## Alternativas descartadas

- Puntuar cada mes dos veces, con el dato crudo y con el reparado: agrega tiempo y hoy no se hace.
- Guardar estas tablas en pasos nuevos del mes: cambia el pipeline para algo que se puede calcular al armar el reporte.
- Seguir con "meses ganados": con cuatro meses no distingue una diferencia real del azar.

## Consecuencias

- El paso `reporte` tarda más: los tiempos medidos están en HANDOFF §12.
- Mientras conviven hay código repetido. Al elegir se borra la otra versión: si gana la nueva, pasa a `reporte/index.html`.
- La ganancia acumulada que se ve baja de 1.324,40M a 620,40M, porque deja de sumar los retroactivos.
- El bootstrap no incluye el azar de entrenar otro modelo: es evidencia para discutir, no una decisión.
- Un mes que falla no llega al paso `reporte`: se ve recién la próxima vez que se arma. Hasta entonces, `operar estado`.
