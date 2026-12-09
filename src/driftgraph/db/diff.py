"""Snapshot and repository diff engine for PR drift gating."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import relate

from driftgraph.db.queries import run_all_checks
from driftgraph.db.schema import open_db
from driftgraph.resolver import ingest_repository


def _open_snapshot(target: Path) -> relate.Connection:
    if target.is_dir():
        _, conn = ingest_repository(target, ":memory:", close_conn=False)
        assert conn is not None
        return conn
    if not target.exists():
        raise FileNotFoundError(f"Snapshot or repo not found: {target}")
    return open_db(target, reset=False)


def _snapshot_configs(conn: relate.Connection, env: str) -> dict[tuple[str, str], dict[str, str]]:
    rows = conn.execute(
        """
        MATCH (k:ConfigKey {env: $env})
        RETURN k.service AS service,
               k.key AS key,
               k.effective_value AS value,
               k.effective_source AS source
        """,
        {"env": env},
    ).fetchall()
    return {
        (r["service"], r["key"]): {"value": r["value"], "source": r["source"]}
        for r in rows
    }


def _snapshot_edges(conn: relate.Connection, env: str) -> set[tuple[str, str, str]]:
    rows = conn.execute(
        """
        MATCH (a)-[r]->(b)
        WHERE type(r) IN [
            'CALLS', 'DEPENDS_ON', 'PUBLISHES_TO', 'SUBSCRIBES_TO',
            'READS', 'WRITES', 'MOUNTS_SECRET'
        ]
          AND (r.env IS NULL OR r.env = $env)
        RETURN coalesce(a.name, a.address) AS src,
               type(r) AS rel_type,
               coalesce(b.name, b.address) AS dst
        """,
        {"env": env},
    ).fetchall()
    return {(r["src"], r["rel_type"], r["dst"]) for r in rows}


def diff_targets(
    base_target: str | Path,
    head_target: str | Path,
    *,
    env: str = "prod",
) -> dict[str, Any]:
    """Compare two .rl files or repo directories and return findings, config, and edge diffs."""
    base_path = Path(base_target)
    head_path = Path(head_target)

    base_conn = _open_snapshot(base_path)
    head_conn = _open_snapshot(head_path)
    try:
        base_findings, _ = run_all_checks(base_conn, env=env)
        head_findings, _ = run_all_checks(head_conn, env=env)

        base_by_id = {f.id: f for f in base_findings}
        head_by_id = {f.id: f for f in head_findings}

        added_findings = [
            head_by_id[fid].to_dict()
            for fid in sorted(set(head_by_id) - set(base_by_id))
        ]
        resolved_findings = [
            base_by_id[fid].to_dict()
            for fid in sorted(set(base_by_id) - set(head_by_id))
        ]

        base_cfg = _snapshot_configs(base_conn, env)
        head_cfg = _snapshot_configs(head_conn, env)
        config_changes: list[dict[str, Any]] = []
        for svc, key in sorted(set(base_cfg) | set(head_cfg)):
            b = base_cfg.get((svc, key))
            h = head_cfg.get((svc, key))
            b_val = b["value"] if b else "<missing>"
            h_val = h["value"] if h else "<missing>"
            if b_val != h_val:
                config_changes.append(
                    {
                        "service": svc,
                        "key": key,
                        "before": b_val,
                        "after": h_val,
                        "source_before": b["source"] if b else "-",
                        "source_after": h["source"] if h else "-",
                    }
                )

        base_edges = _snapshot_edges(base_conn, env)
        head_edges = _snapshot_edges(head_conn, env)
        edge_changes: list[dict[str, Any]] = []
        for src, rel_type, dst in sorted(head_edges - base_edges):
            edge_changes.append(
                {
                    "change": "added",
                    "source": src,
                    "rel_type": rel_type,
                    "target": dst,
                    "summary": f"+ {src} -[{rel_type}]-> {dst}",
                }
            )
        for src, rel_type, dst in sorted(base_edges - head_edges):
            edge_changes.append(
                {
                    "change": "removed",
                    "source": src,
                    "rel_type": rel_type,
                    "target": dst,
                    "summary": f"- {src} -[{rel_type}]-> {dst}",
                }
            )

        return {
            "env": env,
            "base": str(base_path),
            "head": str(head_path),
            "added_findings": added_findings,
            "resolved_findings": resolved_findings,
            "config_changes": config_changes,
            "edge_changes": edge_changes,
            "summary": {
                "added_issues": len(added_findings),
                "resolved_issues": len(resolved_findings),
                "config_changes": len(config_changes),
                "edge_changes": len(edge_changes),
            },
        }
    finally:
        base_conn.close()
        head_conn.close()
