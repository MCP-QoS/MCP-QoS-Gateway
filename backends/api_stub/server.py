"""
Rate-limited external-API stub (shared backend type #2) — Phase 1, runtime-resizable (Phase 6).

A real contended resource with NO external dependency: a bounded-concurrency server
(capacity C) with a bounded wait queue (K). Past C concurrent in-flight calls requests
queue; past K waiting they are rejected with HTTP 429. This produces a genuine
M/M/c/K-style latency cliff as offered load crosses the knee — the real contention the
asyncio.sleep slice lacked, and the resource the proxy's backend-aware admission (CN2)
and contention-migration study (CN3) act on.

Phase 6 makes the concurrency C **runtime-resizable** via POST /admin/concurrency. That is
the capacity-shift injector for the adaptation experiment (E9, Gate G6): tightening C
mid-run (a rate limit dropping, a replica dying) makes a static admission cap that was
right suddenly over-admit, and the QPC controller must detect the shift and re-identify.
The limiter is a manual counter + condition (not asyncio.Semaphore) precisely so C can be
resized while calls are in flight.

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

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

C = int(os.environ.get("API_CONCURRENCY", "8"))
K = int(os.environ.get("API_QUEUE_MAX", "64"))
BASE_MS = float(os.environ.get("API_BASE_MS", "80"))
JITTER_MS = float(os.environ.get("API_JITTER_MS", "20"))


class ResizableLimiter:
    """A concurrency limiter whose capacity can change while permits are checked out.

    asyncio.Semaphore can't shrink below its outstanding permits, so we track the count
    manually behind a Condition. Shrinking just lowers the ceiling — in-flight calls drain
    naturally and new ones wait until in_use < capacity; growing wakes waiters.
    """

    def __init__(self, capacity: int) -> None:
        self.capacity = capacity
        self.in_use = 0
        self.waiting = 0
        self._cond = asyncio.Condition()

    async def acquire(self) -> None:
        async with self._cond:
            self.waiting += 1
            try:
                while self.in_use >= self.capacity:
                    await self._cond.wait()
            finally:
                self.waiting -= 1
            self.in_use += 1

    async def release(self) -> None:
        async with self._cond:
            self.in_use = max(0, self.in_use - 1)
            self._cond.notify_all()

    async def resize(self, capacity: int) -> None:
        async with self._cond:
            self.capacity = max(1, capacity)
            self._cond.notify_all()


app = FastAPI(title="rate-limited-api-stub", version="0.2.0")
_lim = ResizableLimiter(C)


@app.get("/healthz")
async def healthz() -> dict:
    return {"status": "ok", "concurrency": _lim.capacity, "queue_max": K,
            "in_use": _lim.in_use, "waiting": _lim.waiting}


@app.post("/admin/concurrency")
async def set_concurrency(request: Request) -> dict:
    """Capacity-shift injector (E9): resize C at runtime."""
    body = await request.json()
    new_c = int(body["value"])
    await _lim.resize(new_c)
    return {"concurrency": _lim.capacity}


@app.post("/call")
async def call() -> JSONResponse:
    if _lim.waiting >= K:
        # Backend is saturated past its wait budget -> shed load (real 429).
        return JSONResponse({"ok": False, "error": "rate_limited"}, status_code=429)

    t_enqueue = time.perf_counter_ns()
    await _lim.acquire()
    try:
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
        await _lim.release()
