"""
Stateless reference MCP server (Phase 0 / Phase 1 slice).

Implements a minimal JSON-RPC 2.0 `tools/call` surface with a small set of tools
whose execution latency is configurable, so we can characterize degradation (E1)
without yet wiring a real Postgres backend. Real shared backends (Postgres + a
rate-limited API stub) replace the simulated sleeps in Phase 1 (see plan section 6.10).

Statelessness (2026-07-28 spec): the server does NOT require or use an
``Mcp-Session-Id``. Any request can be served by any instance.

Run:
    uvicorn mcp_servers.reference_server:app --host 0.0.0.0 --port 8001
"""
from __future__ import annotations

import asyncio
import os
import random
import time
from dataclasses import dataclass

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

# --- Tool catalog -----------------------------------------------------------
# effect_class is informational here; the proxy classifier derives its own.
# base_ms is the simulated backend execution time; jitter adds realistic spread.


@dataclass(frozen=True)
class Tool:
    name: str
    base_ms: float
    jitter_ms: float
    effect_class: str  # READ | WRITE | EXTERNAL


TOOLS: dict[str, Tool] = {
    "file_read":         Tool("file_read",         5.0,   2.0,  "READ"),
    "db_query_simple":   Tool("db_query_simple",   30.0,  10.0, "READ"),
    "db_query_complex":  Tool("db_query_complex",  150.0, 50.0, "READ"),
    "slow_api":          Tool("slow_api",          500.0, 100.0, "EXTERNAL"),
    "write_record":      Tool("write_record",      40.0,  15.0, "WRITE"),
}

# Optional global latency multiplier to emulate a loaded/contended backend.
LATENCY_MULTIPLIER = float(os.environ.get("MCP_LATENCY_MULTIPLIER", "1.0"))

app = FastAPI(title="reference-mcp-server", version="0.1.0")


@app.get("/healthz")
async def healthz() -> dict:
    return {"status": "ok", "tools": list(TOOLS.keys())}


@app.post("/mcp")
async def mcp(request: Request) -> JSONResponse:
    """Handle a JSON-RPC 2.0 request. Only `tools/call` is implemented for the slice."""
    t0 = time.perf_counter_ns()
    body = await request.json()
    req_id = body.get("id")
    method = body.get("method")

    if method == "tools/list":
        return JSONResponse(_rpc_result(req_id, {"tools": [t.name for t in TOOLS.values()]}))

    if method != "tools/call":
        return JSONResponse(_rpc_error(req_id, -32601, f"method not found: {method}"))

    params = body.get("params") or {}
    name = params.get("name")
    tool = TOOLS.get(name)
    if tool is None:
        return JSONResponse(_rpc_error(req_id, -32602, f"unknown tool: {name}"))

    # Simulate backend execution time (replaced by real Postgres/API in Phase 1).
    exec_ms = max(0.0, random.gauss(tool.base_ms, tool.jitter_ms)) * LATENCY_MULTIPLIER
    await asyncio.sleep(exec_ms / 1000.0)

    server_ms = (time.perf_counter_ns() - t0) / 1e6
    result = {
        "tool": name,
        "effect_class": tool.effect_class,
        "ok": True,
        "server_exec_ms": round(exec_ms, 3),
        "server_total_ms": round(server_ms, 3),
    }
    return JSONResponse(_rpc_result(req_id, result))


def _rpc_result(req_id, result) -> dict:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _rpc_error(req_id, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}
