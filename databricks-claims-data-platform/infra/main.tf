# Databricks / Azure lakehouse infrastructure (plan-only — NOT applied).
# Declares the resources the pipeline maps to: resource group, ADLS Gen2
# storage, Azure Data Factory, Synapse workspace, and a Databricks workspace.
# Run `terraform plan` to review; nothing here provisions real cloud resources.

terraform {
  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = "~> 3.0" }
    databricks = { source = "databricks/databricks", version = "~> 1.0" }
  }
}

variable "location" { default = "East US" }
variable "environment" { default = "dev" }

resource "azurerm_resource_group" "claims" {
  name     = "rg-claims-${var.environment}"
  location = var.location
}

resource "azurerm_storage_account" "lake" {
  name                     = "stclaims${var.environment}"
  resource_group_name      = azurerm_resource_group.claims.name
  location                 = var.location
  account_tier             = "Standard"
  account_replication_type = "LRS"
  is_hns_enabled           = true # ADLS Gen2 hierarchical namespace
}

resource "azurerm_storage_data_lake_gen2_filesystem" "bronze" {
  name               = "bronze"
  storage_account_id = azurerm_storage_account.lake.id
}

resource "azurerm_storage_data_lake_gen2_filesystem" "silver" {
  name               = "silver"
  storage_account_id = azurerm_storage_account.lake.id
}

resource "azurerm_storage_data_lake_gen2_filesystem" "gold" {
  name               = "gold"
  storage_account_id = azurerm_storage_account.lake.id
}

resource "azurerm_data_factory" "claims" {
  name                = "adf-claims-${var.environment}"
  location            = var.location
  resource_group_name = azurerm_resource_group.claims.name
}

resource "azurerm_synapse_workspace" "claims" {
  name                                 = "syn-claims-${var.environment}"
  resource_group_name                  = azurerm_resource_group.claims.name
  location                             = var.location
  storage_data_lake_gen2_filesystem_id = azurerm_storage_data_lake_gen2_filesystem.gold.id
  sql_administrator_login              = "sqladmin"
  sql_administrator_login_password     = var.synapse_sql_password
}

resource "databricks_workspace" "claims" {
  name                = "dbw-claims-${var.environment}"
  resource_group_name = azurerm_resource_group.claims.name
  location            = var.location
  sku                 = "standard"
}

# Platform administration (added Dec 5, 2026) — Unity Catalog governance and
# cluster-policy enforcement for the lakehouse. Plan-only, like the rest of
# infra/: nothing here provisions real cloud resources.
resource "databricks_catalog" "claims" {
  name         = "claims"
  comment      = "Governed lakehouse catalog: bronze, silver, gold schemas"
  force_destroy = true
}

resource "databricks_schema" "bronze" {
  catalog_name = databricks_catalog.claims.name
  name         = "bronze"
}

resource "databricks_schema" "silver" {
  catalog_name = databricks_catalog.claims.name
  name         = "silver"
}

resource "databricks_schema" "gold" {
  catalog_name = databricks_catalog.claims.name
  name         = "gold"
}

resource "databricks_grants" "gold_read" {
  catalog = databricks_catalog.claims.name
  grant {
    principal  = "analysts"
    privileges = ["USE CATALOG", "USE SCHEMA", "SELECT"]
  }
}

resource "databricks_service_principal" "ingest" {
  display_name = "claims-ingest-sp"
}

resource "databricks_cluster_policy" "standard" {
  name = "claims-standard-policy"
  definition = jsonencode({
    "node_type_id" : { "type" : "allowlist", "values" : ["Standard_DS3_v2", "Standard_DS4_v2"] },
    "num_workers" : { "type" : "range", "maxValue" : 8, "defaultValue" : 4 },
    "autotermination_minutes" : { "type" : "range", "maxValue" : 60, "defaultValue" : 30 },
    "spark_version" : { "type" : "fixed", "value" : "14.3.x-gpu-ml-scala2.12", "hidden" : true },
    "data_security_mode" : { "type" : "fixed", "value" : "SINGLE_USER" }
  })
}
