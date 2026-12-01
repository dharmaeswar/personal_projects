# Databricks workspace for the Lakehouse POC demo (plan-only).
# Provisions nothing; mirrors the resources the demo would use.
terraform {
  required_providers {
    databricks = {
      source  = "databricks/databricks"
      version = "~> 1.0"
    }
  }
}

resource "databricks_job" "lakehouse_poc" {
  name = "lakehouse-poc-demo"
  task {
    task_key = "medallion_pipeline"
    notebook_task {
      notebook_path = "/Shared/lakehouse-poc/medallion_pipeline"
    }
  }
}

resource "databricks_sql_endpoint" "gold_marts" {
  name             = "gold-marts"
  cluster_size     = "2X-Small"
  auto_stop_mins   = 30
}
