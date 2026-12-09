from __future__ import annotations

from io import StringIO
from pathlib import Path

from dotenv import dotenv_values

from driftgraph.parsers.base import (
    LAYER_RANKS,
    AssignmentIR,
    ParsedRepoIR,
    SourceFileIR,
    canonical_env,
    find_key_line,
    normalize_service_name,
    rel_path,
    stringify_scalar,
)

IGNORED_ENV_SUFFIXES = {"example", "sample", "template"}


def _env_from_filename(path: Path) -> str | None:
    name = path.name
    if name == ".env":
        return "base"
    if not name.startswith(".env."):
        return None
    suffix = name.split(".env.", 1)[1].lower()
    if suffix in IGNORED_ENV_SUFFIXES:
        return None
    return canonical_env(suffix)


def parse_env_file(path: Path, root: Path) -> ParsedRepoIR:
    """Parse a .env* file into Assignments with optional SERVICE__KEY scoping."""
    ir = ParsedRepoIR()
    env = _env_from_filename(path)
    if env is None:
        return ir

    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    rel = rel_path(path, root)
    layer_name = "dotenv-env"
    layer_rank = LAYER_RANKS[layer_name]

    ir.source_files[rel] = SourceFileIR(
        path=rel, format="dotenv", layer_name=layer_name, layer_rank=layer_rank
    )
    if env != "base":
        ir.environments.add(env)

    # Infer service name if .env sits inside a service subdirectory (not repo root).
    parent_svc = (
        normalize_service_name(path.parent.name)
        if path.parent.resolve() != root.resolve()
        else "*"
    )

    values = dotenv_values(stream=StringIO(text))
    for raw_key, raw_val in values.items():
        if raw_val is None:
            continue
        if "__" in raw_key:
            svc_part, key_part = raw_key.split("__", 1)
            service = normalize_service_name(svc_part)
            key = key_part.strip()
        else:
            service = parent_svc
            key = raw_key.strip()

        ir.assignments.append(
            AssignmentIR(
                service=service,
                env=env,
                key=key,
                value=stringify_scalar(raw_val),
                layer_name=layer_name,
                layer_rank=layer_rank,
                source_file=rel,
                line=find_key_line(lines, raw_key),
            )
        )
    return ir
