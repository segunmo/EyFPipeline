variable "proyecto" {
  description = "ID del proyecto de GCP (en terraform.tfvars, fuera de git)"
  type        = string
}

variable "region" {
  description = "ADR 0013: la región más barata con todos los servicios"
  type        = string
  default     = "us-central1"
}

variable "prefijo" {
  description = "Prefijo de los buckets: <prefijo>-entrada, -datos, -modelos, -salidas"
  type        = string
}

variable "integrantes" {
  description = "Emails de los tres integrantes: roles/owner (ADR 0013)"
  type        = list(string)
}

variable "cuenta_facturacion" {
  description = "ID de la cuenta de facturación, para la alerta de presupuesto"
  type        = string
}

variable "presupuesto_usd" {
  description = "Monto de la alerta de presupuesto (la prueba gratuita da 300)"
  type        = number
  default     = 300
}

variable "job_cpu" {
  description = "vCPU del job de producción (el tope de Cloud Run por tarea es 8)"
  type        = string
  default     = "8"
}

variable "job_memoria" {
  description = "Memoria del job de producción (el /tmp de Cloud Run usa esta memoria)"
  type        = string
  default     = "32Gi"
}
