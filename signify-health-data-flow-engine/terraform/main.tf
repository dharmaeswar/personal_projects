# Declarative infrastructure for the data-flow engine (demo only:
# never applied to a real cloud account).
terraform {
  required_version = ">= 1.5"
}

variable "environment" {
  type    = string
  default = "dev"
}

# Stand-in resources naming the real services the engine mirrors:
# a Kafka-style topic, a Postgres-style store, and a container service.
resource "null_resource" "ehr_events_topic" {
  triggers = {
    topic      = "ehr-events"
    partitions = 3
  }
}

resource "null_resource" "ehr_store" {
  triggers = {
    engine = "postgres"
    table  = "ehr_records"
  }
}
