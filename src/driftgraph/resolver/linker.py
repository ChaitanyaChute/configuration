from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlparse

import relate

from driftgraph.parsers.base import AssignmentIR, ParsedRepoIR, normalize_service_name
from driftgraph.resolver.precedence import _run_batch

HTTP_SCHEMES = {"http", "https", "grpc", "grpcs"}
URL_KEY_SUFFIXES = ("_URL", "_ENDPOINT", "_HOST", "_ADDR", "_BASE_URL")


@dataclass
class LinkStats:
    calls: int = 0
    depends_on: int = 0
    publishes_to: int = 0
    subscribes_to: int = 0
    reads: int = 0
    writes: int = 0
    mounts_secret: int = 0
    tf_links: int = 0


def _parse_bool(val: str | None) -> bool | None:
    if val is None:
        return None
    lower = val.strip().lower()
    if lower in {"true", "1", "yes"}:
        return True
    if lower in {"false", "0", "no"}:
        return False
    return None


def _parse_int(val: str | None) -> int | None:
    if val is None:
        return None
    cleaned = val.strip()
    return int(cleaned) if cleaned.isdigit() else None


def _resolve_target_service(
    key: str,
    value: str,
    known_services: dict[str, str],
) -> tuple[str | None, str, int | None]:
    """Extract (target_service, scheme, port) from a URL or host value."""
    parsed = urlparse(value if "://" in value else f"http://{value}")
    host = normalize_service_name((parsed.hostname or "").split(".")[0])
    scheme = parsed.scheme.lower() if "://" in value else ""
    port = parsed.port

    if host in known_services:
        return host, scheme, port

    # Fallback: match service prefix in key (e.g. AUTH_SERVICE_URL -> auth-service)
    key_norm = normalize_service_name(key)
    for svc_name in known_services:
        if key_norm.startswith(svc_name):
            return svc_name, scheme, port
    return None, scheme, port


def _find_caller_timeout(
    effective_map: dict[tuple[str, str, str], AssignmentIR],
    caller: str,
    callee: str,
    env: str,
) -> int | None:
    prefix = callee.replace("-", "_").upper()
    short_prefix = prefix.split("_")[0]
    candidates = (
        f"{prefix}_TIMEOUT_MS",
        f"{short_prefix}_TIMEOUT_MS",
        "REQUEST_TIMEOUT_MS",
        "HTTP_TIMEOUT_MS",
    )
    for key in candidates:
        item = effective_map.get((caller, env, key))
        if item:
            ms = _parse_int(item.value)
            if ms is not None:
                return ms
    return None


def _find_callee_timeout(
    effective_map: dict[tuple[str, str, str], AssignmentIR],
    callee: str,
    env: str,
) -> int | None:
    for key in ("UPSTREAM_TIMEOUT_MS", "REQUEST_TIMEOUT_MS", "DB_TIMEOUT_MS"):
        item = effective_map.get((callee, env, key))
        if item:
            ms = _parse_int(item.value)
            if ms is not None:
                return ms
    return None


def link_topology(
    conn: relate.Connection,
    ir: ParsedRepoIR,
    effective_map: dict[tuple[str, str, str], AssignmentIR],
) -> LinkStats:
    """Infer service-to-service, topic, table, secret, and Terraform edges into Relate."""
    stats = LinkStats()
    known_services = {name: svc.kind for name, svc in ir.services.items()}

    calls_rows: list[dict] = []
    pub_rows: list[dict] = []
    sub_rows: list[dict] = []
    read_rows: list[dict] = []
    write_rows: list[dict] = []
    depends_rows: list[dict] = []
    secret_rows: list[dict] = []
    tf_cfg_rows: list[dict] = []
    tf_prov_rows: list[dict] = []

    for (service, env, key), assign in sorted(effective_map.items()):
        if service == "*":
            continue

        # 1. Service-to-service CALLS edges from URL/Endpoint keys
        if key.endswith(URL_KEY_SUFFIXES):
            target, scheme, url_port = _resolve_target_service(key, assign.value, known_services)
            if target and target != service:
                target_kind = known_services.get(target, "service")
                if target_kind in {"datastore", "broker"} or (scheme and scheme not in HTTP_SCHEMES):
                    depends_rows.append(
                        {
                            "src": service,
                            "dst": target,
                            "env": env,
                            "via_key": key,
                            "source_file": assign.source_file,
                        }
                    )
                else:
                    caller_tls_item = effective_map.get((service, env, "TLS_ENABLED"))
                    callee_tls_item = effective_map.get((target, env, "TLS_ENABLED"))
                    callee_port_item = effective_map.get((target, env, "LISTEN_PORT"))

                    caller_tls = (
                        True
                        if scheme in {"https", "grpcs"}
                        else (False if scheme in {"http", "grpc"} else _parse_bool(caller_tls_item.value if caller_tls_item else None))
                    )
                    callee_tls = _parse_bool(callee_tls_item.value if callee_tls_item else None)
                    callee_port = _parse_int(callee_port_item.value if callee_port_item else None)

                    caller_timeout = _find_caller_timeout(effective_map, service, target, env)
                    callee_timeout = _find_callee_timeout(effective_map, target, env)

                    tls_mismatch = (
                        caller_tls is not None
                        and callee_tls is not None
                        and caller_tls != callee_tls
                    )
                    port_mismatch = (
                        url_port is not None
                        and callee_port is not None
                        and url_port != callee_port
                    )
                    timeout_inversion = (
                        caller_timeout is not None
                        and callee_timeout is not None
                        and caller_timeout < callee_timeout
                    )

                    calls_rows.append(
                        {
                            "src": service,
                            "dst": target,
                            "env": env,
                            "via_key": key,
                            "url": assign.value,
                            "scheme": scheme or ("https" if caller_tls else "http"),
                            "target_port": url_port,
                            "callee_port": callee_port,
                            "caller_tls": caller_tls,
                            "callee_tls": callee_tls,
                            "tls_mismatch": tls_mismatch,
                            "port_mismatch": port_mismatch,
                            "caller_timeout_ms": caller_timeout,
                            "callee_timeout_ms": callee_timeout,
                            "timeout_inversion": timeout_inversion,
                            "source_file": assign.source_file,
                        }
                    )

        # 2. Topic PUBLISHES_TO / SUBSCRIBES_TO edges
        if key.endswith("_TOPIC") or key.endswith("_TOPICS"):
            topics = [t.strip() for t in assign.value.split(",") if t.strip()]
            is_consumer = key.startswith(("CONSUME_", "SUBSCRIBE_", "CONSUMER_", "INBOUND_"))
            target_list = sub_rows if is_consumer else pub_rows
            for topic in topics:
                target_list.append(
                    {
                        "service": service,
                        "topic": topic,
                        "env": env,
                        "via_key": key,
                        "source_file": assign.source_file,
                    }
                )

        # 3. Table READS / WRITES edges
        if key == "DB_READ_TABLES":
            for tbl in [t.strip().lower() for t in assign.value.split(",") if t.strip()]:
                read_rows.append(
                    {
                        "service": service,
                        "table": tbl,
                        "env": env,
                        "via_key": key,
                        "source_file": assign.source_file,
                    }
                )
        elif key == "DB_WRITE_TABLES":
            for tbl in [t.strip().lower() for t in assign.value.split(",") if t.strip()]:
                write_rows.append(
                    {
                        "service": service,
                        "table": tbl,
                        "env": env,
                        "via_key": key,
                        "source_file": assign.source_file,
                    }
                )

    # 4. Explicit EdgeHints (DEPENDS_ON, MOUNTS_SECRET, CONFIGURES, PROVISIONED_BY)
    for hint in ir.edge_hints:
        target_envs = sorted(ir.environments) if hint.env == "base" else [hint.env]
        if hint.rel_type == "DEPENDS_ON":
            for env in target_envs:
                depends_rows.append(
                    {
                        "src": hint.source_name,
                        "dst": hint.target_name,
                        "env": env,
                        "via_key": "depends_on",
                        "source_file": hint.props.get("source_file", ""),
                    }
                )
        elif hint.rel_type == "MOUNTS_SECRET":
            for env in target_envs:
                secret_rows.append(
                    {
                        "service": hint.source_name,
                        "secret": hint.target_name,
                        "env": env,
                        "via": hint.props.get("via", "envFrom"),
                        "source_file": hint.props.get("source_file", ""),
                    }
                )
        elif hint.rel_type == "CONFIGURES":
            tf_cfg_rows.append(
                {
                    "tf": hint.source_name,
                    "topic": hint.target_name,
                    "source_file": hint.props.get("source_file", ""),
                }
            )
        elif hint.rel_type == "PROVISIONED_BY":
            tf_prov_rows.append(
                {
                    "service": hint.source_name,
                    "tf": hint.target_name,
                    "source_file": hint.props.get("source_file", ""),
                }
            )

    _run_batch(
        conn,
        """
        UNWIND $rows AS r
        MATCH (a:Service {name: r.src}), (b:Service {name: r.dst})
        MERGE (a)-[c:CALLS {env: r.env, via_key: r.via_key}]->(b)
        SET c.url = r.url,
            c.scheme = r.scheme,
            c.target_port = r.target_port,
            c.callee_port = r.callee_port,
            c.caller_tls = r.caller_tls,
            c.callee_tls = r.callee_tls,
            c.tls_mismatch = r.tls_mismatch,
            c.port_mismatch = r.port_mismatch,
            c.caller_timeout_ms = r.caller_timeout_ms,
            c.callee_timeout_ms = r.callee_timeout_ms,
            c.timeout_inversion = r.timeout_inversion,
            c.source_file = r.source_file
        """,
        calls_rows,
    )
    _run_batch(
        conn,
        """
        UNWIND $rows AS r
        MERGE (a:Service {name: r.src})
        MERGE (b:Service {name: r.dst})
        MERGE (a)-[d:DEPENDS_ON {env: r.env, via_key: r.via_key}]->(b)
        SET d.source_file = r.source_file
        """,
        depends_rows,
    )
    _run_batch(
        conn,
        """
        UNWIND $rows AS r
        MATCH (s:Service {name: r.service})
        MERGE (t:Topic {name: r.topic})
        ON CREATE SET t.provisioned_by_tf = false
        MERGE (s)-[p:PUBLISHES_TO {env: r.env, via_key: r.via_key}]->(t)
        SET p.source_file = r.source_file
        """,
        pub_rows,
    )
    _run_batch(
        conn,
        """
        UNWIND $rows AS r
        MATCH (s:Service {name: r.service})
        MERGE (t:Topic {name: r.topic})
        ON CREATE SET t.provisioned_by_tf = false
        MERGE (s)-[sub:SUBSCRIBES_TO {env: r.env, via_key: r.via_key}]->(t)
        SET sub.source_file = r.source_file
        """,
        sub_rows,
    )
    _run_batch(
        conn,
        """
        UNWIND $rows AS r
        MATCH (s:Service {name: r.service})
        MERGE (t:Table {name: r.table})
        MERGE (s)-[rd:READS {env: r.env, via_key: r.via_key}]->(t)
        SET rd.source_file = r.source_file
        """,
        read_rows,
    )
    _run_batch(
        conn,
        """
        UNWIND $rows AS r
        MATCH (s:Service {name: r.service})
        MERGE (t:Table {name: r.table})
        MERGE (s)-[wr:WRITES {env: r.env, via_key: r.via_key}]->(t)
        SET wr.source_file = r.source_file
        """,
        write_rows,
    )
    _run_batch(
        conn,
        """
        UNWIND $rows AS r
        MATCH (s:Service {name: r.service})
        MERGE (sec:Secret {name: r.secret})
        ON CREATE SET sec.id = r.secret
        MERGE (s)-[m:MOUNTS_SECRET {env: r.env, via: r.via}]->(sec)
        SET m.source_file = r.source_file
        """,
        secret_rows,
    )
    _run_batch(
        conn,
        """
        UNWIND $rows AS r
        MATCH (tf:TerraformResource {address: r.tf}), (t:Topic {name: r.topic})
        MERGE (tf)-[c:CONFIGURES]->(t)
        SET c.source_file = r.source_file
        """,
        tf_cfg_rows,
    )
    _run_batch(
        conn,
        """
        UNWIND $rows AS r
        MATCH (s:Service {name: r.service}), (tf:TerraformResource {address: r.tf})
        MERGE (s)-[p:PROVISIONED_BY]->(tf)
        SET p.source_file = r.source_file
        """,
        tf_prov_rows,
    )

    stats.calls = len(calls_rows)
    stats.depends_on = len(depends_rows)
    stats.publishes_to = len(pub_rows)
    stats.subscribes_to = len(sub_rows)
    stats.reads = len(read_rows)
    stats.writes = len(write_rows)
    stats.mounts_secret = len(secret_rows)
    stats.tf_links = len(tf_cfg_rows) + len(tf_prov_rows)
    return stats
