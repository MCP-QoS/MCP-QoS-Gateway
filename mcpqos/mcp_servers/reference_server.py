"""
Stateless reference MCP server — Phase 1 (real shared backends).

JSON-RPC 2.0 `tools/call` surface routing tools to real, contended backends:

    file_read         -> fast local work (no shared backend)
    db_query_simple   -> Postgres: point/index lookup (READ)
    db_query_complex  -> Postgres: aggregation over ~50k rows (READ)
    write_record      -> Postgres: INSERT (WRITE, effectful)
    slow_api          -> rate-limited API stub over HTTP (EXTERNAL)

Real contention comes from (a) a BOUNDED asyncpg pool (PG_POOL_MAX) — past the pool
size, requests queue for a connection — and (b) the API stub's bounded concurrency.
This is what produces a genuine P99 cliff under multi-agent load (Gate G1).

Graceful fallback: if DATABASE_URL is unset (or asyncpg/connect fails) the db tools fall
back to simulated latency, and if API_STUB_URL is unset slow_api is simulated — so the
single-machine slice still runs with zero external services.

Statelessness (2026-07-28 spec): no Mcp-Session-Id required.

Run:
    uvicorn mcp_servers.reference_server:app --host 0.0.0.0 --port 8001
Env:
    DATABASE_URL     e.g. postgresql://postgres:mcpqos@127.0.0.1:5432/mcpqos
    PG_POOL_MAX      bounded connection pool size (default 10)  <- the contention knob
    DB_COMPLEX_FACTOR  how many times db_query_complex scans the docs table in one
                     statement (default 1). Real per-call work knob: modern Postgres on
                     fast hardware aggregates 50k rows in ~5ms, which makes the pool
                     impossible to saturate before the proxy event loop; raising the
                     factor restores a realistic heavy-analytics service time without
                     touching the schema or faking latency with sleeps.
    API_STUB_URL     e.g. http://127.0.0.1:8002/call
    MCP_LATENCY_MULTIPLIER  multiply simulated fallbacks (default 1.0)
"""
from __future__ import annotations

import asyncio
import os
import random
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


@dataclass(frozen=True)
class Tool:
    name: str
    effect_class: str
    sim_base_ms: float   # used only in fallback (no real backend configured)
    sim_jitter_ms: float
    description: str = ""


TOOLS: dict[str, Tool] = {
    "file_read":        Tool("file_read",        "READ",     5.0,   2.0,
                             "Read a small local file (fast, no shared backend)."),
    "db_query_simple":  Tool("db_query_simple",  "READ",     30.0,  10.0,
                             "Run a point/index lookup against Postgres (read-only)."),
    "db_query_complex": Tool("db_query_complex", "READ",     150.0, 50.0,
                             "Run a heavy aggregation against Postgres (read-only)."),
    "slow_api":         Tool("slow_api",         "EXTERNAL", 500.0, 100.0,
                             "Call the rate-limited external API stub."),
    "write_record":     Tool("write_record",     "WRITE",    40.0,  15.0,
                             "Insert a record into Postgres (effectful write)."),
}

# JSON-Schema for each tool so real MCP clients can construct calls. Kept minimal and honest.
_TOOL_SCHEMAS: dict[str, dict] = {
    "file_read":        {"type": "object",
                         "properties": {"path": {"type": "string", "description": "file path"}}},
    "db_query_simple":  {"type": "object",
                         "properties": {"q": {"type": "string", "description": "lookup key"}}},
    "db_query_complex": {"type": "object", "properties": {}},
    "slow_api":         {"type": "object", "properties": {}},
    "write_record":     {"type": "object",
                         "properties": {"q": {"type": "string", "description": "agent id / payload"}}},
}


def _tool_defs() -> list[dict]:
    """Full MCP tool definitions (name + description + inputSchema + effect annotation)."""
    out = []
    for name, t in TOOLS.items():
        out.append({
            "name": name,
            "description": t.description,
            "inputSchema": _TOOL_SCHEMAS.get(name, {"type": "object", "properties": {}}),
            "annotations": {"readOnlyHint": t.effect_class == "READ",
                            "destructiveHint": t.effect_class == "WRITE"},
        })
    return out

DATABASE_URL = os.environ.get("DATABASE_URL")
PG_POOL_MAX = int(os.environ.get("PG_POOL_MAX", "10"))
DB_COMPLEX_FACTOR = max(1, int(os.environ.get("DB_COMPLEX_FACTOR", "1")))
API_STUB_URL = os.environ.get("API_STUB_URL")
LATENCY_MULTIPLIER = float(os.environ.get("MCP_LATENCY_MULTIPLIER", "1.0"))

_pool = None
_http: httpx.AsyncClient | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _pool, _http
    _http = httpx.AsyncClient(timeout=httpx.Timeout(30.0),
                              limits=httpx.Limits(max_connections=512))
    if DATABASE_URL:
        try:
            import asyncpg  # lazy: only needed when a DB is configured
            # min==max bounds the pool tightly so contention is real and tunable.
            _pool = await asyncpg.create_pool(DATABASE_URL, min_size=1, max_size=PG_POOL_MAX)
        except Exception as e:  # noqa: BLE001
            print(f"[reference_server] Postgres unavailable, using simulated DB latency: {e}")
            _pool = None
    try:
        yield
    finally:
        if _http is not None:
            await _http.aclose()
        if _pool is not None:
            await _pool.close()


app = FastAPI(title="reference-mcp-server", version="0.2.0", lifespan=lifespan)


@app.get("/healthz")
async def healthz() -> dict:
    return {
        "status": "ok",
        "postgres": bool(_pool),
        "api_stub": bool(API_STUB_URL),
        "pool_max": PG_POOL_MAX if _pool else None,
        "tools": list(TOOLS.keys()),
    }


@app.post("/mcp")
async def mcp(request: Request) -> JSONResponse:
    t0 = time.perf_counter_ns()
    body = await request.json()
    req_id = body.get("id")
    method = body.get("method")

    if method == "initialize":
        return JSONResponse(_ok(req_id, {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "reference-mcp-server", "version": "0.2.0"}}))
    if method == "tools/list":
        return JSONResponse(_ok(req_id, {"tools": _tool_defs()}))
    if method != "tools/call":
        return JSONResponse(_err(req_id, -32601, f"method not found: {method}"))

    params = body.get("params") or {}
    name = params.get("name")
    args = params.get("arguments") or {}
    tool = TOOLS.get(name)
    if tool is None:
        return JSONResponse(_err(req_id, -32602, f"unknown tool: {name}"))

    try:
        backend = await _execute(name, args)
    except Exception as e:  # noqa: BLE001 -- surface backend failures as JSON-RPC errors
        return JSONResponse(_err(req_id, -32000, f"backend error: {e}"))

    server_ms = (time.perf_counter_ns() - t0) / 1e6
    return JSONResponse(_ok(req_id, {
        "tool": name,
        "effect_class": tool.effect_class,
        "ok": True,
        "backend": backend,
        "server_exec_ms": round(server_ms, 3),
    }))


async def _execute(name: str, args: dict) -> str:
    """Route to a real backend; fall back to simulated latency if unconfigured."""
    if name == "file_read":
        await asyncio.sleep(_sim_ms("file_read") / 1000.0)
        return "fs"

    if name in ("db_query_simple", "db_query_complex", "write_record"):
        if _pool is None:
            await asyncio.sleep(_sim_ms(name) / 1000.0)
            return "postgres(sim)"
        async with _pool.acquire() as conn:  # blocks here when pool is exhausted -> real queueing
            if name == "db_query_simple":
                topic = f"topic_{random.randint(0, 199)}"
                await conn.fetchval("SELECT count(*) FROM docs WHERE topic = $1", topic)
            elif name == "db_query_complex":
                # generate_series cross join repeats the full-table aggregation
                # DB_COMPLEX_FACTOR times inside ONE statement: real CPU/buffer work
                # scaling the service time S without schema changes or sleeps.
                await conn.fetch(
                    "SELECT topic, avg(score) AS s FROM docs, generate_series(1, $1) g "
                    "GROUP BY topic ORDER BY s DESC LIMIT 20", DB_COMPLEX_FACTOR)
            else:  # write_record (effectful)
                await conn.execute(
                    "INSERT INTO events (agent_id, payload) VALUES ($1, $2)",
                    str(args.get("q", "anon")), "x")
        return "postgres"

    if name == "slow_api":
        if not API_STUB_URL:
            await asyncio.sleep(_sim_ms("slow_api") / 1000.0)
            return "external_api(sim)"
        assert _http is not None
        r = await _http.post(API_STUB_URL)
        if r.status_code == 429:
            raise RuntimeError("external_api rate_limited (429)")
        return "external_api"

    await asyncio.sleep(_sim_ms(name) / 1000.0)
    return "sim"


def _sim_ms(name: str) -> float:
    t = TOOLS[name]
    return max(0.0, random.gauss(t.sim_base_ms, t.sim_jitter_ms)) * LATENCY_MULTIPLIER


def _ok(req_id, result) -> dict:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _err(req_id, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}
