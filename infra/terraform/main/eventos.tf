# Subir input/<mes>.csv → notificación → Pub/Sub → Eventarc → workflow (ADR 0001).
resource "google_pubsub_topic" "meses_nuevos" {
  name = "meses-nuevos"
}

# GCS publica con su propio agente de servicio: necesita permiso sobre el tema.
data "google_storage_project_service_account" "gcs" {}

resource "google_pubsub_topic_iam_member" "gcs_publica" {
  topic  = google_pubsub_topic.meses_nuevos.id
  role   = "roles/pubsub.publisher"
  member = "serviceAccount:${data.google_storage_project_service_account.gcs.email_address}"
}

resource "google_storage_notification" "input" {
  bucket             = google_storage_bucket.b["entrada"].name
  topic              = google_pubsub_topic.meses_nuevos.id
  payload_format     = "JSON_API_V1"
  event_types        = ["OBJECT_FINALIZE"]
  object_name_prefix = "input/"
  depends_on         = [google_pubsub_topic_iam_member.gcs_publica]
}

# Eventarc crea y maneja su propia suscripción al tema (con reintentos). No expone una
# dead-letter, así que no hay tema DLQ: un evento que falla queda como ejecución fallida del
# workflow, visible en la consola (ver ADR 0001, consecuencias).
resource "google_eventarc_trigger" "mes_nuevo" {
  name     = "mes-nuevo"
  location = var.region
  matching_criteria {
    attribute = "type"
    value     = "google.cloud.pubsub.topic.v1.messagePublished"
  }
  transport {
    pubsub {
      topic = google_pubsub_topic.meses_nuevos.id
    }
  }
  destination {
    workflow = google_workflows_workflow.despachar_mes.id
  }
  service_account = google_service_account.eventarc.email
  depends_on      = [google_project_iam_member.eventarc]
}
