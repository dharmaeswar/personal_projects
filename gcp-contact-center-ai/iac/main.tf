# GCP resources for the contact-center conversational AI service.
# Declared, not applied: no GCP project or credentials are used by this repo.
# Region and project are variables so the same plan deploys anywhere.

terraform {
  required_version = ">= 1.5"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.0"
    }
  }
}

variable "project_id" {
  description = "GCP project that hosts the contact-center service"
  type        = string
}

variable "region" {
  description = "Region for Cloud Run and BigQuery"
  type        = string
  default     = "us-central1"
}

# Cloud Run service hosting the conversation API (contact_ai/service.py).
resource "google_cloud_run_v2_service" "contact_center_ai" {
  name     = "contact-center-ai"
  location = var.region
  project  = var.project_id

  template {
    containers {
      image = "us-central1-docker.pkg.dev/${var.project_id}/contact-center/contact-center-ai:latest"
      resources {
        limits = {
          cpu    = "1"
          memory = "512Mi"
        }
      }
      env {
        name  = "BQ_DATASET"
        value = google_bigquery_dataset.contact_center.dataset_id
      }
    }
    scaling {
      min_instance_count = 0
      max_instance_count = 10
    }
  }

  traffic {
    type    = "TRAFFIC_TARGET_ALLOCATION_TYPE_LATEST"
    percent = 100
  }
}

# BigQuery dataset + table mirroring contact_ai/gcp.py AnalyticsRow.
resource "google_bigquery_dataset" "contact_center" {
  dataset_id = "contact_center"
  project    = var.project_id
  location   = "US"
}

resource "google_bigquery_table" "conversation_events" {
  dataset_id = google_bigquery_dataset.contact_center.dataset_id
  table_id   = "conversation_events"
  project    = var.project_id

  schema = jsonencode([
    { name = "trace_id", type = "STRING", mode = "REQUIRED" },
    { name = "intent", type = "STRING", mode = "REQUIRED" },
    { name = "confidence", type = "FLOAT", mode = "REQUIRED" },
    { name = "authenticated", type = "BOOL", mode = "REQUIRED" },
    { name = "escalated", type = "BOOL", mode = "REQUIRED" },
    { name = "latency_ms", type = "FLOAT", mode = "REQUIRED" },
    { name = "timestamp", type = "TIMESTAMP", mode = "REQUIRED" },
  ])
}

# IAM: members chat, agents escalate and read analytics, admins manage.
resource "google_cloud_run_v2_service_iam_member" "invoker" {
  name     = google_cloud_run_v2_service.contact_center_ai.name
  location = var.region
  project  = var.project_id
  role     = "roles/run.invoker"
  member   = "group:contact-center-agents@example.com"
}

# Log sink: route ERROR entries to a BigQuery table for alerting.
resource "google_logging_project_sink" "contact_center_errors" {
  name        = "contact-center-errors"
  project     = var.project_id
  destination = "bigquery.googleapis.com/projects/${var.project_id}/datasets/${google_bigquery_dataset.contact_center.dataset_id}"
  filter      = "resource.type=\"cloud_run_revision\" AND severity>=ERROR"
}
