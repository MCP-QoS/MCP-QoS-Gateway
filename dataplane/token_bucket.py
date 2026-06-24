"""
In-process token bucket (per-agent rate policing) — Phase 2.

Classic token bucket: capacity + refill rate per agent/tier. Used as an optional policing
layer in front of the WFQ admission gate. Disabled by default in the QoS path so the
WFQ + backend-admission effect is measured cleanly; enable with TOKEN_BUCKET_ENABLED=1.
The Redis Lua version (atomic, multi-proxy) is the Phase-4 productionization; the
algorithm here is identical for a single proxy.
"""
from __future__ import annotations

import asyncio
import time

# Per-tier (capacity tokens, refill tokens/sec).
TIER_PARAMS = {
    "interactive": (20.0, 10.0),
    "batch": (10.0, 3.0),
    "background": (5.0, 0.5),
}


class TokenBucket:
    def __init__(self) -> None:
        self._state: dict[str, tuple[float, float]] = {}  # key -> (tokens, last_refill)
        self._lock = asyncio.Lock()

    async def allow(self, key: str, tier: str) -> bool:
        cap, refill = TIER_PARAMS.get(tier, (10.0, 5.0))
        now = time.monotonic()
        async with self._lock:
            tokens, last = self._state.get(key, (cap, now))
            tokens = min(cap, tokens + (now - last) * refill)
            if tokens >= 1.0:
                self._state[key] = (tokens - 1.0, now)
                return True
            self._state[key] = (tokens, now)
            return False
