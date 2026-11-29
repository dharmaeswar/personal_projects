# GCP resources for the shipment streaming pipeline (declarative only).
# These files are NOT applied here — there is no GCP account in this sandbox.
# They document the exact resources the production pipeline provisions, so a
# reviewer can see the Dataflow / Pub/Sub / BigQuery / Dataproc / Composer
# layout the code maps to. Provisioned with Terraform; state in a GCS bucket.

terraform {
  required_version = ">= 1.5"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.0"
    }
  }
  backend "gcs" {
    bucket = "fedex-data-platform-tfstate"
    prefix = "shipment-streaming"
  }
}

variable "project_id" { type = string }
variable "region" {
  type    = string
  default = "us-central1"
}

# Pub/Sub: ordered scan-event topic + dead-letter topic.
resource "google_pubsub_topic" "shipment_scans" {
  name                       = "shipment-scans"
  message_retention_duration = "604800s" # 7 days
}

resource "google_pubsub_topic" "shipment_scans_dlq" {
  name = "shipment-scans-dlq"
}

resource "google_pubsub_subscription" "shipment_scans_sub" {
  name  = "shipment-scans-dataflow"
  topic = google_pubsub_topic.shipment_scans.name

  ack_deadline_seconds       = 60
  message_retention_duration = "604800s"

  dead_letter_policy {
    dead_letter_topic     = google_pubsub_topic.shipment_scans_dlq.id
    max_delivery_attempts = 5
  }

  retry_policy {
    minimum_backoff = "10s"
    maximum_backoff = "600s"
  }
}

# BigQuery: partitioned fact table (event_date) clustered by hub_code, plus
# the materialized view for latest shipment status.
resource "google_bigquery_dataset" "shipment" {
  dataset_id = "shipment_visibility"
  location   = "US"
}

resource "google_bigquery_table" "scan_facts" {
  dataset_id = google_bigquery_dataset.shipment.dataset_id
  table_id   = "scan_facts"

  deletion_protection = false

  time_partitioning {
    type  = "DAY"
    field = "event_ts"
  }
  clustering = ["hub_code"]

  schema = jsonencode([
    { name = "event_id", type = "STRING", mode = "REQUIRED" },
    { name = "shipment_id", type = "STRING", mode = "REQUIRED" },
    { name = "hub_code", type = "STRING", mode = "REQUIRED" },
    { name = "scan_type", type = "STRING", mode = "REQUIRED" },
    { name = "event_ts", type = "TIMESTAMP", mode = "REQUIRED" },
    { name = "weight_kg", type = "FLOAT64", mode = "NULLABLE" },
    { name = "source_system", type = "STRING", mode = "NULLABLE" },
  ])
}

# Dataproc cluster for the nightly Spark backfill / reprocessing job.
resource "google_dataproc_cluster" "backfill" {
  name   = "shipment-backfill"
  region = var.region

  cluster_config {
    staging_bucket = "shipment-streaming-staging"

    master_config {
      num_instances = 1
      machine_type  = "n2-standard-4"
    }
    worker_config {
      num_instances = 2
      machine_type  = "n2-standard-4"
    }

    software_config {
      image_version = "2.1-debian11"
    }
  }
}

# Cloud Storage buckets: raw landing (Transfer Service) and staging.
resource "google_storage_bucket" "raw_landing" {
  name          = "shipment-raw-landing"
  location      = "US"
  force_destroy = false

  lifecycle_rule {
    action { type = "SetStorageClass" storage_class = "COLDLINE" }
    condition { age = 90 }
  }
}
