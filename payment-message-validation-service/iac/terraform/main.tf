# Declarative sketch only: how this validator would be containerised and
# scheduled in a cloud-native deployment. Never applied to a real account;
# included to show the Terraform/DevOps shape the SEI role asks for.
terraform {
  required_version = ">= 1.5"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

variable "image_tag" {
  type    = string
  default = "latest"
}

variable "schedule" {
  type    = string
  default = "cron(0 6 * * ? *)" # daily 06:00 UTC file drop
}

resource "aws_ecs_task_definition" "paymsg_validator" {
  family                   = "paymsg-validator"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = "256"
  memory                   = "512"

  container_definitions = jsonencode([
    {
      name      = "validator"
      image     = "paymsg-validator:${var.image_tag}"
      essential = true
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          awslogs-group         = "/ecs/paymsg-validator"
          awslogs-region        = "us-east-1"
          awslogs-stream-prefix = "validator"
        }
      }
    }
  ])
}

resource "aws_cloudwatch_event_rule" "daily_file_drop" {
  name                = "paymsg-daily-file-drop"
  schedule_expression = var.schedule
}
