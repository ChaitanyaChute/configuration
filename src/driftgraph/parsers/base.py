from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# Precedence ranks: higher number wins during config resolution.
LAYER_RANKS: dict[str, int] = {
    "sql": 5,
    "docker-compose": 10,
    "terraform": 20,
    "k8s-base-configmap": 30,
    "k8s-base-deployment": 40,
    "dotenv-env": 50,
    "compose-env-override": 60,
    "k8s-overlay": 70,
}

ENV_ALIASES: dict[str, str] = {
    "production": "prod",
    "stage": "staging",
    "development": "dev",
}


def canonical_env(raw_env: str) -> str:
    """Normalize common environment aliases (e.g. 'production' -> 'prod')."""
    cleaned = raw_env.strip().lower()
    return ENV_ALIASES.get(cleaned, cleaned)


def normalize_service_name(raw_name: str) -> str:
    """Convert identifiers like 'ORDER_SERVICE' or 'order_service' to 'order-service'."""
    return re.sub(r"[_\s]+", "-", raw_name.strip().lower()).strip("-")


def strip_config_suffix(name: str) -> str:
    """Infer service name from ConfigMap/Secret names like 'api-gateway-config'."""
    norm = normalize_service_name(name)
    for suffix in ("-configmap", "-config", "-cm", "-env"):
        if norm.endswith(suffix):
            return norm[: -len(suffix)]
    return norm


def stringify_scalar(value: Any) -> str:
    """Convert YAML/HCL/env scalars uniformly so booleans match lowercase strings."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return ""
    return str(value)


def rel_path(path: Path, root: Path) -> str:
    """Return a POSIX-style relative path for cross-platform graph provenance."""
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def find_key_line(
    lines: list[str],
    key: str,
    *,
    section_hint: str | None = None,
    fallback: int = 1,
) -> int:
    """Locate the 1-based line number of `key:` or `key=` optionally after `section_hint`."""
    start_idx = 0
    if section_hint:
        hint_lower = section_hint.lower()
        for idx, line in enumerate(lines):
            stripped = line.strip().lower()
            if stripped.startswith("#"):
                continue
            if hint_lower in stripped:
                start_idx = idx
                break

    key_pattern = re.compile(rf"^\s*(?:-\s*)?['\"]?{re.escape(key)}['\"]?\s*[:=]")
    for idx in range(start_idx, len(lines)):
        line = lines[idx]
        if line.lstrip().startswith("#"):
            continue
        if key_pattern.search(line):
            return idx + 1
    return fallback


@dataclass
class ServiceIR:
    name: str
    kind: str = "service"
    image: str = ""
    port: int | None = None
    namespace: str = "default"
    source_file: str = ""


@dataclass
class AssignmentIR:
    service: str
    env: str
    key: str
    value: str
    layer_name: str
    layer_rank: int
    source_file: str
    line: int = 1
    is_secret: bool = False


@dataclass
class SecretIR:
    name: str
    env: str = "base"
    keys: list[str] = field(default_factory=list)
    source_file: str = ""


@dataclass
class TableIR:
    name: str
    columns: list[str] = field(default_factory=list)
    source_file: str = ""


@dataclass
class TopicIR:
    name: str
    partitions: int | None = None
    replication_factor: int | None = None
    source_file: str = ""


@dataclass
class TerraformResourceIR:
    address: str
    resource_type: str
    name: str
    attributes: dict[str, Any] = field(default_factory=dict)
    source_file: str = ""


@dataclass
class EdgeHintIR:
    source_type: str
    source_name: str
    rel_type: str
    target_type: str
    target_name: str
    env: str = "base"
    props: dict[str, Any] = field(default_factory=dict)


@dataclass
class SourceFileIR:
    path: str
    format: str
    layer_name: str
    layer_rank: int


@dataclass
class ParsedRepoIR:
    services: dict[str, ServiceIR] = field(default_factory=dict)
    assignments: list[AssignmentIR] = field(default_factory=list)
    secrets: dict[tuple[str, str], SecretIR] = field(default_factory=dict)
    tables: dict[str, TableIR] = field(default_factory=dict)
    topics: dict[str, TopicIR] = field(default_factory=dict)
    tf_resources: dict[str, TerraformResourceIR] = field(default_factory=dict)
    edge_hints: list[EdgeHintIR] = field(default_factory=list)
    source_files: dict[str, SourceFileIR] = field(default_factory=dict)
    environments: set[str] = field(default_factory=set)
    configmap_to_service: dict[str, str] = field(default_factory=dict)

    def add_service(self, svc: ServiceIR) -> None:
        existing = self.services.get(svc.name)
        if existing is None:
            self.services[svc.name] = svc
            return
        if not existing.image and svc.image:
            existing.image = svc.image
        if existing.port is None and svc.port is not None:
            existing.port = svc.port
        if existing.namespace == "default" and svc.namespace != "default":
            existing.namespace = svc.namespace
        if existing.kind == "service" and svc.kind != "service":
            existing.kind = svc.kind

    def merge(self, other: "ParsedRepoIR") -> None:
        for svc in other.services.values():
            self.add_service(svc)
        self.assignments.extend(other.assignments)
        self.secrets.update(other.secrets)
        self.tables.update(other.tables)
        self.topics.update(other.topics)
        self.tf_resources.update(other.tf_resources)
        self.edge_hints.extend(other.edge_hints)
        self.source_files.update(other.source_files)
        self.environments.update(other.environments)
        self.configmap_to_service.update(other.configmap_to_service)
