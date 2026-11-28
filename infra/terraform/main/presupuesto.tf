# Alerta de presupuesto: avisa al 50, 90 y 100 % (ADR 0013). No corta nada: solo avisa.
resource "google_billing_budget" "pipeline" {
  billing_account = var.cuenta_facturacion
  display_name    = "eyf-pipeline"
  budget_filter {
    projects = ["projects/${data.google_project.este.number}"]
  }
  amount {
    specified_amount {
      currency_code = "USD"
      units         = tostring(var.presupuesto_usd)
    }
  }
  threshold_rules { threshold_percent = 0.5 }
  threshold_rules { threshold_percent = 0.9 }
  threshold_rules { threshold_percent = 1.0 }
}
