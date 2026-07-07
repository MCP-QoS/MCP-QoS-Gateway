"""
MCP-QoS proxy (data-plane) — Phase 4 (runtime-controllable enforcement).

Transparent JSON-RPC proxy in front of unmodified stateless MCP servers. Two modes,
so the evaluation can A/B the *same* workload:

    qos_enabled=0  (baseline)  -> pass-through FIFO: classify + measure + forward
    qos_enabled=1  (qos)       -> classify -> [token bucket] -> WFQ + per-backend
                                  admission (CN2) -> forward -> release

Phase 4 makes the enforcement configuration RUNTIME-MUTABLE: the QoS Placement
Controller (control/qpc_controller.py) reads a rolling telemetry window from
GET /control/state and actuates {qos_enabled, WFQ weights, per-backend admission
capacities} through POST /control/config every control interval. The data plane only
enforces; the placement decision lives in the control plane.

Per-component timings (incl. real WFQ queue wait) are recorded for the decomposition
(CN5) and the estimator (C-D).

Run:
    uvicorn dataplane.proxy:app --host 0.0.0.0 --port 8000
Env (initial values; the controller can change the first two at runtime):
    QOS_ENABLED            0|1 (default 0)
    TOKEN_BUCKET_ENABLED   0|1 (default 0)
    MCP_SERVER_URL         target MCP server (default http://127.0.0.1:8001/mcp)
    MCP_TRACE_PATH         trace output (default results/proxy_trace.jsonl)
"""
from __future__ import annotations

import os
import time
from collections import deque
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from dataplane import classifier, scheduler
from dataplane.decomposer import Sample, TraceWriter
from dataplane.scheduler import WFQAdmission
from dataplane.token_bucket import TokenBucket

MCP_SERVER_URL = os.environ.get("MCP_SERVER_URL", "http://127.0.0.1:8001/mcp")
TOKEN_BUCKET_ENABLED = os.environ.get("TOKEN_BUCKET_ENABLED", "0") == "1"

_qos_enabled = os.environ.get("QOS_ENABLED", "0") == "1"
_client: httpx.AsyncClient | None = None
_trace: TraceWriter | None = None
_sched = WFQAdmission()
_bucket = TokenBucket()

# Rolling telemetry window for the control plane: (wall_ts_s, tier, backend_id,
# total_ms, queue_ms, exec_ms, server_exec_ms, ok). deque append is O(1)/thread-safe
# under the GIL; /control/state aggregates the last `window_s` seconds on demand.
_window: deque[tuple] = deque(maxlen=50_000)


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


app = FastAPI(title="mcp-qos-proxy", version="0.4.0", lifespan=lifespan)


@app.get("/healthz")
async def healthz() -> dict:
    return {"status": "ok", "target": MCP_SERVER_URL,
            "qos_enabled": _qos_enabled, "token_bucket": TOKEN_BUCKET_ENABLED}


def _quantile(sorted_xs: list[float], q: float) -> float:
    if not sorted_xs:
        return 0.0
    idx = min(len(sorted_xs) - 1, int(round(q * (len(sorted_xs) - 1))))
    return sorted_xs[idx]


@app.get("/control/state")
async def control_state(window_s: float = 5.0) -> dict:
    """Telemetry for the QPC: current config + aggregates over the last window_s seconds."""
    cutoff = time.time() - window_s
    rows = [r for r in list(_window) if r[0] >= cutoff]

    per_tier: dict[str, dict] = {}
    per_backend: dict[str, dict] = {}
    mix: dict[str, dict[str, int]] = {}  # tier -> backend -> count
    for _, tier, backend, total, queue, execm, server, ok in rows:
        per_tier.setdefault(tier, {"total": [], "queue": [], "ok": 0, "n": 0})
        per_backend.setdefault(backend, {"server": [], "exec": [], "queue": [], "n": 0})
        t, b = per_tier[tier], per_backend[backend]
        t["total"].append(total); t["queue"].append(queue); t["n"] += 1; t["ok"] += int(ok)
        b["server"].append(server); b["exec"].append(execm); b["queue"].append(queue); b["n"] += 1
        mix.setdefault(tier, {}).setdefault(backend, 0)
        mix[tier][backend] += 1

    tiers_out = {}
    for tier, t in per_tier.items():
        xs = sorted(t["total"])
        tiers_out[tier] = {
            "n": t["n"], "rate_rps": round(t["n"] / window_s, 3),
            "ok_frac": round(t["ok"] / t["n"], 4) if t["n"] else 1.0,
            "mean_ms": round(sum(t["total"]) / t["n"], 3) if t["n"] else 0.0,
            "p50_ms": round(_quantile(xs, 0.50), 3), "p95_ms": round(_quantile(xs, 0.95), 3),
            "p99_ms": round(_quantile(xs, 0.99), 3),
            "mean_queue_ms": round(sum(t["queue"]) / t["n"], 3) if t["n"] else 0.0,
        }
    backends_out = {}
    for backend, b in per_backend.items():
        xs = sorted(b["server"])
        backends_out[backend] = {
            "n": b["n"], "rate_rps": round(b["n"] / window_s, 3),
            "mean_server_ms": round(sum(b["server"]) / b["n"], 3) if b["n"] else 0.0,
            "p10_server_ms": round(_quantile(xs, 0.10), 3),
            "min_server_ms": round(xs[0], 3) if xs else 0.0,
            "mean_exec_ms": round(sum(b["exec"]) / b["n"], 3) if b["n"] else 0.0,
            "mean_queue_ms": round(sum(b["queue"]) / b["n"], 3) if b["n"] else 0.0,
        }
    return {
        "config": {"qos_enabled": _qos_enabled, "weights": dict(scheduler.WEIGHTS),
                   "gates": _sched.snapshot()},
        "window_s": window_s, "per_tier": tiers_out, "per_backend": backends_out,
        "mix": mix,
    }


@app.post("/control/config")
async def control_config(request: Request) -> dict:
    """QPC actuator endpoint: set any of {qos_enabled, weights, caps} atomically enough
    for a control loop (each field applies immediately; requests in flight are unaffected)."""
    global _qos_enabled
    body = await request.json()
    if "qos_enabled" in body:
        _qos_enabled = bool(body["qos_enabled"])
    if "weights" in body:
        scheduler.set_weights({k: float(v) for k, v in body["weights"].items()})
    if "caps" in body:
        for backend_id, cap in body["caps"].items():
            await _sched.set_capacity(backend_id, int(cap))
    return {"applied": True, "qos_enabled": _qos_enabled,
            "weights": dict(scheduler.WEIGHTS), "gates": _sched.snapshot()}


@app.post("/mcp")
async def proxy(request: Request) -> JSONResponse:
    t_received = time.perf_counter_ns()
    raw = await request.body()
    body = await request.json()
    t_parsed = time.perf_counter_ns()

    cls = classifier.classify(dict(request.headers), body)

    queue_ms = 0.0
    gate = None
    if _qos_enabled:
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

    _window.append((time.time(), cls.tier, cls.backend_id,
                    total_ms, queue_ms, exec_ms, server_exec_ms, ok))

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
