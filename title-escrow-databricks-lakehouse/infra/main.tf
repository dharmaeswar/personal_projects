# Plan-only Terraform for the Azure Databricks title lakehouse.
# Nothing is provisioned by this file; it documents the intended infra.
terraform {
  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = "~> 3.0" }
    databricks = { source = "databricks/databricks", version = "~> 1.0" }
  }
}

resource "azurerm_resource_group" "title" {
  name     = "rg-title-lakehouse"
  location = "West US 2"
}

resource "azurerm_storage_account" "lake" {
  name                     = "sttitlelakehouse"
  resource_group_name      = azurerm_resource_group.title.name
  location                 = azurerm_resource_group.title.location
  account_tier             = "Standard"
  account_replication_type = "GRS"
  is_hns_enabled           = true # ADLS Gen2: bronze / silver / gold containers
}

resource "databricks_workspace" "title" {
  name                = "dbw-title-lakehouse"
  resource_group_name = azurerm_resource_group.title.name
  location            = azurerm_resource_group.title.location
  sku                 = "premium" # Unity Catalog requires Premium
}
