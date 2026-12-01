terraform {
  required_version = ">= 1.5"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.aws_region
}

# Model artifact store: versioned, encrypted, private.
resource "aws_s3_bucket" "model_artifacts" {
  bucket = "${var.project}-model-artifacts"
  versioning {
    enabled = true
  }
}

# Experiment-tracking + registry database.
resource "aws_rds_cluster" "mlflow_db" {
  cluster_identifier = "${var.project}-mlflow"
  engine             = "aurora-postgresql"
  master_username    = var.db_username
  master_password    = var.db_password
}

# Kubernetes cluster that runs the serving workloads.
resource "aws_eks_cluster" "serving" {
  name     = "${var.project}-eks"
  version  = "1.31"
  role_arn = var.eks_role_arn
  vpc_config {
    subnet_ids = var.subnet_ids
  }
}

# Container registry for versioned serving images.
resource "aws_ecr_repository" "serving" {
  name = "${var.project}-serving"
}
