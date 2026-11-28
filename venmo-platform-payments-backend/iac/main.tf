# Venmo Platform backend — AWS infrastructure as code (Terraform).
# Declarative only: never applied. Models the stack the JD names:
# Python API service, SQL + NoSQL stores, Redis, Kafka, CI/CD, observability.
terraform {
  required_version = ">= 1.5"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.aws_region
}

# --- Network ---
resource "aws_vpc" "venmo" {
  cidr_block           = "10.20.0.0/16"
  enable_dns_hostnames = true
  tags = { Name = "venmo-platform", Service = "venmo-platform" }
}

resource "aws_subnet" "private" {
  count             = 2
  vpc_id            = aws_vpc.venmo.id
  cidr_block        = "10.20.${count.index + 1}.0/24"
  availability_zone = "${var.aws_region}${count.index == 0 ? "a" : "b"}"
  tags = { Name = "venmo-private-${count.index}" }
}

# --- Compute: API service on ECS Fargate ---
resource "aws_ecs_cluster" "venmo" {
  name = "venmo-platform"
}

resource "aws_ecs_service" "api" {
  name            = "venmo-api"
  cluster         = aws_ecs_cluster.venmo.id
  task_definition = aws_ecs_task_definition.api.arn
  desired_count   = 3
  launch_type     = "FARGATE"
  network_configuration {
    subnets          = aws_subnet.private[*].id
    assign_public_ip = false
  }
}

resource "aws_ecs_task_definition" "api" {
  family                   = "venmo-api"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = "512"
  memory                   = "1024"
  container_definitions = jsonencode([
    {
      name      = "venmo-api"
      image     = "${var.api_image}:latest"
      essential = true
      portMappings = [{ containerPort = 8080, protocol = "tcp" }]
      environment = [
        { name = "DATABASE_URL", value = "postgres://${aws_db_instance.venmo.address}/venmo" },
        { name = "REDIS_URL", value = "redis://${aws_elasticache_cluster.venmo.cache_nodes[0].address}:6379" },
        { name = "KAFKA_BOOTSTRAP", value = aws_msk_cluster.venmo.bootstrap_brokers },
      ]
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          awslogs-group         = aws_cloudwatch_log_group.api.name
          awslogs-region        = var.aws_region
          awslogs-stream-prefix = "venmo-api"
        }
      }
    }
  ])
}

# --- Data: Postgres (ledger), Redis (cache + idempotency), MSK Kafka (events) ---
resource "aws_db_instance" "venmo" {
  identifier        = "venmo-ledger"
  engine            = "postgres"
  engine_version    = "16"
  instance_class    = "db.t3.medium"
  allocated_storage = 100
  storage_encrypted = true
  multi_az          = true
  db_name           = "venmo"
  username          = var.db_username
  password          = var.db_password
  skip_final_snapshot = true
}

resource "aws_elasticache_cluster" "venmo" {
  cluster_id           = "venmo-cache"
  engine               = "redis"
  node_type            = "cache.t3.medium"
  num_cache_nodes      = 2
  parameter_group_name = "default.redis7"
}

resource "aws_msk_cluster" "venmo" {
  cluster_name           = "venmo-events"
  kafka_version          = "3.6.0"
  number_of_broker_nodes = 3
  broker_node_group_info {
    instance_type   = "kafka.m5.large"
    storage_info { ebs_storage_info { volume_size = 100 } }
    broker_az_distribution = "DEFAULT"
  }
}

# --- Messaging: SQS dead-letter queue for failed event deliveries ---
resource "aws_sqs_queue" "payments_dlq" {
  name                      = "venmo-payments-dlq"
  message_retention_seconds = 1209600 # 14 days
}

# --- Observability ---
resource "aws_cloudwatch_log_group" "api" {
  name              = "/venmo/api"
  retention_in_days = 30
}

resource "aws_cloudwatch_metric_alarm" "payment_failures" {
  alarm_name          = "venmo-payment-failures"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 2
  metric_name         = "payments.failed"
  namespace           = "Venmo/Platform"
  period              = 300
  statistic           = "Sum"
  threshold           = 50
}
