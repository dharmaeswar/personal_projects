# Terraform for the Model API Gateway's Kubernetes clusters.
#
# Provisions one GKE cluster (GCP) and one EKS cluster (AWS) so the
# gateway runs the same way in both clouds, with node pools sized for
# model-serving traffic. This is a portfolio template: it has never
# been applied against a real cloud account, and it holds no
# credentials — set GOOGLE_CREDENTIALS / AWS credentials in the
# environment when applying for real.
#
# Usage:
#   terraform init
#   terraform plan -var="gcp_project=my-project" -var="aws_region=us-east-1"
#   terraform apply

terraform {
  required_version = ">= 1.5"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.0"
    }
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "~> 2.0"
    }
  }
}

provider "google" {
  project = var.gcp_project
  region  = var.gcp_region
}

provider "aws" {
  region = var.aws_region
}

# --- GCP: GKE cluster for the gateway and model-serving workloads ---
module "gke" {
  source  = "terraform-google-modules/kubernetes-engine/google"
  version = "~> 30.0"

  project_id              = var.gcp_project
  name                    = "${var.cluster_name}-gke"
  region                  = var.gcp_region
  regional                = true
  network                 = "default"
  subnetwork              = "default"
  ip_range_pods           = ""
  ip_range_services       = ""
  node_pools = [
    {
      name           = "gateway-pool"
      machine_type   = "e2-standard-4"
      min_count      = var.min_nodes
      max_count      = var.max_nodes
      node_locations = "${var.gcp_region}-a,${var.gcp_region}-b"
      auto_upgrade   = true
    },
  ]
}

# --- AWS: EKS cluster, same shape as the GKE cluster ---
module "eks" {
  source  = "terraform-aws-modules/eks/aws"
  version = "~> 20.0"

  cluster_name    = "${var.cluster_name}-eks"
  cluster_version = "1.30"
  vpc_id          = var.aws_vpc_id
  subnet_ids      = var.aws_subnet_ids

  eks_managed_node_groups = {
    gateway = {
      instance_types = ["t3.large"]
      min_size       = var.min_nodes
      max_size       = var.max_nodes
      desired_size   = var.min_nodes
    }
  }
}

# --- Namespace the gateway deploys into, on both clusters ---
resource "kubernetes_namespace" "gateway" {
  metadata {
    name = "model-api-gateway"
    labels = {
      app = "model-api-gateway"
    }
  }
}
