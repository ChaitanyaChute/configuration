from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Union

import relate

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


__all__ = [
    "IngestResult",
    "LinkStats",
    "ResolveStats",
    "build_graph",
    "ingest_repository",
]
