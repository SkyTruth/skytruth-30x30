output "workflow_name" {
  value = google_workflows_workflow.default.name
}

output "workflow_id" {
  value = google_workflows_workflow.default.id
}

output "service_account_email" {
  value = google_service_account.workflow_sa.email
}
