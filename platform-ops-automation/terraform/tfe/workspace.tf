# Terraform Enterprise workspace for the Platform Ops Automation demo
# project (Adobe Cloud Operations Enablement Services layer).
#
# Demo HCL only — no Terraform binary is invoked, no Terraform Cloud /
# Terraform Enterprise account is contacted, and no real infrastructure
# is described. The workspace models the shared platform service the
# ops.cloud_enablement module plans, policy-checks and applies.

terraform {
  required_version = ">= 1.5.0"

  cloud {
    organization = "adobe-demo"

    workspaces {
      name = "platform-ops-prod"
    }
  }
}

variable "instance_count" {
  description = "Number of platform service instances."
  type        = number
  default     = 3
}

variable "instance_type" {
  description = "Instance type for the platform service."
  type        = string
  default     = "m6i.large"
}

variable "region" {
  description = "Approved deployment region (aws us-west-2 / us-east-1, azure westus2 / eastus)."
  type        = string
  default     = "us-west-2"
}

variable "monthly_cost_cap_usd" {
  description = "Monthly cost cap enforced by the workspace policy check."
  type        = number
  default     = 5000
}

# Tags required on every resource by the policy check in
# ops/cloud_enablement.py: Environment, Owner, CostCenter
# (lowercase env / owner / costcenter keys in the module).
locals {
  required_tags = {
    env        = "prod"
    owner      = "cloud-ops"
    costcenter = "cc-100"
  }
}
