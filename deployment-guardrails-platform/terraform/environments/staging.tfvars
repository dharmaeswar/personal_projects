# Staging workspace values for the guardrails platform.
# Apply with: terraform workspace select staging && terraform apply -var-file=environments/staging.tfvars
environment = "staging"
image_tag   = "latest"
region      = "us-east-1"
