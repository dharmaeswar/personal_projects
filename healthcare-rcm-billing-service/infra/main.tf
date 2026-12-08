# Terraform for the RCM billing service (Azure) — plan-only.
#
# Declares the resources the JD names: Azure SQL + PostgreSQL for the
# claim/remittance store, Azure Service Bus topics for claim.submitted and
# remittance.posted, and a Container App for the API. Nothing here is
# applied: no credentials, no subscription, no state backend. Run
# `terraform plan` to validate the shape only.

terraform {
  required_version = ">= 1.5"
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }
  }
}

provider "azurerm" {
  features {}
}

variable "environment" {
  type    = string
  default = "dev"
}

variable "location" {
  type    = string
  default = "centralus"
}

variable "sql_admin_password" {
  type      = string
  sensitive = true
  default   = null # supply via TF_VAR_sql_admin_password at plan time; never commit
}

resource "azurerm_resource_group" "rcm" {
  name     = "rg-rcm-billing-${var.environment}"
  location = var.location
}

resource "azurerm_mssql_server" "claims" {
  name                         = "sql-rcm-billing-${var.environment}"
  resource_group_name          = azurerm_resource_group.rcm.name
  location                     = azurerm_resource_group.rcm.location
  version                      = "12.0"
  administrator_login          = "rcmadmin"
  administrator_login_password = var.sql_admin_password
}

resource "azurerm_mssql_database" "claims" {
  name      = "claims"
  server_id = azurerm_mssql_server.claims.id
  sku_name  = "S0"
}

resource "azurerm_postgresql_flexible_server" "analytics" {
  name                   = "psql-rcm-billing-${var.environment}"
  resource_group_name    = azurerm_resource_group.rcm.name
  location               = azurerm_resource_group.rcm.location
  version                = "16"
  administrator_login    = "rcmadmin"
  administrator_password = var.sql_admin_password
  storage_mb             = 32768
  sku_name               = "B_Standard_B1ms"
}

resource "azurerm_servicebus_namespace" "events" {
  name                = "sb-rcm-billing-${var.environment}"
  resource_group_name = azurerm_resource_group.rcm.name
  location            = azurerm_resource_group.rcm.location
  sku                 = "Standard"
}

resource "azurerm_servicebus_topic" "claim_submitted" {
  name         = "claim.submitted"
  namespace_id = azurerm_servicebus_namespace.events.id
}

resource "azurerm_servicebus_topic" "remittance_posted" {
  name         = "remittance.posted"
  namespace_id = azurerm_servicebus_namespace.events.id
}

resource "azurerm_container_app_environment" "rcm" {
  name                = "cae-rcm-billing-${var.environment}"
  resource_group_name = azurerm_resource_group.rcm.name
  location            = azurerm_resource_group.rcm.location
}

output "servicebus_namespace" {
  value = azurerm_servicebus_namespace.events.name
}

output "sql_server_fqdn" {
  value = azurerm_mssql_server.claims.fully_qualified_domain_name
}
