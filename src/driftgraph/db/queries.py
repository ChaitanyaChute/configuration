from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import relate


@dataclass
class QueryResult:
    name: str
    cypher: str
    params: dict[str, Any]
    rows: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "cypher": self.cypher.strip(),
            "params": self.params,
            "rows": self.rows,
        }


@dataclass
class Finding:
    id: str
    severity: str
    category: str
    env: str
    title: str
    detail: str
    entities: list[str] = field(default_factory=list)
    source_file: str = ""
    cypher: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "severity": self.severity,
            "category": self.category,
            "env": self.env,
            "title": self.title,
            "detail": self.detail,
            "entities": self.entities,
            "source_file": self.source_file,
            "cypher": self.cypher.strip(),
        }


def _execute(
    conn: relate.Connection,
    name: str,
    cypher: str,
    params: dict[str, Any] | None = None,
) -> QueryResult:
    bound = params or {}
    rows = [dict(r) for r in conn.execute(cypher, bound).fetchall()]
    return QueryResult(name=name, cypher=cypher.strip(), params=bound, rows=rows)


def query_cross_service_mismatches(
    conn: relate.Connection,
    env: str | None = None,
) -> QueryResult:
    cypher = """
    MATCH (caller:Service)-[c:CALLS]->(callee:Service)
    WHERE ($env IS NULL OR c.env = $env)
      AND (c.tls_mismatch = true OR c.port_mismatch = true OR c.timeout_inversion = true)
    RETURN caller.name AS caller,
           callee.name AS callee,
           c.env AS env,
           c.via_key AS via_key,
           c.url AS url,
           c.caller_tls AS caller_tls,
           c.callee_tls AS callee_tls,
           c.tls_mismatch AS tls_mismatch,
           c.target_port AS target_port,
           c.callee_port AS callee_port,
           c.port_mismatch AS port_mismatch,
           c.caller_timeout_ms AS caller_timeout_ms,
           c.callee_timeout_ms AS callee_timeout_ms,
           c.timeout_inversion AS timeout_inversion,
           c.source_file AS source_file
    ORDER BY c.env, caller.name, callee.name
    """
    return _execute(conn, "cross_service_mismatches", cypher, {"env": env})


def query_topic_anomalies(
    conn: relate.Connection,
    env: str | None = None,
) -> QueryResult:
    cypher = """
    MATCH (sub_svc:Service)-[sub:SUBSCRIBES_TO]->(t:Topic)
    WHERE ($env IS NULL OR sub.env = $env)
      AND NOT EXISTS {
          MATCH (:Service)-[pub:PUBLISHES_TO]->(t)
          WHERE pub.env = sub.env
      }
    RETURN 'orphan_consumer' AS issue,
           sub.env AS env,
           sub_svc.name AS service,
           t.name AS topic,
           sub.via_key AS via_key,
           sub.source_file AS source_file
    UNION ALL
    MATCH (pub_svc:Service)-[pub:PUBLISHES_TO]->(t:Topic)
    WHERE ($env IS NULL OR pub.env = $env)
      AND NOT EXISTS {
          MATCH (:Service)-[sub:SUBSCRIBES_TO]->(t)
          WHERE sub.env = pub.env
      }
    RETURN 'orphan_producer' AS issue,
           pub.env AS env,
           pub_svc.name AS service,
           t.name AS topic,
           pub.via_key AS via_key,
           pub.source_file AS source_file
    """
    return _execute(conn, "topic_anomalies", cypher, {"env": env})


def query_shared_secrets(
    conn: relate.Connection,
    env: str | None = None,
) -> QueryResult:
    cypher = """
    MATCH (s:Service)-[m:MOUNTS_SECRET]->(sec:Secret)
    WHERE ($env IS NULL OR m.env = $env)
    WITH sec, m.env AS env, collect(DISTINCT s.name) AS services
    WHERE size(services) > 1
    RETURN sec.name AS secret,
           env,
           services,
           size(services) AS blast_radius,
           sec.source_file AS source_file
    ORDER BY env, blast_radius DESC, sec.name
    """
    return _execute(conn, "shared_secrets", cypher, {"env": env})


def query_prod_debug_logs(
    conn: relate.Connection,
    env: str | None = "prod",
) -> QueryResult:
    cypher = """
    MATCH (s:Service)-[:HAS_CONFIG]->(k:ConfigKey)
    WHERE k.env = 'prod'
      AND ($env IS NULL OR k.env = $env)
      AND k.key IN ['LOG_LEVEL', 'DEBUG']
      AND toUpper(k.effective_value) IN ['DEBUG', 'TRACE', 'TRUE']
    RETURN s.name AS service,
           k.env AS env,
           k.key AS key,
           k.effective_value AS value,
           k.effective_layer AS layer,
           k.effective_source AS source_file,
           k.effective_line AS line
    ORDER BY s.name, k.key
    """
    return _execute(conn, "prod_debug_logs", cypher, {"env": env})


def query_dual_writers(
    conn: relate.Connection,
    env: str | None = None,
) -> QueryResult:
    cypher = """
    MATCH (s1:Service)-[w1:WRITES]->(t:Table)<-[w2:WRITES]-(s2:Service)
    WHERE w1.env = w2.env
      AND ($env IS NULL OR w1.env = $env)
      AND s1.name < s2.name
    RETURN t.name AS table_name,
           w1.env AS env,
           s1.name AS writer_a,
           s2.name AS writer_b,
           w1.source_file AS source_a,
           w2.source_file AS source_b
    ORDER BY env, t.name, writer_a, writer_b
    """
    return _execute(conn, "dual_writers", cypher, {"env": env})


def query_explain_provenance(
    conn: relate.Connection,
    service: str,
    key: str,
    env: str = "prod",
) -> QueryResult:
    cypher = """
    MATCH (k:ConfigKey {service: $service, env: $env, key: $key})
          -[:RESOLVED_FROM]->(win:ConfigAssignment)
    OPTIONAL MATCH (win)-[:OVERRIDES*0..20]->(a:ConfigAssignment)
    RETURN k.effective_value AS effective_value,
           a.rank_order AS rank_order,
           a.layer_rank AS layer_rank,
           a.layer_name AS layer_name,
           a.value AS value,
           a.declared_env AS declared_env,
           a.source_file AS source_file,
           a.line AS line,
           a.is_winner AS is_winner
    ORDER BY a.rank_order
    """
    return _execute(
        conn,
        "explain_provenance",
        cypher,
        {"service": service, "key": key, "env": env},
    )


def query_env_drift(
    conn: relate.Connection,
    env_a: str = "staging",
    env_b: str = "prod",
) -> QueryResult:
    cypher = """
    MATCH (k1:ConfigKey {env: $env_a})
    OPTIONAL MATCH (k2:ConfigKey {service: k1.service, env: $env_b, key: k1.key})
    WITH k1, k2
    WHERE k2 IS NULL OR k1.effective_value <> k2.effective_value
    RETURN k1.service AS service,
           k1.key AS key,
           k1.effective_value AS value_a,
           k1.effective_layer AS layer_a,
           k1.effective_source AS source_a,
           coalesce(k2.effective_value, '<missing>') AS value_b,
           coalesce(k2.effective_layer, '-') AS layer_b,
           coalesce(k2.effective_source, '-') AS source_b
    UNION ALL
    MATCH (k2:ConfigKey {env: $env_b})
    OPTIONAL MATCH (k1:ConfigKey {service: k2.service, env: $env_a, key: k2.key})
    WITH k1, k2
    WHERE k1 IS NULL
    RETURN k2.service AS service,
           k2.key AS key,
           '<missing>' AS value_a,
           '-' AS layer_a,
           '-' AS source_a,
           k2.effective_value AS value_b,
           k2.effective_layer AS layer_b,
           k2.effective_source AS source_b
    """
    res = _execute(conn, "env_drift", cypher, {"env_a": env_a, "env_b": env_b})
    res.rows.sort(key=lambda r: (r["service"], r["key"]))
    return res


def query_summary(conn: relate.Connection) -> QueryResult:
    cypher = """
    MATCH (e:Environment) WITH count(DISTINCT e) AS environments
    MATCH (s:Service) WITH environments, count(DISTINCT s) AS services
    MATCH (k:ConfigKey) WITH environments, services, count(DISTINCT k) AS config_keys
    MATCH (a:ConfigAssignment) WITH environments, services, config_keys, count(DISTINCT a) AS assignments
    OPTIONAL MATCH (t:Topic) WITH environments, services, config_keys, assignments, count(DISTINCT t) AS topics
    OPTIONAL MATCH (tbl:Table) WITH environments, services, config_keys, assignments, topics, count(DISTINCT tbl) AS tables
    OPTIONAL MATCH (sec:Secret) WITH environments, services, config_keys, assignments, topics, tables, count(DISTINCT sec) AS secrets
    OPTIONAL MATCH (tf:TerraformResource)
    RETURN environments, services, config_keys, assignments, topics, tables, secrets,
           count(DISTINCT tf) AS tf_resources
    """
    return _execute(conn, "summary", cypher)


def query_blast_radius(conn: relate.Connection, target: str) -> QueryResult:
    cypher = """
    MATCH p = (n)-[r*1..2]-(m)
    WHERE coalesce(n.name, n.address) = $target
      AND ALL(rel IN r WHERE type(rel) IN [
          'CALLS', 'DEPENDS_ON', 'PUBLISHES_TO', 'SUBSCRIBES_TO',
          'READS', 'WRITES', 'MOUNTS_SECRET', 'CONFIGURES', 'PROVISIONED_BY'
      ])
      AND coalesce(m.name, m.address) <> $target
    RETURN labels(m)[0] AS kind,
           coalesce(m.name, m.address) AS name,
           min(length(p)) AS hops
    ORDER BY hops, kind, name
    """
    return _execute(conn, "blast_radius", cypher, {"target": target})


def query_service_configs(
    conn: relate.Connection,
    service: str,
    env: str = "prod",
) -> QueryResult:
    cypher = """
    MATCH (k:ConfigKey {service: $service, env: $env})
    RETURN k.key AS key,
           k.effective_value AS effective_value,
           k.effective_layer AS effective_layer,
           k.effective_source AS effective_source,
           k.effective_line AS effective_line,
           k.override_depth AS override_depth
    ORDER BY k.key
    """
    return _execute(conn, "service_configs", cypher, {"service": service, "env": env})


def run_all_checks(
    conn: relate.Connection,
    env: str | None = None,
) -> tuple[list[Finding], dict[str, QueryResult]]:
    """Run all misconvergence and coupling checks and normalize findings."""
    findings: list[Finding] = []
    executed: dict[str, QueryResult] = {}

    qr_calls = query_cross_service_mismatches(conn, env=env)
    executed[qr_calls.name] = qr_calls
    for r in qr_calls.rows:
        if r.get("tls_mismatch") or r.get("port_mismatch"):
            findings.append(
                Finding(
                    id=f"tls-mismatch:{r['env']}:{r['caller']}->{r['callee']}",
                    severity="critical",
                    category="tls_port_mismatch",
                    env=r["env"],
                    title=f"TLS/port mismatch: {r['caller']} -> {r['callee']}",
                    detail=(
                        f"{r['caller']} calls {r['url']} (tls={r['caller_tls']}, port={r['target_port']}), "
                        f"but {r['callee']} resolves TLS_ENABLED={r['callee_tls']} on port {r['callee_port']}."
                    ),
                    entities=[r["caller"], r["callee"]],
                    source_file=r.get("source_file") or "",
                    cypher=qr_calls.cypher,
                )
            )
        if r.get("timeout_inversion"):
            findings.append(
                Finding(
                    id=f"timeout-inversion:{r['env']}:{r['caller']}->{r['callee']}",
                    severity="high",
                    category="timeout_inversion",
                    env=r["env"],
                    title=f"Timeout inversion: {r['caller']} -> {r['callee']}",
                    detail=(
                        f"{r['caller']} times out at {r['caller_timeout_ms']}ms while downstream "
                        f"{r['callee']} allows {r['callee_timeout_ms']}ms (retry storm risk)."
                    ),
                    entities=[r["caller"], r["callee"]],
                    source_file=r.get("source_file") or "",
                    cypher=qr_calls.cypher,
                )
            )

    qr_topics = query_topic_anomalies(conn, env=env)
    executed[qr_topics.name] = qr_topics
    for r in qr_topics.rows:
        role = "subscriber" if r["issue"] == "orphan_consumer" else "publisher"
        counterpart = "publisher" if r["issue"] == "orphan_consumer" else "subscriber"
        findings.append(
            Finding(
                id=f"{r['issue']}:{r['env']}:{r['service']}:{r['topic']}",
                severity="critical",
                category=r["issue"],
                env=r["env"],
                title=f"Orphan topic {role}: {r['service']} -> {r['topic']}",
                detail=(
                    f"{r['service']} acts as {role} for '{r['topic']}' in {r['env']} "
                    f"({r['via_key']}), but zero services act as {counterpart} in {r['env']}."
                ),
                entities=[r["service"], r["topic"]],
                source_file=r.get("source_file") or "",
                cypher=qr_topics.cypher,
            )
        )

    qr_secrets = query_shared_secrets(conn, env=env)
    executed[qr_secrets.name] = qr_secrets
    for r in qr_secrets.rows:
        svcs = sorted(r["services"])
        findings.append(
            Finding(
                id=f"shared-secret:{r['env']}:{r['secret']}",
                severity="high",
                category="shared_secret",
                env=r["env"],
                title=f"Shared secret blast radius: {r['secret']}",
                detail=(
                    f"Secret '{r['secret']}' is mounted by {r['blast_radius']} services "
                    f"in {r['env']}: {', '.join(svcs)}."
                ),
                entities=[r["secret"], *svcs],
                source_file=r.get("source_file") or "",
                cypher=qr_secrets.cypher,
            )
        )

    qr_debug = query_prod_debug_logs(conn, env=env)
    executed[qr_debug.name] = qr_debug
    for r in qr_debug.rows:
        findings.append(
            Finding(
                id=f"prod-debug:{r['env']}:{r['service']}:{r['key']}",
                severity="high",
                category="prod_debug_logging",
                env=r["env"],
                title=f"Debug logging enabled in prod: {r['service']}",
                detail=(
                    f"{r['service']} resolves {r['key']}={r['value']} in {r['env']} "
                    f"(from {r['layer']} in {r['source_file']}:{r['line']})."
                ),
                entities=[r["service"]],
                source_file=r.get("source_file") or "",
                cypher=qr_debug.cypher,
            )
        )

    qr_writers = query_dual_writers(conn, env=env)
    executed[qr_writers.name] = qr_writers
    for r in qr_writers.rows:
        findings.append(
            Finding(
                id=f"dual-writer:{r['env']}:{r['table_name']}:{r['writer_a']}:{r['writer_b']}",
                severity="medium",
                category="dual_writer_table",
                env=r["env"],
                title=f"Dual-writer table coupling: {r['table_name']}",
                detail=(
                    f"Both {r['writer_a']} and {r['writer_b']} write to table "
                    f"'{r['table_name']}' in {r['env']}."
                ),
                entities=[r["table_name"], r["writer_a"], r["writer_b"]],
                source_file=r.get("source_a") or "",
                cypher=qr_writers.cypher,
            )
        )

    severity_order = {"critical": 0, "high": 1, "medium": 2}
    findings.sort(key=lambda f: (severity_order.get(f.severity, 9), f.env, f.id))
    return findings, executed


def query_topology(conn: relate.Connection, env: str = "prod") -> dict[str, Any]:
    """Return topology nodes, edges, and flagged misconvergence IDs for UI and Mermaid."""
    env_filter = None if env == "all" else env
    nodes_cypher = """
    MATCH (n)
    WHERE any(lbl IN labels(n) WHERE lbl IN ['Service', 'Topic', 'Table', 'Secret', 'TerraformResource'])
    RETURN labels(n)[0] AS label,
           coalesce(n.name, n.address) AS id,
           properties(n) AS props
    ORDER BY label, id
    """
    edges_cypher = """
    MATCH (a)-[r]->(b)
    WHERE type(r) IN [
        'CALLS', 'DEPENDS_ON', 'PUBLISHES_TO', 'SUBSCRIBES_TO',
        'READS', 'WRITES', 'MOUNTS_SECRET', 'CONFIGURES', 'PROVISIONED_BY'
    ]
      AND ($env IS NULL OR r.env IS NULL OR r.env = $env)
    RETURN coalesce(a.name, a.address) AS source,
           labels(a)[0] AS source_label,
           type(r) AS rel_type,
           coalesce(b.name, b.address) AS target,
           labels(b)[0] AS target_label,
           properties(r) AS props
    ORDER BY rel_type, source, target
    """
    qr_nodes = _execute(conn, "topology_nodes", nodes_cypher)
    qr_edges = _execute(conn, "topology_edges", edges_cypher, {"env": env_filter})
    findings, check_queries = run_all_checks(conn, env=env_filter)

    flagged_entities: set[str] = set()
    for f in findings:
        flagged_entities.update(f.entities)

    return {
        "env": env,
        "nodes": qr_nodes.rows,
        "edges": qr_edges.rows,
        "findings": [f.to_dict() for f in findings],
        "flagged_entities": sorted(flagged_entities),
        "cypher": {
            "topology_nodes": qr_nodes.cypher,
            "topology_edges": qr_edges.cypher,
            **{k: v.cypher for k, v in check_queries.items()},
        },
    }


def run_raw_cypher(
    conn: relate.Connection,
    cypher: str,
    params: dict[str, Any] | None = None,
) -> QueryResult:
    """Execute an arbitrary Cypher query for the interactive Cypher drawer."""
    return _execute(conn, "custom_cypher", cypher, params or {})
