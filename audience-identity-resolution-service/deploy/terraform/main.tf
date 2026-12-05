# Terraform skeleton for the identity service on AWS.
#
# Skeleton only: values are variables, no state backend is configured,
# and this has NOT been applied to a real account. It shows the shape
# of the infrastructure described in deploy/aws.md.

terraform {
  required_version = ">= 1.5"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

variable "environment" {
  type    = string
  default = "dev"
}

variable "db_username" {
  type = string
}

variable "db_password" {
  type      = string
  sensitive = true
}

provider "aws" {
  region = "us-east-1"
}

# PostgreSQL for identity_events / identity_clusters / identity_links /
# audience_exports (DDL: identity_service/storage.py POSTGRES_DDL).
resource "aws_db_instance" "identity" {
  identifier             = "identity-${var.environment}"
  engine                 = "postgres"
  engine_version         = "16"
  instance_class         = "db.t3.micro"
  allocated_storage      = 20
  db_name                = "identity"
  username               = var.db_username
  password               = var.db_password
  publicly_accessible    = false
  deletion_protection    = true
  skip_final_snapshot    = false
  storage_encrypted      = true
  vpc_security_group_ids = [aws_security_group.db.id]
}

# Audience export bucket: CSV + reconciliation manifest per segment.
resource "aws_s3_bucket" "audience_exports" {
  bucket = "audience-exports-${var.environment}"
}

resource "aws_s3_bucket_versioning" "audience_exports" {
  bucket = aws_s3_bucket.audience_exports.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_security_group" "db" {
  name        = "identity-db-${var.environment}"
  description = "Postgres access from the ECS service only"

  ingress {
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.service.id]
  }
}

resource "aws_security_group" "service" {
  name        = "identity-service-${var.environment}"
  description = "Identity API tasks"
}

resource "aws_ecs_cluster" "identity" {
  name = "identity-${var.environment}"
}

# The ECS service / task definition, ALB, and API Gateway wiring are
# intentionally left out of this skeleton: they need the VPC, subnets,
# and container image URI of a real account, and inventing those here
# would look like a deployment that does not exist.
