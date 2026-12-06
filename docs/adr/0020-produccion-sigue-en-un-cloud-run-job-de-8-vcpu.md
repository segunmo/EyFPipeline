# 0020. Producción sigue en un Cloud Run Job de 8 vCPU y 32 GiB

- Estado: Aceptado (el alumno lo aprobó el 2026-12-05)
- Fecha: 2026-12-05
- Decidió: Claude lo propone con las mediciones de T3; lo aprueba el alumno
- Confirma: ADR 0001 (no cambia la infraestructura)

## Contexto

T3 preguntaba si un Cloud Run Job de 8 vCPU y 32 GiB alcanza para un mes con el baseline nuevo (ADR 0019): 1.514 columnas, `hist_*` sobre toda la historia y 9 LightGBM. El presupuesto es de 900 s desde la subida, con margen en 720 s (ADR 0018).

**Medido en Cloud Run** (`make simular-nube` 202001–06, 2026-12-05):

| Mes | Espera (subida → job) | Job | `features` | `puntuar` | Total real |
|---|---|---|---|---|---|
| 202001 | 144 s | 158 s | 74 s | 63 s | ~302 s |
| 202002 | 101 s | 126 s | 65 s | 44 s | 227 s |
| 202003 | 132 s | 134 s | 69 s | 44 s | ~266 s |
| 202004 | 31 s | 207 s | 110 s | 68 s | 237 s |
| 202005 | 53 s | 225 s | 124 s | 70 s | 278 s |
| 202006 | 37 s | 160 s | 87 s | 46 s | 197 s |

En local (M4) el job tarda 130–200 s, con un pico de memoria de 8–9 GB. `features` crece ~10 s por cada mes de historia.

## Decisión

Producción se queda en **un Cloud Run Job, `task_count = 1`, 8 vCPU y 32 GiB** (la opción A de T3). No se cambia Terraform.

- El peor mes medido usó ~5 min de los 12 de margen. Para 202009 se estiman 5–6 min en el peor caso: más espera, más `features` y `puntuar`.
- La memoria (~9 GB de pico, `/tmp` incluido) está lejos de los 32 GiB.
- Lo que sobra de la ventana es para el reentreno de T5 (Q1, ADR 0018), no para más máquina.

## Alternativas descartadas

- **B. Un job con varias tareas en paralelo:** `puntuar` ya es ~1 min y no es el cuello de botella; el estado compartido y el workflow se complican sin necesidad.
- **C. Un job por estrategia:** el mismo problema de estado compartido que B, y más Terraform.
- **D. Una VM de Compute Engine más grande:** hay que operarla (imagen, arranque, apagado), tiene el riesgo de olvidarla prendida y la capacidad extra hoy no hace falta.
- **E. Cloud Batch para producción:** aprovisiona en minutos (pesa contra los 15) y spot no sirve para producción.
- **Estado incremental de los `hist_*` (T3, paso 2b):** no hace falta por ahora; vuelve a evaluarse si T5 necesita esos minutos.

## Consecuencias

- La espera hasta que arranca el job es grande y varía mucho (31–144 s). Está dentro del margen de 3 min que reservó el ADR 0018, pero se sigue mirando mes a mes en el reporte.
- Si T5 suma un reentreno que no entra en lo que queda de la ventana, esta decisión se revisa con nuevas mediciones (opción D o estado incremental).
- `docs/OPERACION.md` (T4b) usa estos tiempos para el guion de la clase.
