from __future__ import annotations

import relate
from dataclasses import dataclass
import tempfile
from pathlib import Path
from typing import Any, Union
from driftgraph.db.schema import open_db
from driftgraph.parsers import ParsedRepoIR, parse_repository
from driftgraph.resolver.linker import LinkStats, link_topology
from driftgraph.resolver.precedence import ResolveStats, load_base_and_precedence


@dataclass
class IngestResult:
    repo_path: str
    db_target: str
    ir: ParsedRepoIR
    resolve_stats: ResolveStats
    link_stats: LinkStats


def build_graph(conn: relate.Connection, ir: ParsedRepoIR) -> tuple[ResolveStats, LinkStats]:
    """Load parsed IR into an open Relate connection and link runtime topology."""
    resolve_stats, effective_map = load_base_and_precedence(conn, ir)
    link_stats = link_topology(conn, ir, effective_map)
    return resolve_stats, link_stats


def ingest_repository(
    repo_path: Union[str, Path],
    db_target: Union[str, Path] = ":memory:",
    *,
    reset: bool = True,
    close_conn: bool = True,
) -> tuple[IngestResult, relate.Connection | None]:
    """Parse a config repository, resolve precedence, link topology, and write to Relate."""
    ir = parse_repository(repo_path)
    conn = open_db(db_target, reset=reset)
    resolve_stats, link_stats = build_graph(conn, ir)
    if str(db_target) != ":memory:":
        conn.commit()
    result = IngestResult(
        repo_path=str(Path(repo_path).resolve()),
        db_target=str(db_target),
        ir=ir,
        resolve_stats=resolve_stats,
        link_stats=link_stats,
    )
    if close_conn:
        conn.close()
        return result, None
    return result, conn




def analyze_in_memory_files(
    files: dict[str, str],
    env: str = "prod",
    *,
    include_details: bool = False,
) -> dict[str, Any]:
    """Ingest {relative_path: content} into an ephemeral :memory: Relate store and query it."""
    if not files:
        raise ValueError("Provide at least one config file in `files`.")
    if len(files) > 100 or sum(len(v) for v in files.values()) > 2_000_000:
        raise ValueError("Payload exceeds limit (max 100 files or 2MB total).")

    from driftgraph.db.queries import (
        query_blast_radius,
        query_env_drift,
        query_summary,
        query_topology,
        run_all_checks,
    )
    from driftgraph.diagram.mermaid import generate_mermaid

    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir).resolve()
        for raw_path, content in files.items():
            rel = Path(raw_path.replace("\\", "/"))
            if rel.is_absolute() or ".." in rel.parts:
                raise ValueError(f"Invalid relative path: {raw_path}")
            dest = (root / rel).resolve()
            dest.relative_to(root)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")

        res, conn = ingest_repository(root, ":memory:", close_conn=False)
        assert conn is not None
        try:
            env_filter = None if env in {"", "all"} else env
            findings, executed = run_all_checks(conn, env=env_filter)
            mermaid = generate_mermaid(conn, env=env or "prod")

            if not include_details:
                return {
                    "summary": {
                        "services": res.resolve_stats.services,
                        "config_keys": res.resolve_stats.config_keys,
                        "assignments": res.resolve_stats.assignments,
                        "override_edges": res.resolve_stats.override_edges,
                    },
                    "findings_count": len(findings),
                    "findings": [f.to_dict() for f in findings],
                    "mermaid": mermaid,
                    "cypher_queries": {k: v.cypher for k, v in executed.items()},
                }

            envs = sorted(res.ir.environments)
            active_env = env if env in envs else (envs[0] if envs else "prod")
            topo = query_topology(conn, env=env if env in {*envs, "all"} else active_env)
            qr_sum = query_summary(conn)
            counts = qr_sum.rows[0] if qr_sum.rows else {}
            all_findings, _ = run_all_checks(conn, env=None)

            drift_rows = (
                query_env_drift(conn, env_a=envs[0], env_b=envs[-1]).rows
                if len(envs) >= 2
                else []
            )

            cfg_rows = conn.execute(
                """
                MATCH (k:ConfigKey {env: $env})
                WHERE k.service <> '*'
                RETURN k.service AS service, k.key AS key,
                       k.effective_value AS effective_value,
                       k.effective_layer AS effective_layer,
                       k.effective_source AS effective_source,
                       k.effective_line AS effective_line,
                       k.override_depth AS override_depth
                ORDER BY k.service, k.key
                """,
                {"env": active_env},
            ).fetchall()
            service_configs: dict[str, list[dict[str, Any]]] = {}
            for r in cfg_rows:
                d = dict(r)
                svc = d.pop("service")
                service_configs.setdefault(svc, []).append(d)

            prov_rows = conn.execute(
                """
                MATCH (k:ConfigKey {env: $env})-[:RESOLVED_FROM]->(win:ConfigAssignment)
                OPTIONAL MATCH (win)-[:OVERRIDES*0..20]->(a:ConfigAssignment)
                RETURN k.service AS service, k.key AS key,
                       k.effective_value AS effective_value,
                       a.rank_order AS rank_order, a.layer_rank AS layer_rank,
                       a.layer_name AS layer_name, a.value AS value,
                       a.declared_env AS declared_env, a.source_file AS source_file,
                       a.line AS line, a.is_winner AS is_winner
                ORDER BY k.service, k.key, a.rank_order
                """,
                {"env": active_env},
            ).fetchall()
            provenance: dict[str, list[dict[str, Any]]] = {}
            for r in prov_rows:
                d = dict(r)
                pkey = f"{d.pop('service')}:{d.pop('key')}"
                provenance.setdefault(pkey, []).append(d)

            blast_radius = {
                n["id"]: query_blast_radius(conn, target=n["id"]).rows
                for n in topo["nodes"]
            }

            return {
                "mode": "memory",
                "active_env": active_env,
                "summary": {
                    "target": ":memory: (sandbox)",
                    "environments": envs,
                    "counts": counts,
                    "findings_total": len(all_findings),
                    "critical_total": sum(1 for f in all_findings if f.severity == "critical"),
                    "high_total": sum(1 for f in all_findings if f.severity == "high"),
                    "medium_total": sum(1 for f in all_findings if f.severity == "medium"),
                    "cypher": qr_sum.cypher,
                },
                "topology": topo,
                "mermaid": mermaid,
                "drift": drift_rows,
                "service_configs": service_configs,
                "provenance": provenance,
                "blast_radius": blast_radius,
            }
        finally:
            conn.close()


__all__ = [
    "IngestResult",
    "analyze_in_memory_files",
    "LinkStats",
    "ResolveStats",
    "build_graph",
    "ingest_repository",
]
