from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from driftgraph.parsers.base import (
    LAYER_RANKS,
    AssignmentIR,
    EdgeHintIR,
    ParsedRepoIR,
    ServiceIR,
    SourceFileIR,
    canonical_env,
    find_key_line,
    normalize_service_name,
    rel_path,
    stringify_scalar,
)

COMPOSE_FILE_RE = re.compile(r"^(?:docker-)?compose(?:\.([a-zA-Z0-9_-]+))?\.ya?ml$")


def infer_service_kind(name: str, image: str = "") -> str:
    """Classify services into service, worker, datastore, or broker."""
    combined = f"{name} {image}".lower()
    if any(tok in combined for tok in ("postgres", "mysql", "mariadb", "mongo", "redis")):
        return "datastore"
    if any(tok in combined for tok in ("kafka", "rabbitmq", "nats", "redpanda")):
        return "broker"
    if "worker" in combined or "consumer" in combined:
        return "worker"
    return "service"


def _parse_first_port(ports: Any) -> int | None:
    if not isinstance(ports, list) or not ports:
        return None
    first = ports[0]
    if isinstance(first, int):
        return first
    if isinstance(first, str):
        part = first.split("/")[0].split(":")[-1]
        return int(part) if part.isdigit() else None
    if isinstance(first, dict) and str(first.get("target", "")).isdigit():
        return int(first["target"])
    return None


def _parse_environment(raw_env: Any) -> dict[str, str]:
    result: dict[str, str] = {}
    if isinstance(raw_env, dict):
        for k, v in raw_env.items():
            if v is not None:
                result[str(k)] = stringify_scalar(v)
    elif isinstance(raw_env, list):
        for item in raw_env:
            if isinstance(item, str) and "=" in item:
                k, v = item.split("=", 1)
                result[k.strip()] = v.strip()
    return result


def parse_compose_file(path: Path, root: Path) -> ParsedRepoIR:
    """Parse docker-compose*.yml into Services, DEPENDS_ON hints, and Assignments."""
    ir = ParsedRepoIR()
    match = COMPOSE_FILE_RE.match(path.name)
    if not match:
        return ir

    env_suffix = match.group(1)
    if env_suffix and env_suffix.lower() not in {"base", "override"}:
        env = canonical_env(env_suffix)
        layer_name = "compose-env-override"
        ir.environments.add(env)
    else:
        env = "base"
        layer_name = "docker-compose"

    layer_rank = LAYER_RANKS[layer_name]
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    rel = rel_path(path, root)

    data = yaml.safe_load(text) or {}
    if not isinstance(data, dict):
        return ir

    ir.source_files[rel] = SourceFileIR(
        path=rel, format="compose", layer_name=layer_name, layer_rank=layer_rank
    )

    services = data.get("services") or {}
    if not isinstance(services, dict):
        return ir

    for raw_svc, cfg in services.items():
        if not isinstance(cfg, dict):
            continue
        svc_name = normalize_service_name(str(raw_svc))
        image = str(cfg.get("image", ""))
        ir.add_service(
            ServiceIR(
                name=svc_name,
                kind=infer_service_kind(svc_name, image),
                image=image,
                port=_parse_first_port(cfg.get("ports")),
                source_file=rel,
            )
        )

        deps = cfg.get("depends_on") or []
        dep_names = list(deps.keys()) if isinstance(deps, dict) else list(deps)
        for dep in dep_names:
            ir.edge_hints.append(
                EdgeHintIR(
                    source_type="Service",
                    source_name=svc_name,
                    rel_type="DEPENDS_ON",
                    target_type="Service",
                    target_name=normalize_service_name(str(dep)),
                    env=env,
                    props={"source_file": rel},
                )
            )

        for key, val in _parse_environment(cfg.get("environment")).items():
            ir.assignments.append(
                AssignmentIR(
                    service=svc_name,
                    env=env,
                    key=key,
                    value=val,
                    layer_name=layer_name,
                    layer_rank=layer_rank,
                    source_file=rel,
                    line=find_key_line(lines, key, section_hint=f"{raw_svc}:"),
                )
            )

    return ir
