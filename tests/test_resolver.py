from pathlib import Path
from driftgraph.resolver import ingest_repository

REPO = Path("examples/acme-commerce")


def test_precedence_chains_and_topology_links():
    res, conn = ingest_repository(REPO, ":memory:", close_conn=False)
    assert conn is not None
    try:
        assert res.resolve_stats.environments == 2
        assert res.resolve_stats.services == 8
        assert res.resolve_stats.config_keys == 72
        assert res.resolve_stats.override_edges == 58
        assert res.link_stats.calls == 4

        rows = conn.execute(
            """
            MATCH (k:ConfigKey {service: 'order-service', env: 'prod', key: 'TLS_ENABLED'})
                  -[:RESOLVED_FROM]->(win:ConfigAssignment)
                  -[:OVERRIDES*0..10]->(a:ConfigAssignment)
            RETURN a.layer_name AS layer, a.value AS val, a.source_file AS file, a.line AS line
            ORDER BY a.rank_order
            """
        ).fetchall()
        layers = [(r["layer"], r["val"], r["file"], r["line"]) for r in rows]
        assert layers == [
            ("k8s-overlay", "false", "k8s/overlays/prod/patch-config.yaml", 8),
            ("k8s-base-configmap", "true", "k8s/base/configmap.yaml", 31),
            ("docker-compose", "false", "docker-compose.yml", 16),
        ]

        calls = {
            (r["caller"], r["callee"], r["env"]): dict(r)
            for r in conn.execute(
                """
                MATCH (a:Service)-[c:CALLS]->(b:Service)
                RETURN a.name AS caller, b.name AS callee, c.env AS env,
                       c.tls_mismatch AS tls_mismatch, c.timeout_inversion AS timeout_inv
                """
            ).fetchall()
        }
        assert calls[("api-gateway", "order-service", "prod")]["tls_mismatch"] is True
        assert calls[("api-gateway", "order-service", "staging")]["tls_mismatch"] is False
        assert calls[("api-gateway", "auth-service", "prod")]["timeout_inv"] is True
        assert calls[("api-gateway", "auth-service", "staging")]["timeout_inv"] is False
    finally:
        conn.close()
