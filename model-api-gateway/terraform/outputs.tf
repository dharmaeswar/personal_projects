output "gke_cluster_name" {
  description = "Name of the GKE cluster."
  value       = module.gke.name
}

output "gke_endpoint" {
  description = "Endpoint of the GKE cluster."
  value       = module.gke.endpoint
  sensitive   = true
}

output "eks_cluster_name" {
  description = "Name of the EKS cluster."
  value       = module.eks.cluster_name
}

output "eks_cluster_endpoint" {
  description = "Endpoint of the EKS cluster."
  value       = module.eks.cluster_endpoint
  sensitive   = true
}

output "gateway_namespace" {
  description = "Kubernetes namespace the gateway deploys into."
  value       = kubernetes_namespace.gateway.metadata[0].name
}
