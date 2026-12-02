# Terraform workspaces: one configuration, three environments.
#
# Usage:
#   terraform workspace new dev       # then apply -var-file=environments/dev.tfvars
#   terraform workspace new staging   # then apply -var-file=environments/staging.tfvars
#   terraform workspace new prod      # then apply -var-file=environments/prod.tfvars
#
# The workspace name picks the settings below, so dev stays small
# and cheap (1 task, 7-day logs, Container Insights off) while prod
# runs 3 tasks with 90-day logs and Container Insights on. The
# tfvars files in environments/ set the matching environment name,
# image tag, and region for each workspace. Nothing here contacts a
# real AWS account; `terraform plan` is the check.
locals {
  workspace_settings = {
    dev = {
      desired_count      = 1
      log_retention_days = 7
      container_insights = "disabled"
    }
    staging = {
      desired_count      = 2
      log_retention_days = 30
      container_insights = "enabled"
    }
    prod = {
      desired_count      = 3
      log_retention_days = 90
      container_insights = "enabled"
    }
  }

  # The active workspace selects its settings; an unknown workspace
  # falls back to staging so a typo never silently runs prod sizing.
  current_settings = lookup(
    local.workspace_settings,
    terraform.workspace,
    local.workspace_settings["staging"],
  )
}
