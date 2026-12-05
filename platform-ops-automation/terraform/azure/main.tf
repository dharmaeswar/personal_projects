# Azure platform module — AKS, Key Vault, Container Registry, Storage,
// Redis, Service Bus, Cosmos DB, Log Analytics and Application Insights.
// Added Dec 5, 2026, for a Merative Senior DevOps Engineer application:
// Merative's posting asks for Terraform on Azure (AKS, Cosmos DB,
// Key Vault, Service Bus, Storage, Redis, Container Registry and
// Azure Monitor) for development and test environments, with a clean
// hand-off into a central deployment-automation team. Demo HCL only:
// nothing here is applied to a real Azure subscription and no
// production Azure experience is claimed.

terraform {
  required_version = ">= 1.5.0"
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 3.0"
    }
  }
}

variable "environment" {
  type    = string
  default = "dev"

  validation {
    condition     = contains(["dev", "test", "prod"], var.environment)
    error_message = "environment must be dev, test or prod."
  }
}

variable "location" {
  type    = string
  default = "eastus2"
}

variable "aks_version" {
  type    = string
  default = "1.31"
}

variable "node_min_count" {
  type    = number
  default = 2
}

variable "node_max_count" {
  type    = number
  default = 5
}

variable "tenant_mode" {
  type    = string
  default = "pooled"

  validation {
    condition     = contains(["pooled", "dedicated"], var.tenant_mode)
    error_message = "tenant_mode must be pooled (multi-tenant) or dedicated (single-tenant)."
  }
}

locals {
  name_prefix = "merge-${var.environment}"
  tags = {
    Environment = var.environment
    Owner       = "platform-engineering"
    CostCenter  = "engineering"
  }
}

resource "azurerm_resource_group" "platform" {
  name     = "${local.name_prefix}-rg"
  location = var.location
  tags     = local.tags
}

resource "azurerm_virtual_network" "platform" {
  name                = "${local.name_prefix}-vnet"
  address_space       = ["10.20.0.0/16"]
  location            = azurerm_resource_group.platform.location
  resource_group_name = azurerm_resource_group.platform.name
  tags                = local.tags
}

resource "azurerm_subnet" "aks" {
  name                 = "${local.name_prefix}-aks-subnet"
  resource_group_name  = azurerm_resource_group.platform.name
  virtual_network_name = azurerm_virtual_network.platform.name
  address_prefixes     = ["10.20.0.0/20"]
}

resource "azurerm_subnet" "private_endpoints" {
  name                 = "${local.name_prefix}-pe-subnet"
  resource_group_name  = azurerm_resource_group.platform.name
  virtual_network_name = azurerm_virtual_network.platform.name
  address_prefixes     = ["10.20.16.0/24"]
}

resource "azurerm_kubernetes_cluster" "platform" {
  name                = "${local.name_prefix}-aks"
  location            = azurerm_resource_group.platform.location
  resource_group_name = azurerm_resource_group.platform.name
  dns_prefix          = "${local.name_prefix}-aks"
  kubernetes_version  = var.aks_version
  tags                = local.tags

  private_cluster_enabled = true

  default_node_pool {
    name                = "system"
    node_count          = var.node_min_count
    min_count           = var.node_min_count
    max_count           = var.node_max_count
    vm_size             = "Standard_D4s_v5"
    vnet_subnet_id      = azurerm_subnet.aks.id
    enable_auto_scaling = true
    zones               = ["1", "2", "3"]
  }

  identity {
    type = "SystemAssigned"
  }

  oidc_issuer_enabled       = true
  workload_identity_enabled = true

  network_profile {
    network_plugin = "azure"
    network_policy = "azure"
    dns_service_ip = "10.20.64.10"
    service_cidr   = "10.20.64.0/19"
  }

  oms_agent {
    log_analytics_workspace_id = azurerm_log_analytics_workspace.platform.id
  }
}

resource "azurerm_key_vault" "platform" {
  name                       = "${local.name_prefix}-kv"
  location                   = azurerm_resource_group.platform.location
  resource_group_name        = azurerm_resource_group.platform.name
  tenant_id                  = data.azurerm_client_config.current.tenant_id
  sku_name                   = "standard"
  soft_delete_retention_days = 90
  purge_protection_enabled   = true
  enable_rbac_authorization  = true
  tags                       = local.tags

  network_acls {
    default_action = "Deny"
    bypass         = "AzureServices"
  }
}

resource "azurerm_private_endpoint" "key_vault" {
  name                = "${local.name_prefix}-kv-pe"
  location            = azurerm_resource_group.platform.location
  resource_group_name = azurerm_resource_group.platform.name
  subnet_id           = azurerm_subnet.private_endpoints.id
  tags                = local.tags

  private_service_connection {
    name                           = "${local.name_prefix}-kv-psc"
    private_connection_resource_id = azurerm_key_vault.platform.id
    subresource_names              = ["vault"]
    is_manual_connection           = false
  }
}

resource "azurerm_container_registry" "platform" {
  name                = "${replace(local.name_prefix, "-", "")}acr"
  resource_group_name = azurerm_resource_group.platform.name
  location            = azurerm_resource_group.platform.location
  sku                 = "Premium"
  admin_enabled       = false
  tags                = local.tags
}

resource "azurerm_private_endpoint" "registry" {
  name                = "${local.name_prefix}-acr-pe"
  location            = azurerm_resource_group.platform.location
  resource_group_name = azurerm_resource_group.platform.name
  subnet_id           = azurerm_subnet.private_endpoints.id
  tags                = local.tags

  private_service_connection {
    name                           = "${local.name_prefix}-acr-psc"
    private_connection_resource_id = azurerm_container_registry.platform.id
    subresource_names              = ["registry"]
    is_manual_connection           = false
  }
}

resource "azurerm_storage_account" "platform" {
  name                     = "${replace(local.name_prefix, "-", "")}st"
  resource_group_name      = azurerm_resource_group.platform.name
  location                 = azurerm_resource_group.platform.location
  account_tier             = "Standard"
  account_replication_type = "GRS"
  min_tls_version          = "TLS1_2"
  tags                     = local.tags
}

resource "azurerm_redis_cache" "platform" {
  name                = "${local.name_prefix}-redis"
  location            = azurerm_resource_group.platform.location
  resource_group_name = azurerm_resource_group.platform.name
  capacity            = 1
  family              = "C"
  sku_name            = "Standard"
  enable_non_ssl_port = false
  minimum_tls_version = "1.2"
  tags                = local.tags
}

resource "azurerm_servicebus_namespace" "platform" {
  name                = "${local.name_prefix}-sb"
  location            = azurerm_resource_group.platform.location
  resource_group_name = azurerm_resource_group.platform.name
  sku                 = "Standard"
  tags                = local.tags
}

resource "azurerm_cosmosdb_account" "platform" {
  name                = "${local.name_prefix}-cosmos"
  location            = azurerm_resource_group.platform.location
  resource_group_name = azurerm_resource_group.platform.name
  offer_type          = "Standard"
  kind                = "GlobalDocumentDB"
  tags                = local.tags

  consistency_policy {
    consistency_level = "Session"
  }

  geo_location {
    location          = azurerm_resource_group.platform.location
    failover_priority = 0
  }
}

resource "azurerm_log_analytics_workspace" "platform" {
  name                = "${local.name_prefix}-law"
  location            = azurerm_resource_group.platform.location
  resource_group_name = azurerm_resource_group.platform.name
  sku                 = "PerGB2018"
  retention_in_days   = 30
  tags                = local.tags
}

resource "azurerm_application_insights" "platform" {
  name                = "${local.name_prefix}-appi"
  location            = azurerm_resource_group.platform.location
  resource_group_name = azurerm_resource_group.platform.name
  workspace_id        = azurerm_log_analytics_workspace.platform.id
  application_type    = "web"
  tags                = local.tags
}

data "azurerm_client_config" "current" {
}

output "aks_cluster_name" {
  value = azurerm_kubernetes_cluster.platform.name
}

output "key_vault_uri" {
  value = azurerm_key_vault.platform.vault_uri
}

output "container_registry_login_server" {
  value = azurerm_container_registry.platform.login_server
}
