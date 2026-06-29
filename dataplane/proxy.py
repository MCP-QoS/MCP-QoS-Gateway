"""
MCP-QoS proxy (data-plane) — Phase 2 (WFQ + backend-aware admission wired in).

Transparent JSON-RPC proxy in front of unmodified stateless MCP servers. Two modes,
selected by QOS_ENABLED, so the evaluation can A/B the *same* workload:

    QOS_ENABLED=0  (baseline)  -> pass-through FIFO: classify + measure + forward
    QOS_ENABLED=1  (qos)       -> classify -> [token bucket] -> WFQ + per-backend
                                  admission (CN2) -> forward -> release

The control plane (Phase 4) decides *whether* to enable QoS and how to set weights /
capacities; the data plane only enforces. Per-component timings (incl. real WFQ queue
wait) are recorded for the decomposition (CN5) and the estimator (C-D).

Run:
    uvicorn dataplane.proxy:app --host 0.0.0.0 --port 8000
Env:
    MCP_SERVER_URL         target MCP server (default http://127.0.0.1:8001/mcp)
    QOS_ENABLED            0|1 (default 0)
    TOKEN_BUCKET_ENABLED   0|1 (default 0)
    MCP_TRACE_PATH         trace output (default results/proxy_trace.jsonl)
"""
from __future__ import annotations

import os
import time
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from dataplane import classifier
from dataplane.decomposer import Sample, TraceWriter
from dataplane.scheduler import WFQAdmission
from dataplane.token_bucket import TokenBucket

MCP_SERVER_URL = os.environ.get("MCP_SERVER_URL", "http://127.0.0.1:8001/mcp")
QOS_ENABLED = os.environ.get("QOS_ENABLED", "0") == "1"
TOKEN_BUCKET_ENABLED = os.environ.get("TOKEN_BUCKET_ENABLED", "0") == "1"

_client: httpx.AsyncClient | None = None
_trace: TraceWriter | None = None
_sched = WFQAdmission()
_bucket = TokenBucket()


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _client, _trace
    _client = httpx.AsyncClient(timeout=httpx.Timeout(30.0), limits=httpx.Limits(max_connections=512))
    _trace = TraceWriter()
    try:
        yield
    finally:
        if _client is not None:
            await _client.aclose()
        if _trace is not None:
            _trace.close()


app = FastAPI(title="mcp-qos-proxy", version="0.2.0", lifespan=lifespan)


@app.get("/healthz")
async def healthz() -> dict:
    return {"status": "ok", "target": MCP_SERVER_URL,
            "qos_enabled": QOS_ENABLED, "token_bucket": TOKEN_BUCKET_ENABLED}


@app.post("/mcp")
async def proxy(request: Request) -> JSONResponse:
    t_received = time.perf_counter_ns()
    raw = await request.body()
    body = await request.json()
    t_parsed = time.perf_counter_ns()

    cls = classifier.classify(dict(request.headers), body)

    queue_ms = 0.0
    gate = None
    if QOS_ENABLED:
        if TOKEN_BUCKET_ENABLED:
            # Policing: if over rate, the WFQ wait below still applies; we just record it.
            await _bucket.allow(cls.tier, cls.tier)
        gate, wait_s = await _sched.acquire(cls.backend_id, cls.tier)
        queue_ms = wait_s * 1000.0

    t_dispatched = time.perf_counter_ns()
    try:
        assert _client is not None
        resp = await _client.post(MCP_SERVER_URL, content=raw,
                                  headers={"content-type": "application/json"})
        t_forwarded = time.perf_counter_ns()
        payload = resp.json()
        t_completed = time.perf_counter_ns()
        status = resp.status_code
    finally:
        if gate is not None:
            await gate.release()

    server_exec_ms, ok = 0.0, False
    if isinstance(payload, dict):
        result = payload.get("result") or {}
        server_exec_ms = float(result.get("server_exec_ms", 0.0))
        ok = "error" not in payload

    serialize_ms = (t_parsed - t_received) / 1e6
    exec_ms = (t_forwarded - t_dispatched) / 1e6
    parse_ms = (t_completed - t_forwarded) / 1e6
    total_ms = (t_completed - t_received) / 1e6
    # Proxy overhead = everything not the forwarded call and not WFQ queueing.
    proxy_overhead_ms = total_ms - exec_ms - queue_ms

    assert _trace is not None
    _trace.write(Sample(
        ts_ns=t_received, tier=cls.tier, tool=cls.tool, cost_class=cls.cost_class,
        effect_class=cls.effect_class, backend_id=cls.backend_id,
        serialize_ms=round(serialize_ms, 4), queue_ms=round(queue_ms, 4),
        exec_ms=round(exec_ms, 4), server_exec_ms=round(server_exec_ms, 4),
        parse_ms=round(parse_ms, 4), proxy_overhead_ms=round(proxy_overhead_ms, 4),
        total_ms=round(total_ms, 4), ok=ok,
    ))
    return JSONResponse(payload, status_code=status)
