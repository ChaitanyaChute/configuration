import asyncio
import shutil
from pathlib import Path
from fastapi.testclient import TestClient
from driftgraph.api import create_app
from driftgraph.db.diff import diff_targets
from driftgraph.db.queries import (
    query_blast_radius,
    query_env_drift,
    query_explain_provenance,
    run_all_checks,
)
from driftgraph.diagram.mermaid import generate_mermaid
from driftgraph.mcp_server import create_mcp_server
from driftgraph.resolver import ingest_repository

REPO = Path("examples/acme-commerce")


def test_all_five_planted_bugs_detected_in_prod():
    _, conn = ingest_repository(REPO, ":memory:", close_conn=False)
    assert conn is not None
    try:
        findings, _ = run_all_checks(conn, env="prod")
        categories = {f.category for f in findings}
        assert {
            "tls_port_mismatch",
            "timeout_inversion",
            "orphan_consumer",
            "shared_secret",
            "prod_debug_logging",
            "dual_writer_table",
        }.issubset(categories)

        prov = query_explain_provenance(conn, "order-service", "TLS_ENABLED", env="prod")
        assert prov.rows[0]["value"] == "false"
        assert prov.rows[0]["source_file"] == "k8s/overlays/prod/patch-config.yaml"

        drift = query_env_drift(conn, env_a="staging", env_b="prod")
        drift_keys = {(r["service"], r["key"]) for r in drift.rows}
        assert ("payment-worker", "CONSUME_ORDERS_TOPIC") in drift_keys
        assert ("auth-service", "LOG_LEVEL") in drift_keys

        blast = query_blast_radius(conn, "shared-db-master-creds")
        hop1 = {r["name"] for r in blast.rows if r["hops"] == 1}
        assert hop1 == {"auth-service", "payment-worker"}

        mmd = generate_mermaid(conn, env="prod")
        assert mmd.startswith("%% Generated directly from Relate graph")
        assert "flowchart LR" in mmd
        assert "#f59e0b;" not in mmd
        assert "#ef4444;" not in mmd
    finally:
        conn.close()


def test_snapshot_diff_detects_new_and_resolved_issues(tmp_path: Path):
    fixed_repo = tmp_path / "fixed"
    shutil.copytree(REPO, fixed_repo)
    patch = fixed_repo / "k8s/overlays/prod/patch-config.yaml"
    txt = patch.read_text(encoding="utf-8")
    txt = txt.replace('LISTEN_PORT: "8080"', 'LISTEN_PORT: "8443"').replace(
        'TLS_ENABLED: "false"', 'TLS_ENABLED: "true"'
    )
    patch.write_text(txt, encoding="utf-8")

    fix_report = diff_targets(REPO, fixed_repo, env="prod")
    assert any(
        f["category"] == "tls_port_mismatch" for f in fix_report["resolved_findings"]
    )

    regression_report = diff_targets(fixed_repo, REPO, env="prod")
    assert any(
        f["category"] == "tls_port_mismatch" for f in regression_report["added_findings"]
    )


def test_api_and_mcp_server():
    with TestClient(create_app(REPO)) as client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/topology?env=prod").json()["env"] == "prod"
        assert "flowchart LR" in client.get("/api/mermaid?env=prod").json()["mermaid"]
        assert client.post("/api/cypher", json={"cypher": "MATCH (n) DETACH DELETE n"}).status_code == 400
        mcp_res = client.post(
            "/mcp",
            headers={"Accept": "application/json, text/event-stream"},
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
        )
        assert mcp_res.status_code == 200
        assert len(mcp_res.json()["result"]["tools"]) == 8

        broken_files = {
            "docker-compose.yml": "services:\n  web:\n    environment:\n      API_URL: https://api:8443\n      TLS_ENABLED: \"true\"\n  api:\n    environment:\n      LISTEN_PORT: \"8080\"\n      TLS_ENABLED: \"false\"\n",
        }
        an_bad = client.post("/api/analyze", json={"files": broken_files, "env": "default"}).json()
        assert any(f["category"] == "tls_port_mismatch" for f in an_bad["topology"]["findings"])

        fixed_files = {
            "docker-compose.yml": "services:\n  web:\n    environment:\n      API_URL: https://api:8443\n      TLS_ENABLED: \"true\"\n  api:\n    environment:\n      LISTEN_PORT: \"8443\"\n      TLS_ENABLED: \"true\"\n",
        }
        an_good = client.post("/api/analyze", json={"files": fixed_files, "env": "default"}).json()
        assert not any(f["category"] == "tls_port_mismatch" for f in an_good["topology"]["findings"])

    server = create_mcp_server(REPO)
    tools = asyncio.run(server.list_tools())
    assert len(tools) == 8
