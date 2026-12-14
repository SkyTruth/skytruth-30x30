terraform {
  backend "gcs" {
    // TF does not allow vars here. Use the value from var.bucket_name from the remote-state project
    bucket = "30x30-tf-state"
    // TF does not allow vars here. Use the value from var.tf_state_prefix
    prefix = "state"
  }
}

locals {
  cloudrun_jobs_image = "gcr.io/cloudrun/hello"
}

module "staging" {
  source                                             = "./modules/env"
  gcp_project_id                                     = var.gcp_project_id
  gcp_region                                         = var.gcp_region
  github_org                                         = var.github_org
  github_project                                     = var.github_project
  project_name                                       = var.staging_project_name
  frontend_min_scale                                 = 0
  backend_min_scale                                  = 0
  frontend_max_scale                                 = 1
  backend_max_scale                                  = 2
  backend_available_memory                           = "2Gi"
  dns_zone_name                                      = module.dns.dns_zone_name
  domain                                             = var.domain
  subdomain                                          = var.staging_subdomain
  backend_path_prefix                                = "cms"
  backend_write_user                                 = "data_write"
  functions_path_prefix                              = "functions"
  analysis_function_path_prefix                      = "analysis"
  cb_api_path_prefix                                 = "conservation-builder/api"
  analysis_function_timeout_seconds                  = 600
  analysis_function_max_instance_count               = 2
  analysis_function_max_instance_request_concurrency = 10
  analysis_function_available_memory                 = "256M"
  data_processing_timeout_seconds                    = 3600
  data_processing_available_memory                   = "32G"
  data_processing_available_cpu                      = 8
  data_processing_max_instance_count                 = 2
  data_processing_max_instance_request_concurrency   = 5
  cloudrun_jobs_timeout_seconds                      = 3600 # 1 hour; long methods override in methods.json
  cloudrun_jobs_available_memory                     = "32G"
  cloudrun_jobs_available_cpu                        = 8
  cloudrun_jobs_max_instance_count                   = 2
  cloudrun_jobs_max_instance_request_concurrency     = 10
  cloudrun_jobs_image                                = local.cloudrun_jobs_image
  mapbox_user                                        = "skytruth"
  notification_channel_ids                           = local.notification_channel_ids
  environment                                        = "staging"
  database_name                                      = "strapi"
  database_user                                      = "strapi"
  database_version                                   = "POSTGRES_18"
  # Tuesday 15:00 UTC (10am EST / 11am EDT); canary gets updates before production's stable track
  database_maintenance_window = {
    day          = 2
    hour         = 15
    update_track = "canary"
  }
  use_hello_world_image                              = false
}

module "production" {
  source                                             = "./modules/env"
  gcp_project_id                                     = var.gcp_project_id
  gcp_region                                         = var.gcp_region
  github_org                                         = var.github_org
  github_project                                     = var.github_project
  project_name                                       = var.production_project_name
  frontend_min_scale                                 = 0
  backend_min_scale                                  = 0
  frontend_max_scale                                 = 1
  backend_max_scale                                  = 2
  backend_available_memory                           = "2Gi"
  dns_zone_name                                      = module.dns.dns_zone_name
  domain                                             = var.domain
  subdomain                                          = var.production_subdomain
  backend_path_prefix                                = "cms"
  backend_write_user                                 = "data_write"
  functions_path_prefix                              = "functions"
  analysis_function_path_prefix                      = "analysis"
  cb_api_path_prefix                                 = "conservation-builder/api"
  analysis_function_timeout_seconds                  = 600
  analysis_function_max_instance_count               = 2
  analysis_function_max_instance_request_concurrency = 10
  analysis_function_available_memory                 = "256M"
  data_processing_timeout_seconds                    = 3600
  data_processing_available_memory                   = "32G"
  data_processing_available_cpu                      = 8
  data_processing_max_instance_count                 = 2
  data_processing_max_instance_request_concurrency   = 5
  cloudrun_jobs_timeout_seconds                      = 3600 # 1 hour; long methods override in methods.json
  cloudrun_jobs_available_memory                     = "32G"
  cloudrun_jobs_available_cpu                        = 8
  cloudrun_jobs_max_instance_count                   = 2
  cloudrun_jobs_max_instance_request_concurrency     = 10
  cloudrun_jobs_image                                = local.cloudrun_jobs_image
  mapbox_user                                        = "skytruth"
  notification_channel_ids                           = local.notification_channel_ids
  environment                                        = "production"
  database_name                                      = "strapi"
  database_user                                      = "strapi"
  database_version                                   = "POSTGRES_18"
  # Sunday 08:00 UTC (3am EST / 4am EDT), three hours after the 05:00 UTC backup
  database_maintenance_window = {
    day          = 7
    hour         = 8
    update_track = "stable"
  }
  use_hello_world_image                              = false
}

module "github_values" {
  source    = "./modules/github_values"
  repo_name = var.github_project
  secret_map = {
    GCP_PROJECT_ID = var.gcp_project_id
    GCP_REGION     = var.gcp_region
  }
}

module "dns" {
  source = "./modules/dns"
  domain = var.domain
  name   = "skytruth"
}

resource "google_service_account" "data_pipelines_service_account" {
  project      = var.gcp_project_id
  account_id   = "data-pipelines"
  display_name = "data-pipelines"
  description  = "Data Pipelines Service Account"
}

import {
  id = "projects/x30-399415/serviceAccounts/data-pipelines@x30-399415.iam.gserviceaccount.com"
  to = google_service_account.data_pipelines_service_account
}

data "google_storage_bucket" "data_pipelines_bucket" {
  name = "vector-data-raw"
}

resource "google_storage_bucket_iam_member" "member" {
  bucket = data.google_storage_bucket.data_pipelines_bucket.name
  role   = "roles/storage.admin"
  member = "serviceAccount:${google_service_account.data_pipelines_service_account.email}"
}
