variable "aws_region" {
  description = "AWS region for the Venmo Platform stack"
  type        = string
  default     = "us-west-2"
}

variable "api_image" {
  description = "Container image for the Venmo API service"
  type        = string
  default     = "venmo-platform-api"
}

variable "db_username" {
  description = "Postgres master username (ledger database)"
  type        = string
  default     = "venmo_app"
}

variable "db_password" {
  description = "Postgres master password — set via TF_VAR_db_password, never committed"
  type        = string
  sensitive   = true
}
