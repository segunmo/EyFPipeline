# 0014. El reporte es un HTML estático y CSV en un bucket privado

- Estado: Aceptado
- Fecha: 2026-11-26
- Decidió: el alumno, a propuesta de Claude (diseño: `docs/superpowers/specs/2026-11-26-pipeline-arquitectura-design.md`)

## Contexto

La consigna evalúa qué informa el reporte, no lo estético ("un Excel puede tener la nota máxima"). Hay métricas sin clase y otras que maduran dos meses después.

## Decisión

En cada corrida se regenera entero `reporte/index.html` (tablas y gráficos de matplotlib embebidos), con las tablas como CSV al lado, en `<p>-salidas`. Se abre con la URL autenticada de la consola o con `make tablero`.

## Alternativas descartadas

Un servicio de dashboards (Looker Studio, Grafana): otra pieza, otras credenciales. Un notebook: no se actualiza solo.

## Consecuencias

No hay servidor que mantener. Regenerarlo entero desde `metricas/` lo hace idempotente.
