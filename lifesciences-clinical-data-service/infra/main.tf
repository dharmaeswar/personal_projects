# Terraform for the Life Sciences Clinical Data Service (AWS).
# Declarative config only: it has NOT been applied and creates no real
# AWS resources. Azure support is NOT built (see README honest limits).

terraform {
  required_version = ">= 1.5.0"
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

# Object storage for exported CSV reports.
resource "aws_s3_bucket" "reports" {
  bucket = "${var.project_name}-reports-${var.environment}"
  tags   = { Project = var.project_name, Environment = var.environment }
}

resource "aws_s3_bucket_versioning" "reports" {
  bucket = aws_s3_bucket.reports.id
  versioning_configuration { status = "Enabled" }
}

# Relational store for subjects, visits and lab results.
resource "aws_db_instance" "clinical" {
  identifier     = "${var.project_name}-${var.environment}"
  engine         = "postgres"
  engine_version = "16"
  instance_class = var.db_instance_class
  allocated_storage = 20
  db_name        = "clinical"
  username       = var.db_username
  password       = var.db_password
  skip_final_snapshot = true
  tags           = { Project = var.project_name, Environment = var.environment }
}

# Compute for the API service (container image built in GitLab CI).
resource "aws_lambda_function" "api" {
  function_name = "${var.project_name}-api-${var.environment}"
  role          = aws_iam_role.api.arn
  package_type  = "Image"
  image_uri     = var.api_image_uri
  timeout       = 30
  environment {
    variables = { DB_HOST = aws_db_instance.clinical.address }
  }
  tags = { Project = var.project_name, Environment = var.environment }
}

resource "aws_iam_role" "api" {
  name = "${var.project_name}-api-${var.environment}"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
    }]
  })
}
