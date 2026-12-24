# Shared notification channels attached to all monitoring alert policies

resource "google_monitoring_notification_channel" "alert_email" {
  display_name = "30x30 Alerts email"
  type         = "email"
  labels = {
    email_address = var.alert_email
  }
}

data "google_monitoring_notification_channel" "slack_alerts" {
  type = "slack"
  labels = {
    channel_name = "#30x30-alerts"
  }
}

locals {
  notification_channel_ids = [
    google_monitoring_notification_channel.alert_email.id,
    data.google_monitoring_notification_channel.slack_alerts.id,
  ]
}

# Cloud Scheduler logs an ERROR entry for every failed job attempt; a single
# project-wide policy covers the schedulers of both environments.
resource "google_monitoring_alert_policy" "scheduler_failures" {
  display_name = "Cloud Scheduler job failure"
  combiner     = "OR"

  conditions {
    display_name = "Cloud Scheduler job attempt failed"

    condition_matched_log {
      filter = "resource.type=\"cloud_scheduler_job\" AND severity>=ERROR"

      label_extractors = {
        environment = "REGEXP_EXTRACT(resource.labels.job_id, \"^(${var.staging_project_name}|${var.production_project_name})\")"
        job_id      = "EXTRACT(resource.labels.job_id)"
      }
    }
  }

  alert_strategy {
    notification_rate_limit {
      period = "300s"
    }
    auto_close = "1800s"
  }

  documentation {
    content = "Cloud Scheduler job $${log.extracted_label.job_id} failed in environment $${log.extracted_label.environment}. Check its logs in Cloud Logging for the failed attempt."
  }

  notification_channels = local.notification_channel_ids
}

# A Cloud Run job killed by the kernel OOM killer logs "Container terminated on
# signal 9" and exits without raising in Python, so it fails silently. 
# This policy alerts on that log entry.
resource "google_monitoring_alert_policy" "cloudrun_job_killed" {
  display_name = "Cloud Run job killed on signal 9 (likely out of memory)"
  combiner     = "OR"

  conditions {
    display_name = "Cloud Run job container killed on signal 9"

    condition_matched_log {
      filter = "resource.type=\"cloud_run_job\" AND textPayload:\"terminated on signal 9\""

      label_extractors = {
        environment = "REGEXP_EXTRACT(resource.labels.job_name, \"^(?:x30-)?(${trimprefix(var.staging_project_name, "x30-")}|${trimprefix(var.production_project_name, "x30-")})-\")"
        job_name    = "EXTRACT(resource.labels.job_name)"
      }
    }
  }

  alert_strategy {
    notification_rate_limit {
      period = "300s"
    }
    auto_close = "1800s"
  }

  documentation {
    content = "SIGKILL - Cloud Run job $${log.extracted_label.job_name} was killed on signal 9 in environment $${log.extracted_label.environment}. That is usually the kernel OOM killer, but a timeout or a cancelled execution also terminates on signal 9."
  }

  notification_channels = local.notification_channel_ids
}

resource "google_monitoring_alert_policy" "cloudsql_high_cpu" {
  display_name = "Cloud SQL high CPU utilization"
  combiner     = "OR"

  conditions {
    display_name = "Cloud SQL CPU above 75% for 5 minutes"

    condition_threshold {
      filter          = "resource.type = \"cloudsql_database\" AND metric.type = \"cloudsql.googleapis.com/database/cpu/utilization\""
      comparison      = "COMPARISON_GT"
      threshold_value = 0.75
      duration        = "300s"

      aggregations {
        alignment_period   = "60s"
        per_series_aligner = "ALIGN_MEAN"
      }

      trigger {
        count = 1
      }
    }
  }

  alert_strategy {
    auto_close = "1800s"
  }

  documentation {
    content = "Cloud SQL instance $${resource.label.database_id} has been above 75% CPU for 5 minutes."
  }

  notification_channels = local.notification_channel_ids
}
