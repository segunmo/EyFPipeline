# EyFPipeline

Pipeline del Experimento Colaborativo de Data Mining en Economía y Finanzas (DMEyF 2026, UBA). Convierte el notebook baseline de la cátedra en scripts reproducibles que corren de punta a punta en Google Cloud, para que cada integrante pueda correr experimentos que cambian un solo eje del baseline.

**Estado:** en armado. Todavía no hay código; el plan está en [HANDOFF.md](HANDOFF.md).

## Estructura

```
docs/guia/         guía de la tarea
docs/baseline/     notebook baseline original de la cátedra (no se edita)
docs/referencias/  lecturas de apoyo (paper de Facebook 2014)
```

## Reglas para quienes contribuyen
- Nunca commitear datos, modelos, credenciales de GCP ni tokens: el repo es público.
- Cada integrante usa sus propias semillas, en su archivo de configuración.
- Un experimento = un archivo de configuración que cambia una sola cosa respecto del baseline.
