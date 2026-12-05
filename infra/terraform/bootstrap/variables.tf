variable "proyecto" {
  description = "ID del proyecto de GCP (va en terraform.tfvars, que no se commitea)"
  type        = string
}

variable "region" {
  description = "La más barata con todos los servicios (ADR 0013)"
  type        = string
  default     = "us-central1"
}

variable "prefijo" {
  description = "Prefijo de los nombres de buckets (tienen que ser únicos en todo GCS)"
  type        = string
}
