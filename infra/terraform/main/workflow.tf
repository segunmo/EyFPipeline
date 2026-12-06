resource "google_workflows_workflow" "despachar_mes" {
  name            = "despachar-mes"
  region          = var.region
  service_account = google_service_account.workflow.id
  source_contents = file("${path.module}/workflows/despachar_mes.yaml")
  user_env_vars = {
    REGION = var.region
    JOB    = google_cloud_run_v2_job.produccion.name
  }
  deletion_protection = false
}
