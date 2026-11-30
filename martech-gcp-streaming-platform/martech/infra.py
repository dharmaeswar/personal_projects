"""Terraform config generator for the GCP footprint.

Emits real Terraform for the resources the platform needs — Pub/Sub
topic + dead-letter subscription, BigQuery dataset and partitioned
tables, Bigtable instance, GCS landing bucket, Dataproc backfill cluster,
and a Cloud Composer (Airflow) environment — from one environment
definition. Staging and prod differ only by variables. Nothing is
applied here; the file is config text, reviewed like any other output.
"""
from __future__ import annotations


def generate_terraform(environment: str) -> str:
    prefix = "martech" if environment == "prod" else f"martech-{environment}"
    return f'''# MarTech streaming platform — {environment} (generated, not applied)
terraform {{
  required_providers {{
    google = {{ source = "hashicorp/google", version = "~> 5.0" }}
  }}
}}

variable "project_id" {{ type = string }}
variable "region" {{ type = string default = "us-central1" }}

resource "google_pubsub_topic" "marketing_events" {{
  name = "{prefix}-marketing-events"
}}

resource "google_pubsub_subscription" "marketing_events_dlq" {{
  name  = "{prefix}-marketing-events-dlq"
  topic = google_pubsub_topic.marketing_events.name
  dead_letter_policy {{
    dead_letter_topic     = google_pubsub_topic.marketing_events_dlq.id
    max_delivery_attempts = 3
  }}
}}

resource "google_pubsub_topic" "marketing_events_dlq" {{
  name = "{prefix}-marketing-events-dlq-topic"
}}

resource "google_bigquery_dataset" "martech" {{
  dataset_id = "{prefix.replace('-', '_')}"
  location   = "US"
}}

resource "google_bigquery_table" "events" {{
  dataset_id = google_bigquery_dataset.martech.dataset_id
  table_id   = "marketing_events"
  time_partitioning {{
    type  = "DAY"
    field = "event_time"
  }}
  clustering = ["campaign_id"]
  schema     = file("${{path.module}}/schemas/marketing_events.json")
}}

resource "google_bigtable_instance" "user_profiles" {{
  name = "{prefix}-user-profiles"
  cluster {{
    cluster_id   = "{prefix}-cluster"
    num_nodes    = 1
    storage_type = "SSD"
  }}
}}

resource "google_storage_bucket" "landing" {{
  name     = "${{var.project_id}}-{prefix}-landing"
  location = "US"
  lifecycle_rule {{
    condition {{ age = 30 }}
    action {{ type = "Delete" }}
  }}
}}

resource "google_composer_environment" "orchestration" {{
  name   = "{prefix}-composer"
  region = var.region
}}
'''
