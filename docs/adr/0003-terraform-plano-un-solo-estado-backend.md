# 0003. Terraform plano, un solo estado, backend en GCS

- Estado: Aceptado
- Fecha: 2026-11-26
- Decidió: el alumno, a propuesta de Claude (diseño: `docs/superpowers/specs/2026-11-26-pipeline-arquitectura-design.md`)

## Contexto

Es un solo proyecto y un solo ambiente. El alumno sabe Terragrunt, pero el resto del equipo sabe cloud básico y tiene que poder aplicar los cambios.

## Decisión

La infraestructura vive en `infra/terraform/`. `bootstrap/` (con estado local, se aplica una vez) crea el bucket del tfstate y habilita las APIs. `main/` (con backend en GCS) tiene todo lo demás. Las variables van en `terraform.tfvars`, que está en `.gitignore`, con un `terraform.tfvars.example` versionado.

## Alternativas descartadas

Terragrunt: su capa DRY paga con varios ambientes o cuentas, y acá sería una herramienta más para aprender. Crear los recursos a mano con `gcloud`: no se puede bajar y levantar de forma repetible.

## Consecuencias

`terraform destroy` / `apply` es la forma de bajar y levantar todo. El ID del proyecto nunca llega a git.
