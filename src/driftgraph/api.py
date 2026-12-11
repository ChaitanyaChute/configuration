from __future__ import annotations
import atexit
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
import re
from pathlib import Path
from typing import Any, Union
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from driftgraph.db.queries import (
    query_blast_radius,
    query_env_drift,
    query_explain_provenance,
    query_service_configs,
    query_summary,
    query_topology,
    run_all_checks,
    run_raw_cypher,
)
from driftgraph.db.schema import open_db
from driftgraph.diagram.mermaid import generate_mermaid
from driftgraph.mcp_server import create_mcp_server
from driftgraph.resolver import analyze_in_memory_files, ingest_repository

WRITE_CYPHER_RE = re.compile(
    r"\b(CREATE|MERGE|DELETE|DETACH|SET|REMOVE|DROP|LOAD\s+CSV)\b",
    re.IGNORECASE,
)


class _McpSubdomainMiddleware:

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope.get("path") == "/":
            headers = dict(scope.get("headers") or [])
            host = headers.get(b"host", b"").decode("latin1").lower()
            method = scope.get("method", "GET").upper()
            accept = headers.get(b"accept", b"").decode("latin1").lower()
            if host.startswith("mcp.") and (method != "GET" or "text/event-stream" in accept):
                scope = dict(scope)
                scope["path"] = "/mcp"
                scope["raw_path"] = b"/mcp"
        await self.app(scope, receive, send)


class CypherRequest(BaseModel):
    cypher: str = Field(..., min_length=1)
    params: dict[str, Any] = Field(default_factory=dict)
    files: dict[str, str] | None = None


class AnalyzeRequest(BaseModel):
    files: dict[str, str]
    env: str = "prod"


class _GraphStore:
    """Thread-affine safe wrapper running all Relate calls on one dedicated thread."""

    def __init__(self, target: Union[str, Path]) -> None:
        self.target = Path(target)
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="relate-db")
        self._mem_conn = None

        if self.target.is_dir():
            def _init_mem():
                _, conn = ingest_repository(self.target, ":memory:", close_conn=False)
                return conn

            self._mem_conn = self._executor.submit(_init_mem).result()
        elif not self.target.exists():
            raise FileNotFoundError(f"DriftGraph target not found: {self.target}")
        atexit.register(self.close)

    def run(self, fn):
        def _exec():
            if self._mem_conn is not None:
                return fn(self._mem_conn)
            conn = open_db(self.target, reset=False)
            try:
                return fn(conn)
            finally:
                conn.close()

        return self._executor.submit(_exec).result()

    def close(self) -> None:
        if getattr(self, "_closed", False):
            return
        self._closed = True
        if self._mem_conn is not None:
            def _close_conn():
                self._mem_conn.close()
                self._mem_conn = None
            try:
                self._executor.submit(_close_conn).result()
            except Exception:
                pass
        self._executor.shutdown(wait=True)


def _find_static_dir() -> Path | None:
    pkg_static = Path(__file__).resolve().parent / "static"
    if (pkg_static / "index.html").exists():
        return pkg_static
    web_dist = Path(__file__).resolve().parents[2] / "web" / "dist"
    if (web_dist / "index.html").exists():
        return web_dist
    return None


def create_app(target: Union[str, Path] = "examples/acme-commerce.rl") -> FastAPI:
    """Create the FastAPI application bound to a .rl database or repo directory."""
    store = _GraphStore(target)
    mcp_server = create_mcp_server(target)
    mcp_http_app = (
        mcp_server.streamable_http_app(
            streamable_http_path="/mcp",
            host="0.0.0.0",
            stateless_http=True,
            json_response=True,
        )
        if hasattr(mcp_server, "streamable_http_app")
        else None
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            if mcp_http_app is not None:
                async with mcp_http_app.router.lifespan_context(mcp_http_app):
                    yield
            else:
                yield
        finally:
            store.close()

    app = FastAPI(
        title="DriftGraph API",
        description="Config misconvergence & living architecture graph powered by Relate",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Mcp-Session-Id"],
    )
    app.add_middleware(_McpSubdomainMiddleware)

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "target": str(store.target)}

    @app.get("/api/summary")
    def summary() -> dict[str, Any]:
        def _work(conn):
            qr = query_summary(conn)
            envs = [
                r["name"]
                for r in conn.execute(
                    "MATCH (e:Environment) RETURN e.name AS name ORDER BY name"
                ).fetchall()
            ]
            findings, _ = run_all_checks(conn, env=None)
            counts = qr.rows[0] if qr.rows else {}
            return {
                "target": str(store.target),
                "environments": envs,
                "counts": counts,
                "findings_total": len(findings),
                "critical_total": sum(1 for f in findings if f.severity == "critical"),
                "high_total": sum(1 for f in findings if f.severity == "high"),
                "medium_total": sum(1 for f in findings if f.severity == "medium"),
                "cypher": qr.cypher,
            }

        return store.run(_work)

    @app.get("/api/topology")
    def topology(env: str = Query("prod")) -> dict[str, Any]:
        return store.run(lambda conn: query_topology(conn, env=env))

    @app.get("/api/checks")
    def checks(env: str | None = Query(None)) -> dict[str, Any]:
        def _work(conn):
            env_filter = None if env in {None, "", "all"} else env
            findings, executed = run_all_checks(conn, env=env_filter)
            return {
                "env": env or "all",
                "findings": [f.to_dict() for f in findings],
                "queries": {k: v.to_dict() for k, v in executed.items()},
            }

        return store.run(_work)

    @app.get("/api/service/{service}/configs")
    def service_configs(service: str, env: str = Query("prod")) -> dict[str, Any]:
        return store.run(
            lambda conn: query_service_configs(conn, service=service, env=env).to_dict()
        )

    @app.get("/api/provenance")
    def provenance(
        service: str = Query(...),
        key: str = Query(...),
        env: str = Query("prod"),
    ) -> dict[str, Any]:
        return store.run(
            lambda conn: query_explain_provenance(
                conn, service=service, key=key, env=env
            ).to_dict()
        )

    @app.get("/api/blast-radius")
    def blast_radius(target_name: str = Query(..., alias="target")) -> dict[str, Any]:
        return store.run(
            lambda conn: query_blast_radius(conn, target=target_name).to_dict()
        )

    @app.get("/api/drift")
    def env_drift(
        from_env: str = Query("staging"),
        to_env: str = Query("prod"),
    ) -> dict[str, Any]:
        return store.run(
            lambda conn: query_env_drift(conn, env_a=from_env, env_b=to_env).to_dict()
        )

    @app.get("/api/mermaid")
    def mermaid_diagram(env: str = Query("prod")) -> dict[str, Any]:
        def _work(conn):
            return {
                "env": env,
                "mermaid": generate_mermaid(conn, env=env),
            }

        return store.run(_work)

    @app.post("/api/cypher")
    def execute_cypher(req: CypherRequest) -> dict[str, Any]:
        if WRITE_CYPHER_RE.search(req.cypher):
            raise HTTPException(
                status_code=400,
                detail="Only read-only Cypher queries are allowed in the UI explorer.",
            )

        def _work(conn):
            res = run_raw_cypher(conn, req.cypher, req.params)
            cols = list(res.rows[0].keys()) if res.rows else []
            return {
                "cypher": res.cypher,
                "params": res.params,
                "columns": cols,
                "rows": res.rows,
            }

        try:
            if req.files:
                import tempfile
                with tempfile.TemporaryDirectory() as tmpdir:
                    root = Path(tmpdir).resolve()
                    for raw_path, content in req.files.items():
                        rel = Path(raw_path.replace("\\", "/"))
                        if rel.is_absolute() or ".." in rel.parts:
                            raise ValueError(f"Invalid relative path: {raw_path}")
                        dest = (root / rel).resolve()
                        dest.relative_to(root)
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        dest.write_text(content, encoding="utf-8")
                    _, mem_conn = ingest_repository(root, ":memory:", close_conn=False)
                    assert mem_conn is not None
                    try:
                        return _work(mem_conn)
                    finally:
                        mem_conn.close()
            return store.run(_work)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/analyze")
    def analyze_configs(req: AnalyzeRequest) -> dict[str, Any]:
        try:
            return analyze_in_memory_files(req.files, env=req.env, include_details=True)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    static_dir = _find_static_dir()
    if static_dir is not None:
        assets_dir = static_dir / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/")
    def serve_root(request: Request):
        host = request.headers.get("host", "").lower()
        if host.startswith("mcp."):
            return JSONResponse(
                {
                    "service": "DriftGraph MCP Server",
                    "transport": "streamable-http",
                    "endpoint": "/mcp",
                    "root_alias": "/",
                }
            )
        if static_dir is None:
            return JSONResponse(
                {
                    "service": "DriftGraph API",
                    "status": "ok",
                    "health": "/api/health",
                    "docs": "/docs",
                    "mcp": "/mcp",
                }
            )
        return FileResponse(static_dir / "index.html")

    if mcp_http_app is not None:
        app.router.routes.extend(mcp_http_app.routes)

    return app
