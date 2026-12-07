output "reports_bucket" {
  description = "S3 bucket holding exported CSV reports."
  value       = aws_s3_bucket.reports.bucket
}

output "clinical_db_address" {
  description = "RDS endpoint for the clinical store."
  value       = aws_db_instance.clinical.address
}

output "api_function_name" {
  description = "Lambda function serving the API."
  value       = aws_lambda_function.api.function_name
}
