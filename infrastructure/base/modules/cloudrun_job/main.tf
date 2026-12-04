resource "google_cloud_run_v2_job" "default" {
  name     = var.job_name
  location = var.region

  template {
    task_count = var.task_count

    template {
      timeout     = "${var.timeout_seconds}s"
      max_retries = var.max_retries

      service_account = var.service_account_email

      dynamic "vpc_access" {
        for_each = var.vpc_connector_name == null ? [] : [1]
        content {
          connector = "projects/${var.project_id}/locations/${var.region}/connectors/${var.vpc_connector_name}"
        }
      }

      containers {
        image = var.image

        resources {
          limits = {
            cpu    = var.cpu
            memory = var.memory
          }
        }

        dynamic "env" {
          for_each = var.env
          content {
            name  = env.key
            value = env.value
          }
        }

        # Secret environment variables (list of objects/maps)
        dynamic "env" {
          for_each = { for s in var.secrets : s.key => s }
          content {
            name = env.value.key
            value_source {
              secret_key_ref {
                secret  = env.value.secret
                version = env.value.version
              }
            }
          }
        }
      }
    }
  }

  # Don't replace image if one exists
  lifecycle {
    ignore_changes = [
      template[0].template[0].containers[0].image,
      client,
      client_version,
      labels,
      template[0].labels,
    ]
  }
}
