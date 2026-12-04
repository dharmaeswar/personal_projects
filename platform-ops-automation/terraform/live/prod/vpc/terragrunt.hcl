# VPC stack for prod.
# Demo config only: no real AWS account is contacted.

include "root" {
  path = find_in_parent_folders()
}

terraform {
  source = "../../../modules/vpc"
}

inputs = {
  name       = "platform-ops-prod"
  cidr_block = "10.0.0.0/16"
  az_count   = 3
  tags = {
    Environment = "prod"
    Owner       = "platform"
    CostCenter  = "platform-infra"
  }
}
