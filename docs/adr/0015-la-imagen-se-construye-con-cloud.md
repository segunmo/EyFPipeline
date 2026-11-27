# 0015. La imagen se construye con Cloud Build (linux/amd64)

- Estado: Aceptado
- Fecha: 2026-11-26
- Decidió: el alumno, a propuesta de Claude (diseño: `docs/superpowers/specs/2026-11-26-pipeline-arquitectura-design.md`)

## Contexto

La laptop del alumno es una Mac M4 (arm64) y Cloud Run corre amd64. Las versiones están fijadas para el determinismo.

## Decisión

`make imagen` corre `gcloud builds submit`, que construye la imagen desde el `Dockerfile` del repo (Python 3.14.2 + `requirements.txt`) y la publica en Artifact Registry.

## Alternativas descartadas

`docker buildx` local con emulación: lento, y otra fuente de diferencias entre máquinas.

## Consecuencias

La imagen sale igual sin importar quién la construya. Las huellas de las predicciones en la nube pueden diferir de las de la Mac: el determinismo se verifica en la nube.
