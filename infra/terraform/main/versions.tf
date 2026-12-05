terraform {
  required_version = ">= 1.9"
  required_providers {
    google = { source = "hashicorp/google", version = "~> 6.0" }
  }
  # El bucket se pasa al hacer init (make tf-init): así su nombre no queda en git.
  backend "gcs" {
    prefix = "main"
  }
}

provider "google" {
  project = var.proyecto
  region  = var.region
  # La API de presupuestos cobra la cuota al proyecto de "facturación": se lo decimos explícito.
  billing_project       = var.proyecto
  user_project_override = true
}

data "google_project" "este" {}
