# 0018. Tiempo: hasta 15 min por mes, con 12 de trabajo planificado; el timeout del job sigue en 30 min

- Estado: Aceptado
- Fecha: 2026-12-05
- Decidió: el alumno, a propuesta de Claude (Q1 de `TASKS.md`). El 2026-12-05 aprobó los umbrales 15/12/10 y dejar el timeout en 1.800 s.
- Reemplaza: ADR 0005

## Contexto

La consigna da **15 min por mes**, "desde que se copia el archivo en input/ hasta que están el archivo de salida y el reporte actualizado", y permite reentrenar dentro del pipeline "siempre que se respete el límite de tiempo" (`docs/catedra/consigna_pipeline_productivo.md`).

El ADR 0005 fijó 5 min por mes: los 15 min repartidos entre los tres meses de la clase (202007–09). Así se usa un tercio de la ventana. Hoy un mes tarda 143–187 s en local con el baseline v1, y en Cloud Run todavía no se midió.

El alumno decidió (Q1, 2026-12-05) que cada mes use de verdad **al menos 10 min** de los 15. Primero va la inferencia que haga falta; si sobra tiempo, se reentrena con la receta fijada en 2019 (T5). Optuna no entra en la ventana, y las esperas de relleno no cuentan.

## Decisión

1. **Límite duro: 900 s por mes**, medido como hoy (`_total` en `pipeline/produccion.py`): desde la creación del objeto `input/<m>.csv` hasta que el ledger queda `ok`, o sea espera más job. Si el job no lo disparó la subida (un reproceso o una corrida a mano, cuando la espera pasa de 120 s), cuenta solo el job.
2. **Margen: el trabajo planificado termina en 720 s (12 min).** Los 3 min que quedan cubren la latencia de Eventarc y del workflow, el cold start del job y la variabilidad de Cloud Run, que todavía no se midieron (T3). El reporte marca **"SIN MARGEN"** cuando un mes pasa de 720 s y **"SUPERA 15 MIN"** cuando pasa de 900 s.
3. **Uso: al menos 600 s de trabajo útil por mes.** El orden de prioridad es: primero la inferencia (estrategias, semillas); con lo que sobra, el reentreno de T5, que tiene su propio corte por presupuesto. Optuna nunca, y nada de esperas. Mientras no exista T5, un mes corto **no es un error**. El reporte muestra cuánto del presupuesto usó cada mes (por ejemplo, "3:13 de 15:00") para que se vea cuánto queda.
4. **Los umbrales van en configuración**: una sección `tiempo` en `pipeline/produccion.yaml` (`limite_s: 900`, `margen_s: 720`, `objetivo_uso_s: 600`). No se escriben en el código. El reporte los lee de ahí, y T5 también los va a leer.
5. **El timeout del Cloud Run Job sigue en 1.800 s, como red de seguridad, y no es el límite.** Un mes que pasa los 15 min ya incumple, pero si el job sigue, termina, deja la salida, el ledger y los tiempos, y se puede ver qué pasó. Al presupuesto lo hace cumplir el propio pipeline (en T5, un callback que corta el reentreno antes del margen), no el timeout.

## Alternativas descartadas

- **Seguir con 5 min (ADR 0005):** deja sin usar dos tercios de la ventana que da la consigna. El alumno quiere usar esa capacidad.
- **Planificar hasta los 15 min, sin margen:** las latencias de la nube están estimadas en unos 30 s pero no se midieron, y Cloud Run varía. Un mes planificado para terminar a las 14:50 es una apuesta.
- **Timeout de 900 s:** corta justo en el límite, pero un job cortado no deja salida y el ledger queda `en_curso`, que es peor que llegar tarde. Además, 900 s medidos desde el arranque del job no son 900 s medidos desde la subida.
- **Timeout intermedio (por ejemplo, 1.200 s):** no aporta, porque el corte que importa lo tiene que hacer el pipeline.
- **Esperas de relleno para llegar a 10 min:** no agregan nada; el alumno las descartó.

## Consecuencias

- **Código:** el reporte lee los umbrales de la configuración, marca "SIN MARGEN" y "SUPERA 15 MIN" y muestra el uso del presupuesto. Se corrigen los comentarios que decían "5 min" en `pipeline/produccion.py`, `pipeline/estrategias/promedio_lgbm.py` e `infra/terraform/main/job.tf`. Este último cambio es solo un comentario: no cambia la infraestructura ni hace falta un `apply`.
- **Simulación:** el bloque `tiempos` de `docs/simulacion/pipeline.html` lleva los mismos umbrales (`limites_s`), y `tests/test_simulacion.py` controla que coincidan con `produccion.yaml`.
- **Docs de ejecución** (README, `docs/arquitectura.md`, `docs/OPERACION.md`): se actualizan en T4b, con los tiempos medidos en T3.
- **T3** mide con este criterio: la estrategia más pesada que se quiera correr tiene que entrar en 720 s, latencias incluidas.
- **T5** usa `margen_s` como el punto en que corta el reentreno, y `objetivo_uso_s` como el piso de uso que tiene que alcanzar.
- **En la clase:** son 3 meses de hasta 15 min, 45 min en total. Cada mes se sube después del `ok` del anterior, porque hay chequeo de secuencia.
