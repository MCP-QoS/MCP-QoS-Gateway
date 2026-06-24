"""
Rate-limited external-API stub (shared backend type #2) — Phase 1.

A real contended resource with NO external dependency: a bounded-concurrency server
(semaphore of size C) with a bounded wait queue (K). Past C concurrent in-flight calls
requests queue; past K waiting they are rejected with HTTP 429. This produces a genuine
M/M/c/K-style latency cliff as offered load crosses the knee — the real contention the
asyncio.sleep slice lacked, and the resource the proxy's backend-aware admission (CN2)
and contention-migration study (CN3) act on.

Run:
    uvicorn backends.api_stub.server:app --host 0.0.0.0 --port 8002
Env:
    API_CONCURRENCY  in-flight slots C        (default 8)
    API_QUEUE_MAX    max waiting before 429 K (default 64)
    API_BASE_MS      service time mean        (default 80)
    API_JITTER_MS    service time stddev      (default 20)
"""
from __future__ import annotations

import asyncio
import os
import random
import time

from fastapi import FastAPI
from fastapi.responses import JSONResponse

C = int(os.environ.get("API_CONCURRENCY", "8"))
K = int(os.environ.get("API_QUEUE_MAX", "64"))
BASE_MS = float(os.environ.get("API_BASE_MS", "80"))
JITTER_MS = float(os.environ.get("API_JITTER_MS", "20"))

app = FastAPI(title="rate-limited-api-stub", version="0.1.0")
_sem = asyncio.Semaphore(C)
_waiting = 0  # requests blocked on the semaphore


@app.get("/healthz")
async def healthz() -> dict:
    return {"status": "ok", "concurrency": C, "queue_max": K}


@app.post("/call")
async def call() -> JSONResponse:
    global _waiting
    if _waiting >= K:
        # Backend is saturated past its wait budget -> shed load (real 429).
        return JSONResponse({"ok": False, "error": "rate_limited"}, status_code=429)

    _waiting += 1
    t_enqueue = time.perf_counter_ns()
    try:
        async with _sem:
            queue_ms = (time.perf_counter_ns() - t_enqueue) / 1e6
            svc = max(0.0, random.gauss(BASE_MS, JITTER_MS))
            await asyncio.sleep(svc / 1000.0)
            return JSONResponse({
                "ok": True,
                "backend": "external_api",
                "queue_ms": round(queue_ms, 3),
                "service_ms": round(svc, 3),
            })
    finally:
        _waiting -= 1
