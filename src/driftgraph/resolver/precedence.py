from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

import relate

from driftgraph.parsers.base import AssignmentIR, ParsedRepoIR


@dataclass
class ResolveStats:
    environments: int = 0
    services: int = 0
    config_keys: int = 0
    assignments: int = 0
    override_edges: int = 0
    source_files: int = 0
    secrets: int = 0
    topics: int = 0
    tables: int = 0
    tf_resources: int = 0


def build_precedence_chains(
    ir: ParsedRepoIR,
) -> dict[tuple[str, str, str], list[AssignmentIR]]:
    """Compute sorted override chains per (service, env, key) in descending rank order."""
    chains: dict[tuple[str, str, str], list[AssignmentIR]] = {}

    for env in sorted(ir.environments):
        grouped: dict[tuple[str, str], list[AssignmentIR]] = defaultdict(list)
        for assign in ir.assignments:
            if assign.env == "base" or assign.env == env:
                grouped[(assign.service, assign.key)].append(assign)

        for (service, key), candidates in grouped.items():
            ordered = sorted(
                candidates,
                key=lambda a: (
                    a.layer_rank,
                    1 if a.env == env else 0,
                    a.source_file,
                    a.line,
                ),
                reverse=True,
            )
            # Deduplicate exact same source location if encountered twice.
            deduped: list[AssignmentIR] = []
            seen: set[tuple[str, str, int]] = set()
            for item in ordered:
                sig = (item.layer_name, item.source_file, item.line)
                if sig not in seen:
                    seen.add(sig)
                    deduped.append(item)
            chains[(service, env, key)] = deduped

    return chains


def _run_batch(conn: relate.Connection, query: str, rows: list[dict], key: str = "rows") -> None:
    if rows:
        conn.execute(query, {key: rows})


def load_base_and_precedence(
    conn: relate.Connection,
    ir: ParsedRepoIR,
) -> tuple[ResolveStats, dict[tuple[str, str, str], AssignmentIR]]:
    """Write all parsed entities and (:ConfigKey)-[:RESOLVED_FROM]->...-[:OVERRIDES]->... chains."""
    stats = ResolveStats()

    env_rows = [{"name": env} for env in sorted(ir.environments)]
    _run_batch(conn, "UNWIND $rows AS r MERGE (:Environment {name: r.name})", env_rows)
    stats.environments = len(env_rows)

    file_rows = [
        {
            "path": sf.path,
            "format": sf.format,
            "layer_name": sf.layer_name,
            "layer_rank": sf.layer_rank,
        }
        for sf in sorted(ir.source_files.values(), key=lambda x: x.path)
    ]
    _run_batch(
        conn,
        """
        UNWIND $rows AS r
        MERGE (f:SourceFile {path: r.path})
        SET f.format = r.format, f.layer_name = r.layer_name, f.layer_rank = r.layer_rank
        """,
        file_rows,
    )
    stats.source_files = len(file_rows)

    svc_rows = [
        {
            "name": svc.name,
            "kind": svc.kind,
            "image": svc.image,
            "port": svc.port,
            "namespace": svc.namespace,
            "source_file": svc.source_file,
        }
        for svc in sorted(ir.services.values(), key=lambda x: x.name)
    ]
    _run_batch(
        conn,
        """
        UNWIND $rows AS r
        MERGE (s:Service {name: r.name})
        SET s.kind = r.kind,
            s.image = r.image,
            s.port = r.port,
            s.namespace = r.namespace,
            s.source_file = r.source_file
        """,
        svc_rows,
    )
    stats.services = len(svc_rows)

    # Collapse secrets by name so cross-service shared secret blast radius links cleanly.
    secret_map: dict[str, dict] = {}
    for sec in ir.secrets.values():
        entry = secret_map.setdefault(
            sec.name,
            {"name": sec.name, "keys": set(), "source_file": sec.source_file},
        )
        entry["keys"].update(sec.keys)
    secret_rows = [
        {
            "id": name,
            "name": name,
            "keys": sorted(data["keys"]),
            "source_file": data["source_file"],
        }
        for name, data in sorted(secret_map.items())
    ]
    _run_batch(
        conn,
        """
        UNWIND $rows AS r
        MERGE (sec:Secret {name: r.name})
        SET sec.id = r.id, sec.keys = r.keys, sec.source_file = r.source_file
        """,
        secret_rows,
    )
    stats.secrets = len(secret_rows)

    topic_rows = [
        {
            "name": t.name,
            "partitions": t.partitions,
            "replication_factor": t.replication_factor,
            "source_file": t.source_file,
            "provisioned_by_tf": True,
        }
        for t in sorted(ir.topics.values(), key=lambda x: x.name)
    ]
    _run_batch(
        conn,
        """
        UNWIND $rows AS r
        MERGE (t:Topic {name: r.name})
        SET t.partitions = r.partitions,
            t.replication_factor = r.replication_factor,
            t.source_file = r.source_file,
            t.provisioned_by_tf = r.provisioned_by_tf
        """,
        topic_rows,
    )
    stats.topics = len(topic_rows)

    table_rows = [
        {"name": tbl.name, "columns": tbl.columns, "source_file": tbl.source_file}
        for tbl in sorted(ir.tables.values(), key=lambda x: x.name)
    ]
    _run_batch(
        conn,
        """
        UNWIND $rows AS r
        MERGE (t:Table {name: r.name})
        SET t.columns = r.columns, t.source_file = r.source_file
        """,
        table_rows,
    )
    stats.tables = len(table_rows)

    tf_rows = [
        {
            "address": res.address,
            "resource_type": res.resource_type,
            "name": res.name,
            "source_file": res.source_file,
        }
        for res in sorted(ir.tf_resources.values(), key=lambda x: x.address)
    ]
    _run_batch(
        conn,
        """
        UNWIND $rows AS r
        MERGE (tf:TerraformResource {address: r.address})
        SET tf.resource_type = r.resource_type,
            tf.name = r.name,
            tf.source_file = r.source_file
        """,
        tf_rows,
    )
    stats.tf_resources = len(tf_rows)

    chains = build_precedence_chains(ir)
    effective_map: dict[tuple[str, str, str], AssignmentIR] = {}

    key_rows: list[dict] = []
    svc_key_edges: list[dict] = []
    global_key_edges: list[dict] = []
    assign_rows: list[dict] = []
    resolved_edges: list[dict] = []
    override_edges: list[dict] = []

    for (service, env, key), chain in sorted(chains.items()):
        winner = chain[0]
        effective_map[(service, env, key)] = winner
        key_id = f"{service}:{env}:{key}"

        key_rows.append(
            {
                "id": key_id,
                "service": service,
                "env": env,
                "key": key,
                "effective_value": winner.value,
                "effective_layer": winner.layer_name,
                "effective_source": winner.source_file,
                "effective_line": winner.line,
                "override_depth": len(chain),
            }
        )

        if service == "*":
            global_key_edges.append({"key_id": key_id, "env": env})
        else:
            svc_key_edges.append({"service": service, "key_id": key_id, "env": env})

        prev_assign_id: str | None = None
        for idx, item in enumerate(chain):
            assign_id = (
                f"{service}:{env}:{key}:{idx}:{item.layer_name}:{item.source_file}:{item.line}"
            )
            assign_rows.append(
                {
                    "id": assign_id,
                    "service": service,
                    "env": env,
                    "declared_env": item.env,
                    "key": key,
                    "value": item.value,
                    "layer_rank": item.layer_rank,
                    "layer_name": item.layer_name,
                    "source_file": item.source_file,
                    "line": item.line,
                    "is_winner": idx == 0,
                    "rank_order": idx,
                }
            )
            if idx == 0:
                resolved_edges.append({"key_id": key_id, "assign_id": assign_id})
            if prev_assign_id is not None:
                override_edges.append({"src": prev_assign_id, "dst": assign_id})
            prev_assign_id = assign_id

    _run_batch(
        conn,
        """
        UNWIND $rows AS r
        MERGE (k:ConfigKey {id: r.id})
        SET k.service = r.service,
            k.env = r.env,
            k.key = r.key,
            k.effective_value = r.effective_value,
            k.effective_layer = r.effective_layer,
            k.effective_source = r.effective_source,
            k.effective_line = r.effective_line,
            k.override_depth = r.override_depth
        """,
        key_rows,
    )
    _run_batch(
        conn,
        """
        UNWIND $rows AS r
        MERGE (s:Service {name: r.service})
        WITH s, r
        MATCH (k:ConfigKey {id: r.key_id}), (e:Environment {name: r.env})
        MERGE (s)-[:HAS_CONFIG]->(k)
        MERGE (k)-[:IN_ENV]->(e)
        """,
        svc_key_edges,
    )
    _run_batch(
        conn,
        """
        UNWIND $rows AS r
        MATCH (k:ConfigKey {id: r.key_id}), (e:Environment {name: r.env})
        MERGE (e)-[:HAS_GLOBAL_CONFIG]->(k)
        MERGE (k)-[:IN_ENV]->(e)
        """,
        global_key_edges,
    )
    _run_batch(
        conn,
        """
        UNWIND $rows AS r
        MERGE (a:ConfigAssignment {id: r.id})
        SET a.service = r.service,
            a.env = r.env,
            a.declared_env = r.declared_env,
            a.key = r.key,
            a.value = r.value,
            a.layer_rank = r.layer_rank,
            a.layer_name = r.layer_name,
            a.source_file = r.source_file,
            a.line = r.line,
            a.is_winner = r.is_winner,
            a.rank_order = r.rank_order
        WITH a, r
        MATCH (f:SourceFile {path: r.source_file})
        MERGE (a)-[:DEFINED_IN]->(f)
        """,
        assign_rows,
    )
    _run_batch(
        conn,
        """
        UNWIND $rows AS r
        MATCH (k:ConfigKey {id: r.key_id}), (a:ConfigAssignment {id: r.assign_id})
        MERGE (k)-[:RESOLVED_FROM]->(a)
        """,
        resolved_edges,
    )
    _run_batch(
        conn,
        """
        UNWIND $rows AS r
        MATCH (a:ConfigAssignment {id: r.src}), (b:ConfigAssignment {id: r.dst})
        MERGE (a)-[:OVERRIDES]->(b)
        """,
        override_edges,
    )

    stats.config_keys = len(key_rows)
    stats.assignments = len(assign_rows)
    stats.override_edges = len(override_edges)
    return stats, effective_map
