output "api_cluster" {
  value = aws_ecs_cluster.venmo.name
}

output "ledger_database" {
  value = aws_db_instance.venmo.address
}

output "redis_endpoint" {
  value = aws_elasticache_cluster.venmo.cache_nodes[0].address
}

output "kafka_bootstrap_brokers" {
  value = aws_msk_cluster.venmo.bootstrap_brokers
}

output "payments_dlq_url" {
  value = aws_sqs_queue.payments_dlq.url
}
