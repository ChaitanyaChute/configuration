from __future__ import annotations

from pathlib import Path

from driftgraph.parsers.base import ParsedRepoIR
from driftgraph.parsers.compose_parser import COMPOSE_FILE_RE, parse_compose_file
from driftgraph.parsers.env_parser import parse_env_file
from driftgraph.parsers.k8s_parser import parse_k8s_file
from driftgraph.parsers.sql_parser import parse_sql_file
from driftgraph.parsers.tf_parser import parse_tf_file

SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", "dist", "build"}


def parse_repository(repo_path: str | Path) -> ParsedRepoIR:
    """Walk a repository directory and parse all supported config files into IR."""
    root = Path(repo_path).resolve()
    if not root.exists():
        raise FileNotFoundError(f"Repository path does not exist: {root}")

    combined = ParsedRepoIR()
    files = sorted(
        p for p in root.rglob("*")
        if p.is_file() and not any(part in SKIP_DIRS for part in p.relative_to(root).parts)
    )

    for path in files:
        name = path.name
        suffix = path.suffix.lower()

        if name == ".env" or name.startswith(".env."):
            combined.merge(parse_env_file(path, root))
        elif COMPOSE_FILE_RE.match(name):
            combined.merge(parse_compose_file(path, root))
        elif suffix in {".yml", ".yaml"}:
            combined.merge(parse_k8s_file(path, root))
        elif suffix in {".tf", ".tfvars"}:
            combined.merge(parse_tf_file(path, root))
        elif suffix == ".sql":
            combined.merge(parse_sql_file(path, root))

    # Remap ConfigMap assignments if a Deployment explicitly mapped configMapRef -> service.
    for assignment in combined.assignments:
        mapped = combined.configmap_to_service.get(assignment.service)
        if mapped:
            assignment.service = mapped

    if not combined.environments:
        combined.environments.add("default")

    return combined


__all__ = [
    "ParsedRepoIR",
    "parse_repository",
    "parse_env_file",
    "parse_compose_file",
    "parse_k8s_file",
    "parse_tf_file",
    "parse_sql_file",
]
