output "bucket_entrada" { value = google_storage_bucket.b["entrada"].name }
output "bucket_datos" { value = google_storage_bucket.b["datos"].name }
output "bucket_modelos" { value = google_storage_bucket.modelos.name }
output "bucket_salidas" { value = google_storage_bucket.b["salidas"].name }
output "imagen" { value = local.imagen }
output "job" { value = google_cloud_run_v2_job.produccion.name }
output "region" { value = var.region }
output "sa_fabrica" { value = google_service_account.fabrica.email }
