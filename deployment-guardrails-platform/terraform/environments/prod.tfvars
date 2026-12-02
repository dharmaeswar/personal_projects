# Prod workspace values for the guardrails platform.
# Apply with: terraform workspace select prod && terraform apply -var-file=environments/prod.tfvars
environment = "prod"
image_tag   = "latest"
region      = "us-east-1"
