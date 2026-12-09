terraform {
  required_version = ">= 1.6.0"
}

resource "aws_rds_cluster" "acme_postgres" {
  cluster_identifier = "acme-prod-pg"
  database_name      = "acme_commerce"
  engine             = "aurora-postgresql"
  port               = 5432
}

resource "kafka_topic" "orders_placed" {
  name               = "orders.placed.v2"
  partitions         = 6
  replication_factor = 3
}

resource "kafka_topic" "payments_settled" {
  name               = "payments.settled.v1"
  partitions         = 3
  replication_factor = 3
}

locals {
  service_defaults = {
    order_service_topic = kafka_topic.orders_placed.name
    db_host             = aws_rds_cluster.acme_postgres.cluster_identifier
    db_port             = 5432
  }
}
