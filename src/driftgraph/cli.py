from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table

from driftgraph.db import open_db
from driftgraph.db.queries import (
    QueryResult,
    query_env_drift,
    query_explain_provenance,
    run_all_checks,
)
from driftgraph.resolver import ingest_repository

app = typer.Typer(
    name="driftgraph",
    help="Config misconvergence detector and living architecture diagram powered by Relate.",
    no_args_is_help=True,
)
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
console = Console()


def _open_target(
    target: Optional[Path],
    db: Optional[Path],
    repo: Optional[Path],
):
    """Resolve either a .rl database path or a repo directory (:memory: ingest)."""
    chosen_repo = repo
    chosen_db = db

    if target is not None:
        if target.is_dir():
            chosen_repo = target
        else:
            chosen_db = target

    if chosen_repo is not None:
        _, conn = ingest_repository(chosen_repo, ":memory:", close_conn=False)
        assert conn is not None
        return conn

    if chosen_db is not None:
        if not chosen_db.exists():
            raise typer.BadParameter(f"Relate store not found: {chosen_db}")
        return open_db(chosen_db, reset=False)

    default_db = Path("driftgraph.rl")
    if default_db.exists():
        return open_db(default_db, reset=False)

    raise typer.BadParameter(
        "Provide a repo path or .rl file (e.g. `driftgraph check examples/acme-commerce.rl`)."
    )


def _print_cypher(queries: list[QueryResult] | dict[str, QueryResult]) -> None:
    items = list(queries.values()) if isinstance(queries, dict) else queries
    for qr in items:
        console.print(
            Panel(
                f"{escape(qr.cypher)}\n\n[dim]Params: {escape(json.dumps(qr.params))}[/dim]",
                title=f"Cypher {escape(f'[{qr.name}]')}",
                border_style="cyan",
            )
        )


@app.command()
def ingest(
    repo_path: Path = typer.Argument(..., help="Path to configuration repository"),
    out: Path = typer.Option(Path("driftgraph.rl"), "--out", "-o", help="Output .rl database path"),
) -> None:
    """Parse configs, resolve precedence chains, infer topology, and write a Relate .rl store."""
    res, _ = ingest_repository(repo_path, out, reset=True, close_conn=True)
    rs = res.resolve_stats
    ls = res.link_stats

    table = Table(title=f"Ingested {res.repo_path} -> {out}")
    table.add_column("Metric", style="bold cyan")
    table.add_column("Count", justify="right")
    for label, val in [
        ("Environments", rs.environments),
        ("Services", rs.services),
        ("ConfigKeys", rs.config_keys),
        ("ConfigAssignments", rs.assignments),
        ("OVERRIDES edges", rs.override_edges),
        ("SourceFiles", rs.source_files),
        ("Secrets / Topics / Tables", f"{rs.secrets} / {rs.topics} / {rs.tables}"),
        ("CALLS / DEPENDS_ON", f"{ls.calls} / {ls.depends_on}"),
        ("PUBLISHES_TO / SUBSCRIBES_TO", f"{ls.publishes_to} / {ls.subscribes_to}"),
        ("READS / WRITES", f"{ls.reads} / {ls.writes}"),
        ("MOUNTS_SECRET", ls.mounts_secret),
    ]:
        table.add_row(label, str(val))
    console.print(table)


@app.command()
def check(
    target: Optional[Path] = typer.Argument(None, help="Path to .rl store or repository directory"),
    db: Optional[Path] = typer.Option(None, "--db", "-d", help="Relate .rl store path"),
    repo: Optional[Path] = typer.Option(None, "--repo", "-r", help="Repo path (uses :memory:)"),
    env: Optional[str] = typer.Option(None, "--env", "-e", help="Filter by environment (e.g. prod)"),
    fail_on_error: bool = typer.Option(False, "--fail-on-error", help="Exit 1 if findings exist"),
    as_json: bool = typer.Option(False, "--json", help="Emit JSON output"),
    show_cypher: bool = typer.Option(False, "--show-cypher", help="Print executed Cypher queries"),
) -> None:
    """Detect cross-service mismatches, orphan topics, shared secrets, prod DEBUG, and dual writers."""
    conn = _open_target(target, db, repo)
    try:
        findings, executed = run_all_checks(conn, env=env)
    finally:
        conn.close()

    if as_json:
        payload = {"findings": [f.to_dict() for f in findings]}
        if show_cypher:
            payload["cypher"] = {k: v.cypher for k, v in executed.items()}
        typer.echo(json.dumps(payload, indent=2))
    else:
        if show_cypher:
            _print_cypher(executed)
        if not findings:
            console.print("[bold green]No config misconvergence issues detected.[/bold green]")
        else:
            table = Table(title=f"DriftGraph Findings ({len(findings)})")
            table.add_column("Severity", style="bold")
            table.add_column("Env")
            table.add_column("Issue")
            table.add_column("Detail")
            sev_styles = {"critical": "red", "high": "yellow", "medium": "magenta"}
            for f in findings:
                color = sev_styles.get(f.severity, "white")
                table.add_row(
                    f"[{color}]{f.severity.upper()}[/{color}]",
                    f.env,
                    f.title,
                    f.detail,
                )
            console.print(table)

    if fail_on_error and findings:
        raise typer.Exit(code=1)


@app.command()
def explain(
    service: str = typer.Argument(..., help="Service name (e.g. order-service)"),
    key: str = typer.Argument(..., help="Config key name (e.g. TLS_ENABLED)"),
    target: Optional[Path] = typer.Argument(None, help="Optional .rl store or repo path"),
    db: Optional[Path] = typer.Option(None, "--db", "-d", help="Relate .rl store path"),
    repo: Optional[Path] = typer.Option(None, "--repo", "-r", help="Repo path (uses :memory:)"),
    env: str = typer.Option("prod", "--env", "-e", help="Target environment"),
    show_cypher: bool = typer.Option(False, "--show-cypher", help="Print executed Cypher query"),
) -> None:
    """Trace the full OVERRIDES provenance stack for a service config key."""
    conn = _open_target(target, db, repo)
    try:
        qr = query_explain_provenance(conn, service=service, key=key, env=env)
    finally:
        conn.close()

    if show_cypher:
        _print_cypher([qr])

    if not qr.rows:
        console.print(f"[yellow]No ConfigKey found for {service}:{env}:{key}[/yellow]")
        raise typer.Exit(code=1)

    table = Table(title=f"Provenance for {service} :: {key} ({env})")
    table.add_column("Status", style="bold")
    table.add_column("Layer")
    table.add_column("Value")
    table.add_column("Source File")
    table.add_column("Line", justify="right")

    for row in qr.rows:
        status = "[green]ACTIVE[/green]" if row["is_winner"] else "[dim]overridden[/dim]"
        table.add_row(
            status,
            f"{row['layer_name']} (rank {row['layer_rank']})",
            str(row["value"]),
            str(row["source_file"]),
            str(row["line"]),
        )
    console.print(table)


@app.command()
def drift(
    target: Optional[Path] = typer.Argument(None, help="Path to .rl store or repository directory"),
    db: Optional[Path] = typer.Option(None, "--db", "-d", help="Relate .rl store path"),
    repo: Optional[Path] = typer.Option(None, "--repo", "-r", help="Repo path (uses :memory:)"),
    from_env: str = typer.Option("staging", "--from", help="Baseline environment"),
    to_env: str = typer.Option("prod", "--to", help="Target environment"),
    show_cypher: bool = typer.Option(False, "--show-cypher", help="Print executed Cypher query"),
) -> None:
    """Compare effective configuration values between two environments."""
    conn = _open_target(target, db, repo)
    try:
        qr = query_env_drift(conn, env_a=from_env, env_b=to_env)
    finally:
        conn.close()

    if show_cypher:
        _print_cypher([qr])

    if not qr.rows:
        console.print(f"[green]No config drift between {from_env} and {to_env}.[/green]")
        return

    table = Table(title=f"Environment Drift: {from_env} -> {to_env} ({len(qr.rows)} keys)")
    table.add_column("Service", style="bold cyan")
    table.add_column("Key")
    table.add_column(f"{from_env} value")
    table.add_column(f"{to_env} value")
    table.add_column(f"{to_env} source")
    for r in qr.rows:
        table.add_row(
            r["service"],
            r["key"],
            f"{r['value_a']} ({r['layer_a']})",
            f"[yellow]{r['value_b']}[/yellow] ({r['layer_b']})",
            r["source_b"],
        )
    console.print(table)


@app.command()
def diff(
    base: Path = typer.Argument(..., help="Baseline .rl snapshot or repo directory"),
    head: Path = typer.Argument(..., help="Head .rl snapshot or repo directory"),
    env: str = typer.Option("prod", "--env", "-e", help="Environment for topology/check diff"),
    fail_on_new_issues: bool = typer.Option(False, "--fail-on-new-issues", help="Exit 1 if PR introduces new issues"),
    as_json: bool = typer.Option(False, "--json", help="Emit JSON output"),
) -> None:
    """Compare two Relate snapshots (or repo directories) for PR drift gating."""
    from driftgraph.db.diff import diff_targets

    report = diff_targets(base, head, env=env)
    if as_json:
        typer.echo(json.dumps(report, indent=2))
    else:
        table = Table(title=f"Snapshot Diff ({env}): {base} -> {head}")
        table.add_column("Category", style="bold")
        table.add_column("Detail")
        for item in report["added_findings"]:
            table.add_row("[red]NEW ISSUE[/red]", f"{item['title']}: {item['detail']}")
        for item in report["resolved_findings"]:
            table.add_row("[green]RESOLVED[/green]", item["title"])
        for item in report["config_changes"]:
            table.add_row("CONFIG DRIFT", f"{item['service']}.{item['key']}: {item['before']} -> {item['after']}")
        for item in report["edge_changes"]:
            table.add_row(f"EDGE {item['change'].upper()}", item["summary"])
        if table.row_count == 0:
            console.print("[green]No snapshot changes detected.[/green]")
        else:
            console.print(table)

    if fail_on_new_issues and report["added_findings"]:
        raise typer.Exit(code=1)


@app.command()
def diagram(
    target: Optional[Path] = typer.Argument(None, help="Path to .rl store or repository directory"),
    db: Optional[Path] = typer.Option(None, "--db", "-d", help="Relate .rl store path"),
    repo: Optional[Path] = typer.Option(None, "--repo", "-r", help="Repo path (uses :memory:)"),
    env: str = typer.Option("prod", "--env", "-e", help="Target environment"),
    out: Optional[Path] = typer.Option(None, "--out", "-o", help="Write Mermaid output to file"),
) -> None:
    """Generate a live Mermaid architecture flowchart directly from Relate."""
    from driftgraph.diagram.mermaid import generate_mermaid

    conn = _open_target(target, db, repo)
    try:
        mmd = generate_mermaid(conn, env=env)
    finally:
        conn.close()

    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(mmd + "\n", encoding="utf-8")
        console.print(f"[green]Wrote Mermaid diagram to {out}[/green]")
    else:
        typer.echo(mmd)


@app.command()
def ui(
    target: Optional[Path] = typer.Argument(None, help="Path to .rl store or repository directory"),
    db: Optional[Path] = typer.Option(None, "--db", "-d", help="Relate .rl store path"),
    repo: Optional[Path] = typer.Option(None, "--repo", "-r", help="Repo path (uses :memory:)"),
    host: str = typer.Option("127.0.0.1", "--host", help="Bind host"),
    port: int = typer.Option(8765, "--port", "-p", help="Bind port"),
) -> None:
    """Launch the interactive DriftGraph Web UI powered by FastAPI + Relate."""
    import uvicorn
    from driftgraph.api import create_app

    resolved_target = target or repo or db or Path("examples/acme-commerce.rl")
    fastapi_app = create_app(resolved_target)
    uvicorn.run(fastapi_app, host=host, port=port)


@app.command()
def mcp(
    target: Optional[Path] = typer.Argument(None, help="Path to .rl store or repository directory"),
    db: Optional[Path] = typer.Option(None, "--db", "-d", help="Relate .rl store path"),
    repo: Optional[Path] = typer.Option(None, "--repo", "-r", help="Repo path (uses :memory:)"),
) -> None:
    """Start the DriftGraph MCP stdio server for AI coding agents."""
    from driftgraph.mcp_server import run_mcp_server

    resolved_target = target or repo or db or Path("examples/acme-commerce.rl")
    run_mcp_server(resolved_target)
