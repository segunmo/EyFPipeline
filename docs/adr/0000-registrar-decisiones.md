# 0000. Registrar las decisiones de arquitectura como ADR

- Estado: Aceptado
- Fecha: 2026-11-26
- Decidió: el alumno, a propuesta de Claude (diseño: `docs/superpowers/specs/2026-11-26-pipeline-arquitectura-design.md`)

## Contexto

Las decisiones del pipeline (infraestructura, datos, contratos) se toman en conversaciones y se pierden. El examen es sin LLMs y todo el equipo tiene que poder explicar por qué el pipeline es como es.

## Decisión

Cada decisión técnica que cambia cómo se construye u opera el pipeline va como un ADR en `docs/adr/NNNN-titulo.md`, con Contexto, Decisión, Alternativas y Consecuencias. Se numeran en orden y no se reescriben: si una decisión cambia, se escribe un ADR nuevo que **reemplaza** al anterior, y el viejo pasa a estado `Reemplazado por NNNN`. Antes de diseñar o cambiar algo, se leen los ADR vigentes.

## Alternativas descartadas

Decisiones sueltas en el HANDOFF (mezcla estado con decisiones); solo el documento de diseño (cambia con cada iteración y no deja la historia).

## Consecuencias

Un archivo más por decisión. El índice está en `docs/adr/README.md`. CLAUDE.md lo pide.
