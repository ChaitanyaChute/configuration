"""Convert Relate topology subgraphs into live Mermaid flowcharts."""

from __future__ import annotations

import re
from typing import Any

import relate

from driftgraph.db.queries import query_topology


def _mermaid_id(kind: str, name: str) -> str:
    safe = re.sub(r"[^a-zA-Z0-9_]", "_", f"{kind}_{name}")
    return safe


def _node_decl(node: dict[str, Any]) -> str:
    kind = node["label"]
    name = node["id"]
    nid = _mermaid_id(kind, name)
    props = node.get("props") or {}

    if kind == "Service":
        svc_kind = props.get("kind", "service")
        if svc_kind in {"datastore", "broker"}:
            return f'{nid}[("{name}")]'
        return f'{nid}["{name}"]'
    if kind == "Topic":
        return f'{nid}(["topic: {name}"])'
    if kind == "Table":
        return f'{nid}[("table: {name}")]'
    if kind == "Secret":
        return f'{nid}{{{{"secret: {name}"}}}}'
    return f'{nid}["{name}"]'


def _is_broken_edge(edge: dict[str, Any], findings: list[dict[str, Any]]) -> tuple[bool, str]:
    rel = edge["rel_type"]
    props = edge.get("props") or {}
    src = edge["source"]
    dst = edge["target"]

    if rel == "CALLS":
        if props.get("tls_mismatch") or props.get("port_mismatch"):
            return True, "CALLS: TLS/PORT MISMATCH"
        if props.get("timeout_inversion"):
            return True, "CALLS: TIMEOUT INVERSION"
        return False, f"CALLS ({props.get('scheme', 'http')})"

    if rel in {"SUBSCRIBES_TO", "PUBLISHES_TO"}:
        for f in findings:
            if f["category"] in {"orphan_consumer", "orphan_producer"} and {src, dst}.issubset(set(f["entities"])):
                return True, f"{rel}: ORPHAN"
        return False, rel

    if rel == "WRITES":
        for f in findings:
            if f["category"] == "dual_writer_table" and dst in f["entities"] and src in f["entities"]:
                return True, "WRITES: DUAL WRITER"
        return False, "WRITES"

    if rel == "MOUNTS_SECRET":
        for f in findings:
            if f["category"] == "shared_secret" and dst in f["entities"]:
                return True, "MOUNTS: SHARED SECRET"
        return False, "MOUNTS_SECRET"

    return False, rel


def generate_mermaid(
    conn: relate.Connection,
    *,
    env: str = "prod",
    highlight_issues: bool = True,
) -> str:
    """Render the real Relate topology for `env` as a Mermaid flowchart."""
    topo = query_topology(conn, env=env)
    nodes = topo["nodes"]
    edges = topo["edges"]
    findings = topo["findings"]
    flagged = set(topo["flagged_entities"])

    # Bucket nodes into clean architectural subgraphs (skip TerraformResource clutter unless linked).
    buckets: dict[str, list[dict[str, Any]]] = {
        "Services": [],
        "Datastores & Brokers": [],
        "Topics": [],
        "Tables": [],
        "Secrets": [],
    }
    for n in nodes:
        lbl = n["label"]
        svc_kind = (n.get("props") or {}).get("kind", "service")
        if lbl == "Service" and svc_kind in {"datastore", "broker"}:
            buckets["Datastores & Brokers"].append(n)
        elif lbl == "Service":
            buckets["Services"].append(n)
        elif lbl == "Topic":
            buckets["Topics"].append(n)
        elif lbl == "Table":
            buckets["Tables"].append(n)
        elif lbl == "Secret":
            buckets["Secrets"].append(n)

    lines: list[str] = [
        f"%% Generated directly from Relate graph (env: {env})",
        "flowchart LR",
    ]

    rendered_nodes: set[str] = set()
    for group_name, items in buckets.items():
        if not items:
            continue
        sg_id = re.sub(r"[^a-zA-Z0-9_]", "_", group_name.lower())
        lines.append(f'  subgraph {sg_id}["{group_name}"]')
        for item in items:
            nid = _mermaid_id(item["label"], item["id"])
            rendered_nodes.add(nid)
            lines.append(f"    {_node_decl(item)}")
        lines.append("  end")

    link_idx = 0
    broken_link_styles: list[str] = []
    seen_edges: set[tuple[str, str, str]] = set()

    for edge in edges:
        src_id = _mermaid_id(edge["source_label"], edge["source"])
        dst_id = _mermaid_id(edge["target_label"], edge["target"])
        if src_id not in rendered_nodes or dst_id not in rendered_nodes:
            continue
        sig = (src_id, edge["rel_type"], dst_id)
        if sig in seen_edges:
            continue
        seen_edges.add(sig)

        is_broken, label = _is_broken_edge(edge, findings)
        arrow = "-.->" if edge["rel_type"] in {"READS", "DEPENDS_ON", "MOUNTS_SECRET"} else "-->"
        lines.append(f'  {src_id} {arrow}|"{label}"| {dst_id}')

        if highlight_issues and is_broken:
            color = "#ef4444" if "MISMATCH" in label or "ORPHAN" in label else "#f59e0b"
            broken_link_styles.append(
                f"  linkStyle {link_idx} stroke:{color},stroke-width:3px,color:{color};"
            )
        link_idx += 1

    if highlight_issues:
        lines.append(
            "  classDef flagged fill:#3f1d2b,stroke:#ef4444,color:#fecaca,stroke-width:2px;"
        )
        for n in nodes:
            if n["id"] in flagged:
                nid = _mermaid_id(n["label"], n["id"])
                if nid in rendered_nodes:
                    lines.append(f"  class {nid} flagged;")
        lines.extend(broken_link_styles)

    return "\n".join(lines)
