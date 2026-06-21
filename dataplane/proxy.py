"""
MCP-QoS proxy (data-plane) — Phase 0 / early Phase 1 slice.

Transparent JSON-RPC proxy in front of unmodified stateless MCP servers. This slice
wires the *measurement* path end-to-end (classifier + decomposer + forwarder) so we
can run Gate G0 (stateless round-trip) and begin E1 characterization. The scheduling
components are present as clearly-marked PASS-THROUGH stubs:

    [PASS-THROUGH] token bucket   -> Phase 2 (Redis Lua)
    [PASS-THROUGH] TRUE WFQ       -> Phase 3 (WF2Q+)
    [PASS-THROUGH] backend admit  -> Phase 3 (per-backend semaphore)
    [PASS-THROUGH] adaptive throttle / retry-coalesce -> Phase 3/4

Decisions about *which* of these to enable (and scale-out level) belong to the QoS
Placement Controller (control-plane, Phase 4); the data plane only enforces.

Run:
    uvicorn dataplane.proxy:app --host 0.0.0.0 --port 8000
Env:
    MCP_SERVER_URL   target MCP server (default http://127.0.0.1:8001/mcp)
    MCP_TRACE_PATH   trace output (default results/proxy_trace.jsonl)
"""
from __future__ import annotations

import os
import time

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from dataplane import classifier
from dataplane.decomposer import Sample, TraceWriter

MCP_SERVER_URL = os.environ.get("MCP_SERVER_URL", "http://127.0.0.1:8001/mcp")

app = FastAPI(title="mcp-qos-proxy", version="0.1.0")
_client: httpx.AsyncClient | None = None
_trace: TraceWriter | None = None


@app.on_event("startup")
async def _startup() -> None:
    global _client, _trace
    # Keep-alive pool; round-robin LB over stateless instances is added in Phase 4.
    _client = httpx.AsyncClient(timeout=httpx.Timeout(30.0), limits=httpx.Limits(max_connections=512))
    _trace = TraceWriter()


@app.on_event("shutdown")
async def _shutdown() -> None:
    if _client is not None:
        await _client.aclose()
    if _trace is not None:
        _trace.close()


@app.get("/healthz")
async def healthz() -> dict:
    return {"status": "ok", "target": MCP_SERVER_URL}


@app.post("/mcp")
async def proxy(request: Request) -> JSONResponse:
    t_received = time.perf_counter_ns()

    raw = await request.body()
    body = await request.json()
    t_parsed = time.perf_counter_ns()

    cls = classifier.classify(dict(request.headers), body)

    # [PASS-THROUGH] token bucket / WFQ / backend admission -> Phases 2-3.
    # queue_ms stays 0 until the scheduler is wired in.
    t_dispatched = time.perf_counter_ns()

    assert _client is not None
    resp = await _client.post(MCP_SERVER_URL, content=raw,
                              headers={"content-type": "application/json"})
    t_forwarded = time.perf_counter_ns()

    payload = resp.json()
    t_completed = time.perf_counter_ns()

    server_exec_ms = 0.0
    ok = False
    if isinstance(payload, dict):
        result = payload.get("result") or {}
        server_exec_ms = float(result.get("server_exec_ms", 0.0))
        ok = "error" not in payload

    serialize_ms = (t_parsed - t_received) / 1e6
    queue_ms = (t_dispatched - t_parsed) / 1e6
    exec_ms = (t_forwarded - t_dispatched) / 1e6
    parse_ms = (t_completed - t_forwarded) / 1e6
    total_ms = (t_completed - t_received) / 1e6
    proxy_overhead_ms = total_ms - exec_ms  # everything not spent on the forwarded call

    assert _trace is not None
    _trace.write(Sample(
        ts_ns=t_received, tier=cls.tier, tool=cls.tool, cost_class=cls.cost_class,
        effect_class=cls.effect_class, backend_id=cls.backend_id,
        serialize_ms=round(serialize_ms, 4), queue_ms=round(queue_ms, 4),
        exec_ms=round(exec_ms, 4), server_exec_ms=round(server_exec_ms, 4),
        parse_ms=round(parse_ms, 4), proxy_overhead_ms=round(proxy_overhead_ms, 4),
        total_ms=round(total_ms, 4), ok=ok,
    ))

    return JSONResponse(payload, status_code=resp.status_code)
