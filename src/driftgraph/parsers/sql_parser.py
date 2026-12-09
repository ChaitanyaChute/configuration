from __future__ import annotations

from pathlib import Path

import sqlglot
from sqlglot import exp

from driftgraph.parsers.base import (
    LAYER_RANKS,
    ParsedRepoIR,
    SourceFileIR,
    TableIR,
    rel_path,
)


def parse_sql_file(path: Path, root: Path, *, dialect: str = "postgres") -> ParsedRepoIR:
    """Parse SQL DDL migrations into TableIR nodes with column schemas."""
    ir = ParsedRepoIR()
    text = path.read_text(encoding="utf-8")
    rel = rel_path(path, root)
    layer_name = "sql"
    layer_rank = LAYER_RANKS[layer_name]

    ir.source_files[rel] = SourceFileIR(
        path=rel, format="sql", layer_name=layer_name, layer_rank=layer_rank
    )

    for stmt in sqlglot.parse(text, read=dialect):
        if stmt is None:
            continue
        if isinstance(stmt, exp.Create) and str(stmt.kind).upper() == "TABLE":
            tbl = stmt.find(exp.Table)
            if tbl and tbl.name:
                cols = [col.name for col in stmt.find_all(exp.ColumnDef) if col.name]
                ir.tables[tbl.name.lower()] = TableIR(
                    name=tbl.name.lower(),
                    columns=cols,
                    source_file=rel,
                )
    return ir
