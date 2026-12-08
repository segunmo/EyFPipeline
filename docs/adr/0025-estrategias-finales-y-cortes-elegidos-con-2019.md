# 0025. Estrategias finales y cortes elegidos con 2019: `base_9s` campeona, `base_9s_prop` y `br_9s` retadoras

- Estado: Aceptado (el alumno aprobó los puntos 1 a 4 el 2026-12-07)
- Fecha: 2026-12-07
- Decidió: el alumno; Claude propone
- Modifica: ADR 0019 (punto 6, las estrategias) y ADR 0023 (`br_9s` deja de tener corte provisorio). Cierra Q3.

## Contexto

La consigna pide al menos dos modelos o estrategias, con una sola recomendación por cliente y las demás comparadas en el reporte. Hasta ahora corrían `base_9s` (campeona), `base_1s` y `br_9s`, todas con un corte top 4.500 marcado como provisorio (Q3).

La comparación de 2019 (T6, `fabrica/comparar_2019.py`, en Cloud Batch) entrenó base y Bayesian Ridge con 201903–08 y 9 semillas, y midió el ensamble en 201909 y 201910:

| | 201909: ganancia máx. / envíos / AUC | 201910: ganancia máx. / envíos / AUC |
|---|---|---|
| base | 275,5 M / 4.541 / 0,9195 | 292,5 M / 3.682 / 0,9265 |
| Bayesian Ridge | 271,1 M / 5.500 / 0,9184 | 293,8 M / 3.315 / 0,9232 |

Bootstrap pareado por clientes (1.000 remuestreos), BR − base:
- **201910:** +0,7 M, IC 90 % [−6,0; +7,3].
- **201909:** −3,6 M, IC 90 % [−11,3; +4,3].

No se distinguen. La AUC es mejor en el base en los dos meses.

Las curvas de ganancia son planas cerca del máximo y el óptimo de cada mes cae en lugares distintos (base: 4.541 en septiembre y 3.682 en octubre). Por eso el corte se eligió con la **suma** de los dos meses y se controló el **peor** de los dos.

## Decisión

1. **Campeona: `base_9s`**, con top 4.500 fijo. En 2019, la suma de los dos meses se maximiza entre 4.500 y 4.750 (555–556 M), y 4.500 da el 96 % del máximo de cada mes.
2. **`br_9s` sigue como retadora**, con top 4.500. No le gana al base, pero es un modelo distinto de verdad (otro FE, otros hiperparámetros) y la consigna pide comparar alternativas en el reporte.
3. **`base_9s_prop` reemplaza a `base_1s`.** Es el mismo modelo que la campeona con otra regla de corte (un solo eje): el **3,5 % de los clientes del mes**, `corte: {tipo: proporcion, fraccion: 0.035}`. En 2019 es el mejor porcentaje para la suma de los dos meses (558,3 M), con el 97,5 % del máximo en el peor. Son ~4.700 envíos con los clientes de 2019 y ~5.100 con los de 2020 (143–149 mil por mes). `base_1s` solo cambiaba la cantidad de semillas, y su resultado ya se sabía.
4. **Si un mes se acerca al límite de 15 min, se saca `br_9s`** de `produccion.yaml` (una línea) y se hace `make imagen`. El código del FE Bayesian Ridge queda.

Implementación:
- Corte nuevo `proporcion` en `pipeline/estrategias/__init__.py` (`envios`, `describir`). La fracción se valida al leer el yaml.
- `puntuar` calcula una sola vez la probabilidad de las estrategias que solo difieren en el corte (mismo módulo, modelos y parámetros). `base_9s_prop` no suma tiempo.

## Alternativas descartadas

- **Sacar `br_9s` y quedarse con `base_9s` + `base_1s`:** cumple la letra de la consigna, pero `base_1s` no es una alternativa con sentido (es la campeona con menos semillas). Ahorraría ~4 min por mes.
- **Bayesian Ridge como campeona:** no hay evidencia de que gane, y es más lento y más complejo de operar.
- **El óptimo de octubre (~3.700) como corte:** octubre solo, con una curva plana, es ruido. En septiembre ese corte deja ~4 % de la ganancia.
- **Un corte por probabilidad (umbral):** el ensamble no está calibrado para 2020 y la probabilidad de corte cambia con la tasa de bajas. Se puede sumar como otra estrategia más adelante.
- **Un corte propio para `br_9s`:** su suma máxima cae en 2,8 % / ~3.800, pero con la misma zona plana. Se deja igual que el base para que la comparación entre modelos no mezcle el corte.

## Consecuencias

- El reporte deja de mostrar el recuadro PENDIENTE: ya no hay cortes provisorios. La alerta PÉRDIDA POR CORTE sigue: sirve para revisar la regla, no para cambiar un mes ya entregado.
- Las decisiones se tomaron con 2019 (Q5). El test real es 2020.
- Tiempo: el mismo que con tres estrategias, o un poco menos (`base_1s` puntuaba un modelo; `base_9s_prop` no puntúa). El peor mes medido en la nube fue 9:42 (202006); 202009 se estima en ~11 min.
- Para que la nube use esta configuración hace falta `make imagen` (con OK del alumno).

> Nota (2026-12-07): el ADR 0026 suma `mc_9s` (multiclase) como estrategia alternativa. La campeona y los cortes de este ADR no cambian.
