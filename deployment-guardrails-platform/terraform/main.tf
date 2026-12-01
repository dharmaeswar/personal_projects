# Terraform: AWS infrastructure for the Deployment Guardrails Platform.
#
# Provisions the container platform the guardrails service runs on:
# an ECR repository for the image, an ECS cluster with a Fargate
# service, the task execution IAM role, a CloudWatch log group, and
# the security group the service runs behind. The Kubernetes
# manifests in k8s/ are the equivalent workload definition for an
# EKS cluster; this module covers the ECS side named in the Okta
# Cloud Tooling & Pipelines posting (AWS ECS and EKS).
#
# Demo / portfolio template only: no real AWS account is contacted,
# no state backend is configured, and `terraform plan` is the check
# that the configuration is valid. Fill in real values for
# image_tag / region before applying anywhere real.
terraform {
  required_version = ">= 1.5"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

variable "region" {
  description = "AWS region for the guardrails platform."
  type        = string
  default     = "us-east-1"
}

variable "image_tag" {
  description = "Tag of the deployment-guardrails image in ECR."
  type        = string
  default     = "latest"
}

variable "desired_count" {
  description = "Number of guardrails service tasks to run."
  type        = number
  default     = 2
}

variable "environment" {
  description = "Deployment environment name."
  type        = string
  default     = "demo"
}

provider "aws" {
  region = var.region
}

# Subnets of the default VPC, looked up at plan time instead of
# hard-coded IDs, so the module applies in any account.
data "aws_vpc" "default" {
  default = true
}

data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
}

# Container image registry for the guardrails service.
resource "aws_ecr_repository" "guardrails" {
  name                 = "deployment-guardrails"
  image_tag_mutability = "IMMUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }
}

# ECS cluster hosting the guardrails service.
resource "aws_ecs_cluster" "guardrails" {
  name = "deployment-guardrails-${var.environment}"

  setting {
    name  = "containerInsights"
    value = "enabled"
  }
}

# IAM role the ECS agent uses to pull the image and write logs.
resource "aws_iam_role" "execution" {
  name = "deployment-guardrails-execution-${var.environment}"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ecs-tasks.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy_attachment" "execution" {
  role       = aws_iam_role.execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

# Log group for the service's stdout/stderr.
resource "aws_cloudwatch_log_group" "guardrails" {
  name              = "/ecs/deployment-guardrails-${var.environment}"
  retention_in_days = 14
}

# Task definition: one container, limits inside the platform's own
# guardrails (max 4 vCPU, max 8192 MB — see policies.py).
resource "aws_ecs_task_definition" "guardrails" {
  family                   = "deployment-guardrails"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = "1024"
  memory                   = "2048"
  execution_role_arn       = aws_iam_role.execution.arn

  container_definitions = jsonencode([
    {
      name      = "guardrails"
      image     = "${aws_ecr_repository.guardrails.repository_url}:${var.image_tag}"
      essential = true
      portMappings = [{ containerPort = 8080, protocol = "tcp" }]
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          awslogs-group         = aws_cloudwatch_log_group.guardrails.name
          awslogs-region        = var.region
          awslogs-stream-prefix = "guardrails"
        }
      }
      healthCheck = {
        command     = ["CMD-SHELL", "python -c \"import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=2)\""]
        interval    = 30
        timeout     = 3
        retries     = 3
        startPeriod = 10
      }
    }
  ])
}

# Security group: the service only accepts traffic on 8080 from
# inside the VPC (no public ingress).
resource "aws_security_group" "guardrails" {
  name        = "deployment-guardrails-${var.environment}"
  description = "Guardrails platform service — internal HTTP only."

  ingress {
    description = "Internal HTTP to the health endpoints."
    from_port   = 8080
    to_port     = 8080
    protocol    = "tcp"
    cidr_blocks = ["10.0.0.0/8"]
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

# Fargate service running the guardrails container.
resource "aws_ecs_service" "guardrails" {
  name            = "deployment-guardrails"
  cluster         = aws_ecs_cluster.guardrails.id
  task_definition = aws_ecs_task_definition.guardrails.arn
  desired_count   = var.desired_count
  launch_type     = "FARGATE"

  network_configuration {
    subnets          = data.aws_subnets.default.ids
    security_groups  = [aws_security_group.guardrails.id]
    assign_public_ip = false
  }

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }
}

output "ecr_repository_url" {
  description = "ECR repository URL for the guardrails image."
  value       = aws_ecr_repository.guardrails.repository_url
}

output "ecs_service_name" {
  description = "Name of the ECS service running the guardrails platform."
  value       = aws_ecs_service.guardrails.name
}

output "log_group_name" {
  description = "CloudWatch log group for the guardrails service."
  value       = aws_cloudwatch_log_group.guardrails.name
}
