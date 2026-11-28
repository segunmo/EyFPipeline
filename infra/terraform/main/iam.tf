# Una service account por pieza, con lo mínimo que necesita (ADR 0013).
resource "google_service_account" "produccion" {
  account_id   = "sa-produccion"
  display_name = "Job de producción (un mes de punta a punta)"
}

resource "google_service_account" "workflow" {
  account_id   = "sa-workflow"
  display_name = "Workflow despachar-mes (lanza el job)"
}

resource "google_service_account" "eventarc" {
  account_id   = "sa-eventarc"
  display_name = "Trigger de Eventarc (invoca el workflow)"
}

resource "google_service_account" "fabrica" {
  account_id   = "sa-fabrica"
  display_name = "Fábrica de modelos en Cloud Batch"
}

# --- Producción: escribe datos y salidas; solo lee entrada y modelos ---
resource "google_storage_bucket_iam_member" "produccion_rw" {
  for_each = toset(["datos", "salidas"])
  bucket   = google_storage_bucket.b[each.key].name
  role     = "roles/storage.objectAdmin"
  member   = google_service_account.produccion.member
}

resource "google_storage_bucket_iam_member" "produccion_lee_entrada" {
  bucket = google_storage_bucket.b["entrada"].name
  role   = "roles/storage.objectViewer"
  member = google_service_account.produccion.member
}

resource "google_storage_bucket_iam_member" "produccion_lee_modelos" {
  bucket = google_storage_bucket.modelos.name
  role   = "roles/storage.objectViewer"
  member = google_service_account.produccion.member
}

resource "google_project_iam_member" "produccion_logs" {
  project = var.proyecto
  role    = "roles/logging.logWriter"
  member  = google_service_account.produccion.member
}

# --- Workflow: ejecutar el job (con overrides de args) y escribir logs ---
resource "google_project_iam_member" "workflow" {
  for_each = toset(["roles/run.developer", "roles/logging.logWriter"])
  project  = var.proyecto
  role     = each.value
  member   = google_service_account.workflow.member
}

# El job corre como sa-produccion: quien lo lanza tiene que poder "actuar como" ella.
resource "google_service_account_iam_member" "workflow_actua_como_produccion" {
  service_account_id = google_service_account.produccion.name
  role               = "roles/iam.serviceAccountUser"
  member             = google_service_account.workflow.member
}

# --- Eventarc: recibir eventos e invocar el workflow ---
resource "google_project_iam_member" "eventarc" {
  for_each = toset(["roles/workflows.invoker", "roles/eventarc.eventReceiver"])
  project  = var.proyecto
  role     = each.value
  member   = google_service_account.eventarc.member
}

# --- Fábrica: lee y escribe datos y modelos; corre como agente de Batch ---
resource "google_storage_bucket_iam_member" "fabrica_datos" {
  bucket = google_storage_bucket.b["datos"].name
  role   = "roles/storage.objectAdmin"
  member = google_service_account.fabrica.member
}

resource "google_storage_bucket_iam_member" "fabrica_modelos" {
  bucket = google_storage_bucket.modelos.name
  role   = "roles/storage.objectAdmin"
  member = google_service_account.fabrica.member
}

resource "google_project_iam_member" "fabrica" {
  for_each = toset(["roles/batch.agentReporter", "roles/logging.logWriter", "roles/artifactregistry.reader"])
  project  = var.proyecto
  role     = each.value
  member   = google_service_account.fabrica.member
}

# --- Los tres integrantes operan todo (ADR 0013) ---
resource "google_project_iam_member" "integrantes" {
  for_each = toset(var.integrantes)
  project  = var.proyecto
  role     = "roles/owner"
  member   = "user:${each.value}"
}

# --- Cloud Build: construye la imagen (ADR 0015) ---
# En proyectos nuevos Cloud Build corre con la cuenta de Compute por defecto, que nace sin
# permisos. Se usa una propia con lo justo: leer el código subido, escribir la imagen y loguear.
resource "google_service_account" "build" {
  account_id   = "sa-build"
  display_name = "Cloud Build (imagen del pipeline)"
}

# El bucket donde `gcloud builds submit` deja el código lo crea gcloud, no Terraform.
resource "google_storage_bucket_iam_member" "build_lee_fuente" {
  bucket = "${var.proyecto}_cloudbuild"
  role   = "roles/storage.objectViewer"
  member = google_service_account.build.member
}

resource "google_artifact_registry_repository_iam_member" "build_escribe_imagen" {
  location   = google_artifact_registry_repository.pipeline.location
  repository = google_artifact_registry_repository.pipeline.name
  role       = "roles/artifactregistry.writer"
  member     = google_service_account.build.member
}

resource "google_project_iam_member" "build_logs" {
  project = var.proyecto
  role    = "roles/logging.logWriter"
  member  = google_service_account.build.member
}
