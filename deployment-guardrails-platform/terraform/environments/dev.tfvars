# Dev workspace values for the guardrails platform.
# Apply with: terraform workspace select dev && terraform apply -var-file=environments/dev.tfvars
environment = "dev"
image_tag   = "latest"
region      = "us-east-1"
