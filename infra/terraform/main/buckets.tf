# Cuatro buckets separados por permisos y ciclo de vida (ADR 0006).
locals {
  buckets = {
    entrada = { force_destroy = true } # input/<mes>.csv: dispara la notificación
    datos   = { force_destroy = true } # historia, ledger, scores, métricas: la "base de datos"
    salidas = { force_destroy = true } # output/ y reporte/
  }
}

resource "google_storage_bucket" "b" {
  for_each                    = local.buckets
  name                        = "${var.prefijo}-${each.key}"
  location                    = var.region
  force_destroy               = each.value.force_destroy
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
}

# Los modelos tardan horas en entrenarse: versionado y protegido contra destroy.
resource "google_storage_bucket" "modelos" {
  name                        = "${var.prefijo}-modelos"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  versioning { enabled = true }
  lifecycle { prevent_destroy = true }
}
