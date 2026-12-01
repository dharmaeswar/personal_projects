variable "project" {
  description = "Project name used as a resource prefix"
  type        = string
  default     = "mlops-production-platform"
}

variable "aws_region" {
  description = "AWS region for all resources"
  type        = string
  default     = "us-east-1"
}

variable "db_username" {
  description = "Master username for the MLflow tracking database"
  type        = string
  default     = "mlflow_admin"
}

variable "db_password" {
  description = "Master password for the MLflow tracking database (set via a secret, never in code)"
  type        = string
  sensitive   = true
}

variable "eks_role_arn" {
  description = "IAM role ARN for the EKS cluster"
  type        = string
}

variable "subnet_ids" {
  description = "Subnet IDs for the EKS cluster VPC config"
  type        = list(string)
}
