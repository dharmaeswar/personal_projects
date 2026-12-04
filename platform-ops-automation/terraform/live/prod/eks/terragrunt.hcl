# EKS stack for prod — depends on the VPC stack, passes its outputs in.
# Demo config only: no real AWS account is contacted.

include "root" {
  path = find_in_parent_folders()
}

dependency "vpc" {
  config_path = "../vpc"

  mock_outputs = {
    vpc_id             = "vpc-00000000000000000"
    private_subnet_ids = ["subnet-00000000000000001", "subnet-00000000000000002"]
  }
}

terraform {
  source = "../../../modules/eks"
}

inputs = {
  cluster_name       = "platform-ops-prod"
  cluster_version    = "1.31"
  vpc_id             = dependency.vpc.outputs.vpc_id
  private_subnet_ids = dependency.vpc.outputs.private_subnet_ids
  node_instance_types = ["t3.large"]
  node_min_size      = 2
  node_max_size      = 6
  tags = {
    Environment = "prod"
    Owner       = "platform"
    CostCenter  = "platform-infra"
  }
}
