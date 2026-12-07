variable "project_name" {
  description = "Service name used in resource names and tags."
  type        = string
  default     = "lifesciences-clinical-data-service"
}

variable "environment" {
  description = "Deployment environment."
  type        = string
  default     = "dev"
}

variable "aws_region" {
  description = "AWS region for all resources."
  type        = string
  default     = "us-east-1"
}

variable "db_instance_class" {
  description = "RDS instance class for the clinical store."
  type        = string
  default     = "db.t3.micro"
}

variable "db_username" {
  description = "Master username for the clinical database."
  type        = string
  default     = "clinical_admin"
}

variable "db_password" {
  description = "Master password for the clinical database (secret)."
  type        = string
  sensitive   = true
}

variable "api_image_uri" {
  description = "Container image URI for the API Lambda, built by GitLab CI."
  type        = string
  default     = ""
}
