locals {
  domain = var.subdomain == "" ? var.domain : "${var.subdomain}.${var.domain}"
}

module "network" {
  source     = "../network"
  project_id = var.gcp_project_id
  region     = var.gcp_region
  name       = var.project_name
}

module "frontend_gcr" {
  source     = "../gcr"
  project_id = var.gcp_project_id
  region     = var.gcp_region
  name       = "${var.project_name}-frontend"
}

module "backend_gcr" {
  source     = "../gcr"
  project_id = var.gcp_project_id
  region     = var.gcp_region
  name       = "${var.project_name}-backend"
}

module "cb_api_gcr" {
  source     = "../gcr"
  project_id = var.gcp_project_id
  region     = var.gcp_region
  name       = "${var.project_name}-cb-api"
}

module "postgres_application_user_password" {
  source           = "../secret_value"
  region           = var.gcp_region
  key              = "${var.project_name}_postgres_user_password"
  use_random_value = true
}

module "postgres_read_only_user_password" {
  source           = "../secret_value"
  region           = var.gcp_region
  key              = "${var.project_name}_postgres_read_only_user_password"
  use_random_value = true
}

module "frontend_cloudrun" {
  source                = "../cloudrun"
  name                  = "${var.project_name}-fe"
  region                = var.gcp_region
  project_id            = var.gcp_project_id
  repository            = module.frontend_gcr.repository_name
  container_port        = 3000
  vpc_connector_name    = module.network.vpc_access_connector_name
  database              = module.database.database
  min_scale             = var.frontend_min_scale
  max_scale             = var.frontend_max_scale
  tag                   = var.environment
  use_hello_world_image = var.use_hello_world_image
}

module "backend_cloudrun" {
  source                = "../cloudrun"
  name                  = "${var.project_name}-be"
  region                = var.gcp_region
  project_id            = var.gcp_project_id
  repository            = module.backend_gcr.repository_name
  container_port        = 1337
  vpc_connector_name    = module.network.vpc_access_connector_name
  database              = module.database.database
  min_scale             = var.backend_min_scale
  max_scale             = var.backend_max_scale
  tag                   = var.environment
  timeout_seconds       = 1800
  memory                = var.backend_available_memory
  use_hello_world_image = var.use_hello_world_image
}

module "database" {
  source                     = "../sql"
  name                       = var.project_name
  project_id                 = var.gcp_project_id
  region                     = var.gcp_region
  database_name              = var.database_name
  database_user              = var.database_user
  database_password          = module.postgres_application_user_password.secret_value
  database_version           = var.database_version
  maintenance_window         = var.database_maintenance_window
  read_only_user             = "cb_api_read_only"
  read_only_password         = module.postgres_read_only_user_password.secret_value
  network_id                 = module.network.network_id
  sql-database-instance-tier = "db-custom-2-3840"

  # explicit dependency for:
  # Error, failed to create instance because the network doesn't have at least 1 private services connection.
  depends_on = [module.network.vpc_access_connector_name]
}

module "bastion" {
  source          = "../bastion"
  name            = var.project_name
  project_id      = var.gcp_project_id
  subnetwork_name = module.network.subnetwork_name
}

module "client_uptime_check" {
  source                = "../uptime-check"
  name                  = "${var.project_name} Client"
  host                  = element(split("/", module.frontend_cloudrun.cloudrun_service_url), 2)
  notification_channels = var.notification_channel_ids
  project_id            = var.gcp_project_id
}

module "cms_uptime_check" {
  source                = "../uptime-check"
  name                  = "${var.project_name} CMS"
  host                  = element(split("/", module.backend_cloudrun.cloudrun_service_url), 2)
  notification_channels = var.notification_channel_ids
  project_id            = var.gcp_project_id
}

module "error_reporting" {
  source                        = "../error-reporting"
  project_id                    = var.gcp_project_id
  backend_service_account_email = module.backend_cloudrun.service_account_email
}

resource "random_password" "api_token_salt" {
  length           = 32
  special          = true
  override_special = "!#$%&*()-_=+[]{}<>:?"
}

resource "random_password" "admin_jwt_secret" {
  length           = 32
  special          = true
  override_special = "!#$%&*()-_=+[]{}<>:?"
}

resource "random_password" "transfer_token_salt" {
  length           = 32
  special          = true
  override_special = "!#$%&*()-_=+[]{}<>:?"
}

resource "random_password" "jwt_secret" {
  length           = 32
  special          = true
  override_special = "!#$%&*()-_=+[]{}<>:?"
}

resource "random_password" "app_key" {
  length           = 16
  special          = true
  override_special = "!#$%&*()-_=+[]{}<>:?"
}

locals {
  frontend_lb_url    = "https://${local.domain}"
  cms_lb_url         = "https://${local.domain}/${var.backend_path_prefix}/"
  api_lb_url         = "https://${local.domain}/${var.backend_path_prefix}/api/"
  analysis_cf_lb_url = "https://${local.domain}/${var.functions_path_prefix}/${var.analysis_function_path_prefix}/"
  cb_api_lb_url      = "https://${local.domain}/${var.cb_api_path_prefix}/"
  cms_env = {
    HOST = "0.0.0.0"
    PORT = 1337
    APP_KEYS = join(
      ",",
      [
        base64encode(random_password.app_key.result),
        base64encode(random_password.app_key.result)
      ]
    )
    API_TOKEN_SALT      = random_password.api_token_salt.result
    ADMIN_JWT_SECRET    = random_password.admin_jwt_secret.result
    TRANSFER_TOKEN_SALT = random_password.transfer_token_salt.result
    JWT_SECRET          = random_password.jwt_secret.result
    CMS_URL             = local.cms_lb_url

    DATABASE_CLIENT   = "postgres"
    DATABASE_HOST     = module.database.database_host
    DATABASE_NAME     = module.database.database_name
    DATABASE_USERNAME = module.database.database_user
    DATABASE_PASSWORD = module.postgres_application_user_password.secret_value
    DATABASE_SSL      = false
  }
  client_env = {
    NEXT_PUBLIC_URL             = local.frontend_lb_url
    NEXT_PUBLIC_API_URL         = local.api_lb_url
    NEXT_PUBLIC_ANALYSIS_CF_URL = local.analysis_cf_lb_url
    NEXT_PUBLIC_ENVIRONMENT     = "production"
    LOG_LEVEL                   = "info"
    NEXT_PUBLIC_CB_API_URL      = local.cb_api_lb_url
  }
  analysis_cloud_function_env = {
    DATABASE_CLIENT   = "postgres"
    DATABASE_HOST     = module.database.database_host
    DATABASE_NAME     = module.database.database_name
    DATABASE_USERNAME = module.database.database_user
    DATABASE_SSL      = false
  }
  analysis_cloud_function_secrets = [{
    key        = "DATABASE_PASSWORD"
    project_id = var.gcp_project_id
    secret     = module.postgres_application_user_password.secret_name
    version    = module.postgres_application_user_password.latest_version
  }]

  depends_on = [module.postgres_application_user_password]
}

locals {
  gcp_sa_key        = "${upper(var.environment)}_GCP_SA_KEY"
  cms_env_file      = "${upper(var.environment)}_CMS_ENV_TF_MANAGED"
  client_env_file   = "${upper(var.environment)}_CLIENT_ENV_TF_MANAGED"
  project_name      = "${upper(var.environment)}_PROJECT_NAME"
  cms_repository    = "${upper(var.environment)}_CMS_REPOSITORY"
  client_repository = "${upper(var.environment)}_CLIENT_REPOSITORY"
  cms_service       = "${upper(var.environment)}_CMS_SERVICE"
  client_service    = "${upper(var.environment)}_CLIENT_SERVICE"
  analysis_cf_name  = "${upper(var.environment)}_ANALYSIS_CF_NAME"
  data_cf_name      = "${upper(var.environment)}_DATA_CF_NAME"
  cb_api_repository = "${upper(var.environment)}_CB_API_REPOSITORY"
  cb_api_service    = "${upper(var.environment)}_CB_API_SERVICE"
}

module "github_values" {
  source    = "../github_values"
  repo_name = var.github_project
  secret_map = {
    (local.gcp_sa_key)        = base64decode(google_service_account_key.deploy_service_account_key.private_key)
    (local.project_name)      = var.project_name
    (local.cms_repository)    = module.backend_gcr.repository_name
    (local.client_repository) = module.frontend_gcr.repository_name
    (local.cms_service)       = module.backend_cloudrun.name
    (local.client_service)    = module.frontend_cloudrun.name
    (local.analysis_cf_name)  = module.analysis_cloud_function.function_name
    (local.data_cf_name)      = module.data_pipes_cloud_function.function_name
    (local.cb_api_repository) = module.cb_api_gcr.repository_name
    (local.cb_api_service)    = module.cb_api_cloudrun.name
    (local.cms_env_file)      = join("\n", [for key, value in local.cms_env : "${key}=${value}"])
    (local.client_env_file)   = join("\n", [for key, value in local.client_env : "${key}=${value}"])
  }
}

resource "google_service_account" "deploy_service_account" {
  account_id   = "${var.project_name}-deploy-sa"
  display_name = "${var.project_name} Deploy Service Account"
}

resource "google_service_account_key" "deploy_service_account_key" {
  service_account_id = google_service_account.deploy_service_account.name
  public_key_type    = "TYPE_X509_PEM_FILE"
}

resource "google_project_iam_member" "deploy_service_account_roles" {
  count = length(var.roles)

  project = var.gcp_project_id
  role    = var.roles[count.index]
  member  = "serviceAccount:${google_service_account.deploy_service_account.email}"
}

variable "roles" {
  description = "List of roles to grant to the Cloud Run Deploy Service Account"
  type        = list(string)
  default = [
    "roles/iam.serviceAccountTokenCreator",
    "roles/iam.serviceAccountUser",
    "roles/run.developer",
    "roles/artifactregistry.reader",
    "roles/artifactregistry.writer",
    "roles/cloudfunctions.developer"
  ]
}

resource "google_project_service" "iam_service" {
  project = var.gcp_project_id
  service = "iam.googleapis.com"
}

module "load_balancer" {
  source                        = "../load-balancer"
  region                        = var.gcp_region
  project                       = var.gcp_project_id
  name                          = var.project_name
  backend_cloud_run_name        = module.backend_cloudrun.name
  frontend_cloud_run_name       = module.frontend_cloudrun.name
  analysis_function_name        = module.analysis_cloud_function.function_name
  domain                        = var.domain
  subdomain                     = var.subdomain
  dns_managed_zone_name         = var.dns_zone_name
  backend_path_prefix           = var.backend_path_prefix
  functions_path_prefix         = var.functions_path_prefix
  analysis_function_path_prefix = var.analysis_function_path_prefix
  cb_api_cloud_run_name         = module.cb_api_cloudrun.name
  cb_api_path_prefix            = var.cb_api_path_prefix
}

module "analysis_cloud_function" {
  source                           = "../cloudfunction"
  region                           = var.gcp_region
  project                          = var.gcp_project_id
  vpc_connector_name               = module.network.vpc_access_connector_name
  function_name                    = "${var.project_name}-analysis"
  description                      = "Analysis Cloud Function"
  source_dir                       = "${path.root}/../../cloud_functions/analysis"
  runtime                          = "python312"
  entry_point                      = "index"
  runtime_environment_variables    = local.analysis_cloud_function_env
  secrets                          = local.analysis_cloud_function_secrets
  timeout_seconds                  = var.analysis_function_timeout_seconds
  available_memory                 = var.analysis_function_available_memory
  available_cpu                    = var.analysis_function_available_cpu
  max_instance_count               = var.analysis_function_max_instance_count
  max_instance_request_concurrency = var.analysis_function_max_instance_request_concurrency

  depends_on = [module.postgres_application_user_password]
}

locals {
  cb_api_env = [
    { name = "DATABASE_HOST", value = module.database.database_host },
    { name = "DATABASE_NAME", value = module.database.database_name },
    { name = "DATABASE_USERNAME", value = module.database.read_only_user },
  ]

  cb_api_secrets = [{
    name        = "DATABASE_PASSWORD"
    secret_name = module.postgres_read_only_user_password.secret_name
  }]
}

module "cb_api_cloudrun" {
  source     = "../cloudrun"
  name       = "${var.project_name}-cb-api"
  region     = var.gcp_region
  project_id = var.gcp_project_id
  repository = module.cb_api_gcr.repository_name
  tag        = var.environment

  container_port     = 8080
  vpc_connector_name = module.network.vpc_access_connector_name
  database           = module.database.database
  env_vars           = local.cb_api_env
  secrets            = local.cb_api_secrets

  ingress = "internal-and-cloud-load-balancing"

  container_concurrency = 10
  max_scale             = 2
  memory                = "512Mi"
  timeout_seconds       = 600
  use_hello_world_image = var.use_hello_world_image
}

resource "google_storage_bucket" "data_bucket" {
  name                        = "${var.project_name}-data-processing"
  location                    = var.gcp_region
  project                     = var.gcp_project_id
  force_destroy               = false
  uniform_bucket_level_access = true
  labels = {
    environment = var.environment
    managed_by  = "terraform"
  }
}

resource "google_storage_bucket" "pmtiles_bucket" {
  name                        = "${var.project_name}-pm-tiles"
  location                    = var.gcp_region
  project                     = var.gcp_project_id
  force_destroy               = false
  uniform_bucket_level_access = true

  cors {
    origin          = ["http://localhost:3000", local.frontend_lb_url]
    method          = ["GET", "HEAD"]
    response_header = ["Content-Type", "Range", "Content-Range"]
    max_age_seconds = 3600
  }

  labels = {
    environment = var.environment
    managed_by  = "terraform"
  }
}

resource "google_storage_bucket_iam_member" "pmtiles_public_read" {
  bucket = google_storage_bucket.pmtiles_bucket.name
  role   = "roles/storage.objectViewer"
  member = "allUsers"
}

locals {
  data_processing_env = {
    BUCKET            = google_storage_bucket.data_bucket.name
    DATABASE_HOST     = module.database.database_host
    DATABASE_NAME     = module.database.database_name
    DATABASE_USERNAME = module.database.database_user
    MAPBOX_USER       = var.mapbox_user
    PROJECT           = var.gcp_project_id
    STRAPI_API_URL    = local.api_lb_url
    STRAPI_USERNAME   = var.backend_write_user
    LOCATION          = var.gcp_region
    ENVIRONMENT       = var.environment
    PMTILES_BUCKET    = google_storage_bucket.pmtiles_bucket.name
    JOB_NAME_PREFIX   = "${trimprefix(var.project_name, "x30-")}-data-"
  }

  data_processing_secrets = [{
    key        = "PP_API_KEY"
    project_id = var.gcp_project_id
    secret     = "protected-planet-api-key"
    version    = "latest"
    },
    {
      key        = "STRAPI_PASSWORD"
      project_id = var.gcp_project_id
      secret     = "${var.project_name}_strapi_write_user_password"
      version    = "latest"
    },
    {
      key        = "MAPBOX_TOKEN"
      project_id = var.gcp_project_id
      secret     = "mapbox_token"
      version    = "latest"
    },
    {
      key        = "DATABASE_PASSWORD"
      project_id = var.gcp_project_id
      secret     = module.postgres_application_user_password.secret_name
      version    = module.postgres_application_user_password.latest_version
    },
    {
      key        = "SLACK_ALERTS_WEBHOOK"
      project_id = var.gcp_project_id
      secret     = "gcp-slack-alerts-webhook"
      version    = "latest"
  }]
}

resource "google_service_account" "data_pipes_job_sa" {
  account_id   = "${var.project_name}-data-cloudrun-job-sa"
  display_name = "SA for Cloud Run Job ${var.project_name}-data-cloudrun-job"
}

resource "google_secret_manager_secret_iam_member" "data_pipes_job_secret_access" {
  for_each = {
    for s in local.data_processing_secrets : s.secret => s
  }

  secret_id = "projects/${var.gcp_project_id}/secrets/${each.value.secret}"
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.data_pipes_job_sa.email}"
}

# TODO: Remove these moved blocks once staging and production have both been applied.
# They carry the job SA and its secret bindings out of the cloudrun_job module in state
# so Terraform doesn't destroy and recreate them.
moved {
  from = module.data_pipes_cloudrun_jobs.google_service_account.job_sa
  to   = google_service_account.data_pipes_job_sa
}

moved {
  from = module.data_pipes_cloudrun_jobs.google_secret_manager_secret_iam_member.secret_access
  to   = google_secret_manager_secret_iam_member.data_pipes_job_secret_access
}

locals {
  data_pipes_methods = jsondecode(file("${path.root}/../../cloudrun_jobs/data_processing/src/core/methods.json"))
}

# One Cloud Run Job per METHOD in methods.json; per-method keys override the shared sizing.
module "data_pipes_method_jobs" {
  source   = "../cloudrun_job"
  for_each = local.data_pipes_methods

  project_id            = var.gcp_project_id
  region                = var.gcp_region
  job_name              = "${trimprefix(var.project_name, "x30-")}-data-${replace(each.key, "_", "-")}"
  service_account_email = google_service_account.data_pipes_job_sa.email
  env                   = local.data_processing_env
  secrets               = local.data_processing_secrets
  image                 = var.cloudrun_jobs_image
  timeout_seconds       = lookup(each.value, "timeout_seconds", var.cloudrun_jobs_timeout_seconds)
  cpu                   = lookup(each.value, "cpu", var.cloudrun_jobs_available_cpu)
  memory                = lookup(each.value, "memory", var.cloudrun_jobs_available_memory)
  vpc_connector_name    = module.network.vpc_access_connector_name

  depends_on = [google_secret_manager_secret_iam_member.data_pipes_job_secret_access]
}

# Lets Cloud Tasks start any method's job with a RUN_PAYLOAD override.
resource "google_cloud_run_v2_job_iam_member" "tasks_invoker_can_run_method_jobs" {
  for_each = module.data_pipes_method_jobs

  project  = var.gcp_project_id
  location = var.gcp_region
  name     = each.value.job_name
  role     = "roles/run.jobsExecutorWithOverrides"
  member   = "serviceAccount:${google_service_account.cloudtasks_invoker.email}"
}

# TODO: Delete through END TODO in TECH-3780, which removes the old Cloud Function
# infrastructure once the workflow is complete. Keeps the Cloud Function and single
# job running alongside the per-method jobs until then.
module "data_pipes_cloud_function" {
  source                           = "../cloudfunction"
  region                           = var.gcp_region
  project                          = var.gcp_project_id
  vpc_connector_name               = module.network.vpc_access_connector_name
  function_name                    = "${var.project_name}-data"
  description                      = "Data Pipeline Cloud Function"
  source_dir                       = "${path.root}/../../cloud_functions/data_processing"
  runtime                          = "python313"
  entry_point                      = "main"
  runtime_environment_variables    = local.data_processing_env
  secrets                          = local.data_processing_secrets
  timeout_seconds                  = var.data_processing_timeout_seconds
  available_memory                 = var.data_processing_available_memory
  available_cpu                    = var.data_processing_available_cpu
  max_instance_count               = var.data_processing_max_instance_count
  max_instance_request_concurrency = var.data_processing_max_instance_request_concurrency
  additional_invokers              = [google_service_account.scheduler_invoker.email]
}

module "data_pipes_cloudrun_jobs" {
  source                = "../cloudrun_job"
  project_id            = var.gcp_project_id
  region                = var.gcp_region
  job_name              = "${var.project_name}-data-cloudrun-job"
  service_account_email = google_service_account.data_pipes_job_sa.email
  env                   = local.data_processing_env
  secrets               = local.data_processing_secrets
  image                 = var.cloudrun_jobs_image
  timeout_seconds       = 10800
  cpu                   = var.cloudrun_jobs_available_cpu
  memory                = var.cloudrun_jobs_available_memory
  vpc_connector_name    = module.network.vpc_access_connector_name
}

resource "google_storage_bucket_iam_member" "function_writer" {
  bucket = google_storage_bucket.data_bucket.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${module.data_pipes_cloud_function.service_account_email}"
}

resource "google_storage_bucket_iam_member" "function_bucket_viewer" {
  bucket = google_storage_bucket.data_bucket.name
  role   = "roles/storage.legacyBucketReader"
  member = "serviceAccount:${module.data_pipes_cloud_function.service_account_email}"
}

resource "google_storage_bucket_iam_member" "function_pmtiles_writer" {
  bucket = google_storage_bucket.pmtiles_bucket.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${module.data_pipes_cloud_function.service_account_email}"
}

resource "google_project_iam_member" "google_cloudtasks_iam_member" {
  count = length(var.cloud_tasks_roles)

  project = var.gcp_project_id
  role    = var.cloud_tasks_roles[count.index]
  member  = "serviceAccount:${module.data_pipes_cloud_function.runtime_service_account_email}"
}

resource "google_cloud_run_v2_job_iam_member" "caller_job_can_run_target_job" {
  project  = var.gcp_project_id
  location = var.gcp_region
  name     = module.data_pipes_cloudrun_jobs.job_name
  role     = "roles/run.developer"
  member   = "serviceAccount:${google_service_account.data_pipes_job_sa.email}"
}

resource "google_cloudfunctions2_function_iam_member" "cloudtasks_invoker" {
  project        = var.gcp_project_id
  location       = var.gcp_region
  cloud_function = module.data_pipes_cloud_function.function_name
  role           = "roles/cloudfunctions.invoker"
  member         = "serviceAccount:${google_service_account.cloudtasks_invoker.email}"
  depends_on     = [google_service_account.cloudtasks_invoker]
}

resource "google_cloud_run_v2_job_iam_member" "data_function_can_run_job" {
  project  = var.gcp_project_id
  location = var.gcp_region
  name     = module.data_pipes_cloudrun_jobs.job_name
  role     = "roles/run.developer"
  member   = "serviceAccount:${module.data_pipes_cloud_function.runtime_service_account_email}"
}
# END TODO


resource "google_storage_bucket_iam_member" "job_writer" {
  bucket = google_storage_bucket.data_bucket.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.data_pipes_job_sa.email}"
}

resource "google_storage_bucket_iam_member" "job_bucket_viewer" {
  bucket = google_storage_bucket.data_bucket.name
  role   = "roles/storage.legacyBucketReader"
  member = "serviceAccount:${google_service_account.data_pipes_job_sa.email}"
}

resource "google_storage_bucket_iam_member" "job_pmtiles_writer" {
  bucket = google_storage_bucket.pmtiles_bucket.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.data_pipes_job_sa.email}"
}

resource "google_project_iam_member" "job_cloudtasks_iam_member" {
  count = length(var.cloud_tasks_roles)

  project = var.gcp_project_id
  role    = var.cloud_tasks_roles[count.index]
  member  = "serviceAccount:${google_service_account.data_pipes_job_sa.email}"
}

variable "cloud_tasks_roles" {
  description = "List of roles to grant to the Data Pipes Service Account"
  type        = list(string)
  default = [
    "roles/iam.serviceAccountTokenCreator",
    "roles/iam.serviceAccountUser",
    "roles/cloudtasks.enqueuer"
  ]
}

resource "google_service_account" "cloudtasks_invoker" {
  account_id   = "${var.project_name}-data-tasks-invoker"
  display_name = "${var.project_name} Data Pipes Cloud Tasks Invoker"
}

module "monthly_job_queue" {
  source = "../cloudtasks"

  queue_name = "${var.project_name}-monthly-data-pipes-jobs"
  location   = var.gcp_region

  target_url                    = module.data_pipes_cloud_function.function_uri # TODO: Remove in TECH-3780
  invoker_service_account_email = google_service_account.cloudtasks_invoker.email

  max_concurrent_dispatches = 1
  max_dispatches_per_second = 1

  # Just try one time - retries are handled in handler
  max_attempts = 1

  enable_dlq = false
}

resource "google_service_account" "scheduler_invoker" {
  account_id   = "${var.project_name}-data-pipes-invoker-sa"
  display_name = "${var.project_name} Cloud Scheduler Invoker"
}

resource "google_cloud_run_v2_job_iam_member" "scheduler_can_run_publisher_job" {
  project  = var.gcp_project_id
  location = var.gcp_region
  name     = module.data_pipes_method_jobs["publisher"].job_name
  role     = "roles/run.jobsExecutorWithOverrides"
  member   = "serviceAccount:${google_service_account.scheduler_invoker.email}"
}

module "data_pipes_scheduler" {
  source                  = "../cloud_scheduler"
  name                    = "${var.project_name}-trigger-data-pipes-method"
  schedule                = "0 8 1 * *"
  # TODO: Point at the workflow in TECH-3780. Still triggers the Cloud Function until then.
  target_url              = module.data_pipes_cloud_function.function_uri
  invoker_service_account = google_service_account.scheduler_invoker.email
  headers = {
    "Content-Type" = "application/json"
  }
  body = jsonencode({
    METHOD       = "publisher",
    TRIGGER_NEXT = true,
    QUEUE_NAME   = module.monthly_job_queue.queue_name,
    JOB_NAME     = module.data_pipes_cloudrun_jobs.job_name,
    TARGET_URL   = module.data_pipes_cloud_function.function_uri,
    INVOKER_SA   = google_service_account.cloudtasks_invoker.email
  })
}

module "data_pipes_workflow" {
  source             = "../workflows"
  project_id         = var.gcp_project_id
  region             = var.gcp_region
  name               = "${var.project_name}-data-pipeline"
  description        = "Runs the data pipeline's Cloud Run Jobs in order"
  service_account_id = "${var.project_name}-data-workflow-sa"
  source_contents = replace(
    replace(
      file("${path.root}/../../cloudrun_jobs/data_processing/workflow.yaml"),
      "__DATA_BUCKET__",
      google_storage_bucket.data_bucket.name
    ),
    "__JOB_PREFIX__",
    "${trimprefix(var.project_name, "x30-")}-data-"
  )
}

resource "google_storage_bucket_iam_member" "workflow_data_bucket_viewer" {
  bucket = google_storage_bucket.data_bucket.name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:${module.data_pipes_workflow.service_account_email}"
}

# Lets the workflow start any method's job with a RUN_PAYLOAD override.
resource "google_cloud_run_v2_job_iam_member" "workflow_can_run_method_jobs" {
  for_each = module.data_pipes_method_jobs

  project  = var.gcp_project_id
  location = var.gcp_region
  name     = each.value.job_name
  role     = "roles/run.jobsExecutorWithOverrides"
  member   = "serviceAccount:${module.data_pipes_workflow.service_account_email}"
}

resource "google_project_iam_member" "workflow_can_poll_job_runs" {
  project = var.gcp_project_id
  role    = "roles/run.viewer"
  member  = "serviceAccount:${module.data_pipes_workflow.service_account_email}"
}

resource "google_secret_manager_secret_iam_member" "workflow_slack_webhook_access" {
  secret_id = "projects/${var.gcp_project_id}/secrets/gcp-slack-alerts-webhook"
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${module.data_pipes_workflow.service_account_email}"
}

module "artifact_registry" {
  source        = "../artifact_registry"
  project_id    = var.gcp_project_id
  region        = var.gcp_region
  repository_id = "${var.project_name}-data-pipes"
}
