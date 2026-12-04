# Root Terragrunt config for the prod environment.
# Remote state in S3 with DynamoDB locking; one backend per environment.
# Demo config only: no real AWS account, bucket, or table is contacted.

locals {
  environment = "prod"
  region      = "us-east-1"
  tags = {
    Environment = "prod"
    Owner       = "platform"
    CostCenter  = "platform-infra"
  }
}

remote_state {
  backend = "s3"
  config = {
    bucket         = "platform-ops-tfstate-prod"
    key            = "${path_relative_to_include()}/terraform.tfstate"
    region         = "us-east-1"
    encrypt        = true
    dynamodb_table = "platform-ops-tf-locks"
  }
  generate = {
    path      = "backend.tf"
    if_exists = "overwrite_terragrunt"
  }
}

generate "provider" {
  path      = "provider.tf"
  if_exists = "overwrite_terragrunt"
  contents  = <<-EOF
    provider "aws" {
      region = "us-east-1"
      default_tags {
        tags = {
          Environment = "prod"
          Owner       = "platform"
          CostCenter  = "platform-infra"
        }
      }
    }
  EOF
}
