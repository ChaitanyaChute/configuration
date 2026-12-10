from pathlib import Path
from driftgraph.parsers import (
    parse_compose_file,
    parse_env_file,
    parse_k8s_file,
    parse_repository,
    parse_sql_file,
    parse_tf_file,
)

REPO = Path("examples/acme-commerce")


def test_parse_repository_acme_commerce():
    ir = parse_repository(REPO)
    assert sorted(ir.environments) == ["prod", "staging"]
    assert {
        "api-gateway",
        "auth-service",
        "order-service",
        "payment-worker",
        "notification-worker",
        "postgres",
        "kafka",
        "redis",
    }.issubset(ir.services.keys())
    assert {"users", "orders", "payments", "outbox_events"} == set(ir.tables.keys())
    assert {"orders.placed.v2", "payments.settled.v1"} == set(ir.topics.keys())
    assert {
        "aws_rds_cluster.acme_postgres",
        "kafka_topic.orders_placed",
        "kafka_topic.payments_settled",
    } == set(ir.tf_resources.keys())
    assert len(ir.source_files) == 13


def test_individual_parsers_preserve_lines_and_layers():
    env_ir = parse_env_file(REPO / ".env.prod", REPO)
    auth_debug = [a for a in env_ir.assignments if a.service == "auth-service" and a.key == "LOG_LEVEL"]
    assert len(auth_debug) == 1
    assert auth_debug[0].value == "DEBUG"
    assert auth_debug[0].line == 6

    compose_ir = parse_compose_file(REPO / "docker-compose.prod.yml", REPO)
    assert compose_ir.environments == {"prod"}
    assert any(a.service == "payment-worker" and a.key == "CONSUME_ORDERS_TOPIC" and a.value == "orders.placed.v1" for a in compose_ir.assignments)

    k8s_ir = parse_k8s_file(REPO / "k8s/overlays/prod/patch-config.yaml", REPO)
    assert k8s_ir.environments == {"prod"}
    assert any(a.service == "order-service" and a.key == "TLS_ENABLED" and a.value == "false" and a.line == 8 for a in k8s_ir.assignments)

    tf_ir = parse_tf_file(REPO / "terraform/main.tf", REPO)
    assert tf_ir.topics["orders.placed.v2"].partitions == 6

    sql_ir = parse_sql_file(REPO / "migrations/001_init.sql", REPO)
    assert "total_cents" in sql_ir.tables["orders"].columns
