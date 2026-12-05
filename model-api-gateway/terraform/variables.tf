variable "cluster_name" {
  description = "Base name for both clusters (suffixed -gke / -eks)."
  type        = string
  default     = "model-api-gateway"
}

variable "gcp_project" {
  description = "GCP project id for the GKE cluster."
  type        = string
}

variable "gcp_region" {
  description = "GCP region for the GKE cluster."
  type        = string
  default     = "us-central1"
}

variable "aws_region" {
  description = "AWS region for the EKS cluster."
  type        = string
  default     = "us-east-1"
}

variable "aws_vpc_id" {
  description = "VPC id for the EKS cluster."
  type        = string
}

variable "aws_subnet_ids" {
  description = "Subnet ids for the EKS cluster node groups."
  type        = list(string)
}

variable "min_nodes" {
  description = "Minimum nodes per node pool."
  type        = number
  default     = 2
}

variable "max_nodes" {
  description = "Maximum nodes per node pool (autoscaling ceiling)."
  type        = number
  default     = 6
}
