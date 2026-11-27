# 0010. Estrategias como módulos, `produccion.yaml` en git y chequeo de manifiesto al cargar

- Estado: Aceptado
- Fecha: 2026-11-26
- Decidió: el alumno, a propuesta de Claude (diseño: `docs/superpowers/specs/2026-11-26-pipeline-arquitectura-design.md`)

## Contexto

Hay que correr al menos 2 estrategias, entregar una y que sumar, cambiar o reemplazar una sea fácil y quede registrado.

## Decisión

Una estrategia es un módulo en `pipeline/estrategias/` con `puntuar(features, artefactos) -> probabilidad` y `cortar(probabilidad) -> enviar`. `pipeline/produccion.yaml` (versionado, dentro de la imagen) lista las estrategias activas, sus modelos `id@version` del catálogo, el corte y la `campeona`. Cada modelo del catálogo tiene un `manifest.json` (meses de ajuste, `fe_version`, features, params, semillas, sha256, commit). Producción se niega a cargar un modelo con un sha256 distinto, un `fe_version` distinto del actual o meses de ajuste fuera de 2019.

## Alternativas descartadas

La configuración en el bucket: se cambia sin reconstruir la imagen, pero se pierde el registro en git de qué corrió cada mes.

## Consecuencias

Cambiar la campeona es una línea + `make imagen`. Una feature que se calcula distinto en producción hace fallar la carga, en vez de pasar en silencio.
