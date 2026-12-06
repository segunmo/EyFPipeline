# La imagen y el job de producción (ADR 0001, 0015).
resource "google_artifact_registry_repository" "pipeline" {
  repository_id = "pipeline"
  location      = var.region
  format        = "DOCKER"
}

locals {
  imagen = "${var.region}-docker.pkg.dev/${var.proyecto}/${google_artifact_registry_repository.pipeline.repository_id}/eyf:latest"
}

resource "google_cloud_run_v2_job" "produccion" {
  name                = "produccion"
  location            = var.region
  deletion_protection = false # bajar y levantar (make destruir) tiene que poder borrarlo

  template {
    task_count = 1
    template {
      service_account = google_service_account.produccion.email
      timeout         = "1800s" # red de seguridad, no el límite: el presupuesto es 900 s con margen en 720 (ADR 0018)
      max_retries     = 0       # un fallido no se reintenta solo (ADR 0004)
      containers {
        image = local.imagen
        args  = ["pipeline.produccion"] # el workflow agrega el mes
        resources {
          limits = { cpu = var.job_cpu, memory = var.job_memoria }
        }
        env {
          name  = "EYF_ENTRADA"
          value = "gs://${google_storage_bucket.b["entrada"].name}"
        }
        env {
          name  = "EYF_DATOS"
          value = "gs://${google_storage_bucket.b["datos"].name}"
        }
        env {
          name  = "EYF_MODELOS"
          value = "gs://${google_storage_bucket.modelos.name}"
        }
        env {
          name  = "EYF_SALIDAS"
          value = "gs://${google_storage_bucket.b["salidas"].name}"
        }
      }
    }
  }
}
