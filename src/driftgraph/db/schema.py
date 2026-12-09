from __future__ import annotations

from pathlib import Path
from typing import Union

import relate

INDEX_STATEMENTS: tuple[str, ...] = (
    "CREATE INDEX svc_name IF NOT EXISTS FOR (s:Service) ON (s.name)",
    "CREATE INDEX env_name IF NOT EXISTS FOR (e:Environment) ON (e.name)",
    "CREATE INDEX key_id IF NOT EXISTS FOR (k:ConfigKey) ON (k.id)",
    "CREATE INDEX key_name IF NOT EXISTS FOR (k:ConfigKey) ON (k.key)",
    "CREATE INDEX assign_id IF NOT EXISTS FOR (a:ConfigAssignment) ON (a.id)",
    "CREATE INDEX topic_name IF NOT EXISTS FOR (t:Topic) ON (t.name)",
    "CREATE INDEX table_name IF NOT EXISTS FOR (t:Table) ON (t.name)",
    "CREATE INDEX secret_id IF NOT EXISTS FOR (s:Secret) ON (s.id)",
    "CREATE INDEX src_path IF NOT EXISTS FOR (f:SourceFile) ON (f.path)",
    "CREATE INDEX tf_addr IF NOT EXISTS FOR (r:TerraformResource) ON (r.address)",
)


def ensure_schema(conn: relate.Connection) -> None:
    """Create Relate property indexes idempotently."""
    for stmt in INDEX_STATEMENTS:
        conn.execute(stmt)


def clear_graph(conn: relate.Connection) -> None:
    """Remove all nodes and relationships from the current Relate store."""
    conn.execute("MATCH (n) DETACH DELETE n")


def open_db(
    target: Union[str, Path] = ":memory:",
    *,
    reset: bool = False,
) -> relate.Connection:
    """Open an embedded Relate connection (':memory:' or '.rl' file path)."""
    target_str = str(target)
    if target_str != ":memory:":
        db_path = Path(target_str)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        target_str = str(db_path)

    conn = relate.connect(target_str)
    ensure_schema(conn)
    if reset:
        clear_graph(conn)
    return conn
