# Azure infrastructure for the AI platform service (template).
# Fill in the subscription values before applying; no real credentials
# are stored here.

terraform {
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

variable "location" {
  type    = string
  default = "South Central US"
}

resource "azurerm_resource_group" "ai_platform" {
  name     = "rg-ai-platform"
  location = var.location
}

resource "azurerm_container_registry" "ai_platform" {
  name                = "acraiplatform"
  resource_group_name = azurerm_resource_group.ai_platform.name
  location            = azurerm_resource_group.ai_platform.location
  sku                 = "Standard"
}

resource "azurerm_kubernetes_cluster" "ai_platform" {
  name                = "aks-ai-platform"
  location            = azurerm_resource_group.ai_platform.location
  resource_group_name = azurerm_resource_group.ai_platform.name
  dns_prefix          = "aks-ai-platform"

  default_node_pool {
    name       = "default"
    node_count = 3
    vm_size    = "Standard_D4s_v5"
  }

  identity {
    type = "SystemAssigned"
  }
}
