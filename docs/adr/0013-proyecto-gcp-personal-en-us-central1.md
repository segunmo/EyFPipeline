# 0013. Proyecto GCP personal en `us-central1`; los tres integrantes como owners; los tutores sin acceso

- Estado: Aceptado
- Fecha: 2026-11-26
- Decidió: el alumno, a propuesta de Claude (diseño: `docs/superpowers/specs/2026-11-26-pipeline-arquitectura-design.md`)

## Contexto

El presupuesto son los US$300 de la prueba gratuita de una cuenta personal. Los tutores le dan el archivo al equipo, y cualquiera de los tres tiene que poder operar todo.

## Decisión

El proyecto es personal y está en `us-central1` (tier 1 de precios, con todos los servicios necesarios). Los tres integrantes tienen `roles/owner`: Terraform gestiona IAM. Hay una alerta de presupuesto al 50/90/100 %. Los tutores no tienen cuenta: un integrante sube el archivo (`make subir MES=...`) y muestra el reporte desde su laptop. Nada es público.

## Alternativas descartadas

Darles a los tutores permisos de escritura y lectura en los buckets: más IAM y emails que recolectar, para algo que la clase no necesita.

## Consecuencias

Es simple y el pipeline no depende de una persona. Los owners pueden romper cosas: por eso los modelos están protegidos (ADR 0006).
