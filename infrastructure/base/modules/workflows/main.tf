resource "google_project_service" "workflows_api" {
  project = var.project_id
  service = "workflows.googleapis.com"

  disable_on_destroy = false
}

resource "google_service_account" "workflow_sa" {
  project      = var.project_id
  account_id   = var.service_account_id
  display_name = "SA for Workflow ${var.name}"
}

resource "google_project_iam_member" "workflow_log_writer" {
  project = var.project_id
  role    = "roles/logging.logWriter"
  member  = "serviceAccount:${google_service_account.workflow_sa.email}"
}

resource "google_workflows_workflow" "default" {
  project         = var.project_id
  region          = var.region
  name            = var.name
  description     = var.description
  service_account = google_service_account.workflow_sa.id
  source_contents = var.source_contents

  depends_on = [google_project_service.workflows_api]
}
