from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any, Union

import relate

try:
    from mcp.server.mcpserver import MCPServer
except ImportError:  # pragma: no cover - compatibility for mcp 1.x
    from mcp.server.fastmcp import FastMCP as MCPServer

from driftgraph.db.queries import (
    query_blast_radius,
    query_env_drift,
    query_explain_provenance,
    query_service_configs,
    query_summary,
    run_all_checks,
)
from driftgraph.db.schema import open_db
from driftgraph.diagram.mermaid import generate_mermaid
from driftgraph.resolver import analyze_in_memory_files, ingest_repository


def _open_conn(target: Union[str, Path]) -> relate.Connection:
    path = Path(target)
    if path.is_dir():
        _, conn = ingest_repository(path, ":memory:", close_conn=False)
        assert conn is not None
        return conn
    return open_db(path, reset=False)


def create_mcp_server(target: Union[str, Path] = "examples/acme-commerce.rl") -> MCPServer:
    """Create a configured DriftGraph MCPServer bound to a .rl store or repo path."""
    mcp = MCPServer("driftgraph")
    resolved_target = Path(target)

    @mcp.tool()
    def graph_summary() -> dict[str, Any]:
        """Return node counts across environments, services, keys, topics, tables, and secrets."""
        conn = _open_conn(resolved_target)
        try:
            return query_summary(conn).to_dict()
        finally:
            conn.close()

    @mcp.tool()
    def check_misconvergence(env: str | None = None) -> dict[str, Any]:
        """Detect TLS/port mismatches, timeout inversions, orphan topics, shared secrets, prod DEBUG, and dual writers."""
        conn = _open_conn(resolved_target)
        try:
            findings, executed = run_all_checks(conn, env=env)
            return {
                "count": len(findings),
                "findings": [f.to_dict() for f in findings],
                "cypher_queries": {k: v.cypher for k, v in executed.items()},
            }
        finally:
            conn.close()

    @mcp.tool()
    def explain_config(service: str, key: str, env: str = "prod") -> dict[str, Any]:
        """Trace the full OVERRIDES provenance stack (files and lines) for a service config key."""
        conn = _open_conn(resolved_target)
        try:
            return query_explain_provenance(conn, service=service, key=key, env=env).to_dict()
        finally:
            conn.close()

    @mcp.tool()
    def blast_radius(target_name: str) -> dict[str, Any]:
        """Find 1-hop and 2-hop services, tables, topics, and secrets impacted by changing `target_name`."""
        conn = _open_conn(resolved_target)
        try:
            return query_blast_radius(conn, target=target_name).to_dict()
        finally:
            conn.close()

    @mcp.tool()
    def env_drift(from_env: str = "staging", to_env: str = "prod") -> dict[str, Any]:
        """Compare effective config keys between two environments."""
        conn = _open_conn(resolved_target)
        try:
            return query_env_drift(conn, env_a=from_env, env_b=to_env).to_dict()
        finally:
            conn.close()

    @mcp.tool()
    def service_effective_config(service: str, env: str = "prod") -> dict[str, Any]:
        """List all resolved effective config keys and winning source files for one service."""
        conn = _open_conn(resolved_target)
        try:
            return query_service_configs(conn, service=service, env=env).to_dict()
        finally:
            conn.close()

    @mcp.tool()
    def architecture_mermaid(env: str = "prod") -> str:
        """Return the live Mermaid architecture flowchart derived from Relate."""
        conn = _open_conn(resolved_target)
        try:
            return generate_mermaid(conn, env=env)
        finally:
            conn.close()

    @mcp.tool()
    def analyze_config_files(files: dict[str, str], env: str = "prod") -> dict[str, Any]:
        """Analyze another project's config files ({relative_path: content}) in an ephemeral :memory: Relate graph."""
        return analyze_in_memory_files(files, env=env, include_details=False)

    return mcp


def run_mcp_server(target: Union[str, Path] = "examples/acme-commerce.rl") -> None:
    """Run DriftGraph MCP server over stdio."""
    server = create_mcp_server(target)
    server.run(transport="stdio")
