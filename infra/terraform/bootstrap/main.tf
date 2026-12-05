# Bootstrap (ADR 0003): lo que Terraform necesita antes de poder guardar su estado en GCS.
# Se aplica UNA vez, con estado local (infra/terraform/bootstrap/terraform.tfstate, fuera de git).
terraform {
  required_version = ">= 1.9"
  required_providers {
    google = { source = "hashicorp/google", version = "~> 6.0" }
  }
}

provider "google" {
  project = var.proyecto
  region  = var.region
}

locals {
  apis = [
    "run.googleapis.com", "workflows.googleapis.com", "workflowexecutions.googleapis.com",
    "eventarc.googleapis.com", "pubsub.googleapis.com", "storage.googleapis.com",
    "artifactregistry.googleapis.com", "cloudbuild.googleapis.com", "batch.googleapis.com",
    "compute.googleapis.com", "logging.googleapis.com", "billingbudgets.googleapis.com",
    "iam.googleapis.com", "cloudresourcemanager.googleapis.com",
  ]
}

resource "google_project_service" "apis" {
  for_each           = toset(local.apis)
  service            = each.value
  disable_on_destroy = false # bajar el pipeline no tiene que apagar APIs del proyecto
}

# El estado de main/ vive acá. Versionado: si un apply sale mal, se puede volver atrás.
resource "google_storage_bucket" "tfstate" {
  name                        = "${var.prefijo}-tfstate"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  versioning { enabled = true }
  lifecycle { prevent_destroy = true }
  depends_on = [google_project_service.apis]
}
