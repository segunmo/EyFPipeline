# 0012. La fábrica de modelos corre en Cloud Batch, en VM spot, con la misma imagen

- Estado: Aceptado
- Fecha: 2026-11-26
- Decidió: el alumno, a propuesta de Claude (diseño: `docs/superpowers/specs/2026-11-26-pipeline-arquitectura-design.md`)

## Contexto

Entrenar lleva horas y se hace a mano, cuando el equipo decide. Con la prueba gratuita, Compute Engine limita a 8 vCPU simultáneas.

## Decisión

`make entrenar ETAPA=...` manda un job de Cloud Batch en una VM spot, con la misma imagen y el entrypoint `python -m fabrica.<etapa>`. Las etapas son idempotentes y dejan checkpoints en `<p>-datos/fabrica/`. Si se interrumpe la spot, Batch reintenta y la etapa retoma. La base de Optuna (SQLite) vive en el disco local y se copia al bucket después de cada trial. La salida es una versión nueva en el catálogo, con su manifiesto.

## Alternativas descartadas

Una VM a mano con tmux (el entorno de la materia): no es repetible y cuesta más cuando alguien se olvida de apagarla. Vertex AI Training: más piezas.

## Consecuencias

El código de producción y el de la fábrica no se separan, así que hay paridad. Si 8 vCPU no alcanzan, se pasa la cuenta a pago (se conservan los créditos).
