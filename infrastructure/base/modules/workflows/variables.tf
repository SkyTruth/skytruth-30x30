variable "project_id" {
  type = string
}

variable "region" {
  type = string
}

variable "name" {
  type        = string
  description = "Name of the workflow"
}

variable "description" {
  type    = string
  default = ""
}

variable "service_account_id" {
  type        = string
  description = "Account ID (at most 30 characters) of the service account the workflow runs as"
}

variable "source_contents" {
  type        = string
  description = "Workflow definition in YAML"
}
