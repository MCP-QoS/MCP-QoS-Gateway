"""
WFQ (virtual-time) + per-backend admission scheduler (CN2) — Phase 2.

This is the data-plane mechanism that an opaque API-layer proxy structurally cannot
provide: because the classifier reads the typed JSON-RPC call, the scheduler knows
*which shared backend* each request hits and admits at most that backend's capacity,
ordering the waiting queue by **virtual-time fair queuing** (per-tier weights) so
latency-sensitive (interactive) requests jump ahead of batch/background under contention.

Two coupled ideas:
  * Backend-aware admission (CN2/CN3): one gate per backend_id, capacity ~ the real
    backend's concurrency (Postgres pool size, API-stub concurrency). The proxy caps
    in-flight forwards so the shared backend is not driven past its knee.
  * Virtual-time WFQ (SFQ): waiters are released in increasing virtual-finish-tag order.
    Higher-weight tiers accrue smaller tag increments -> served sooner -> bounded delay
    relative to an idealized fair share (the Parekh-Gallager intuition; not claimed novel).

In-process / single-proxy by design (asyncio). Multi-proxy distribution via Redis is a
scale concern; the algorithm is identical.

Phase 4: weights and per-backend capacities are RUNTIME-MUTABLE — the QoS Placement
Controller (control/qpc_controller.py) sets them through the proxy's /control/config
endpoint every control interval. The data plane only enforces; it never chooses.
"""
from __future__ import annotations

import asyncio
import heapq
import itertools
import os

# Per-tier WFQ weights (plan: interactive 8 / batch 5 / background 1). Default only —
# the controller overwrites these at runtime via set_weights().
WEIGHTS = {"interactive": 8.0, "batch": 5.0, "background": 1.0}


def set_weights(weights: dict[str, float]) -> None:
    """Controller actuator: replace per-tier WFQ weights (takes effect on the next tag)."""
    for tier, w in weights.items():
        if w > 0:
            WEIGHTS[tier] = float(w)

# Per-backend admission capacity (match the real backends: PG pool, API-stub C).
_DEFAULT_CAP = {"postgres": 8, "external_api": 8, "fs": 64, "unknown": 32}


def _capacity_for(backend_id: str) -> int:
    env = os.environ.get(f"QOS_CAP_{backend_id.upper()}")
    if env:
        return int(env)
    return _DEFAULT_CAP.get(backend_id, 32)


class _BackendGate:
    """Admission gate for one shared backend: capacity slots + WFQ-ordered wait queue."""

    def __init__(self, capacity: int) -> None:
        self.capacity = capacity
        self.in_flight = 0
        # heap of (vfinish, seq, fut, vstart): ordered by finish tag; start tag carried so
        # virtual time can advance to the SERVED request's start (see _tag).
        self._waiters: list[tuple[float, int, asyncio.Future, float]] = []
        self._vtime = 0.0
        self._last_finish: dict[str, float] = {t: 0.0 for t in WEIGHTS}
        self._seq = itertools.count()
        self._lock = asyncio.Lock()

    def _tag(self, tier: str) -> tuple[float, float]:
        """Start-time Fair Queuing tags: start = max(vtime, last_finish[tier]),
        finish = start + 1/weight. Returns (start, finish)."""
        w = WEIGHTS.get(tier, 1.0)
        start = max(self._vtime, self._last_finish.get(tier, 0.0))
        finish = start + 1.0 / w
        self._last_finish[tier] = finish
        return start, finish

    async def acquire(self, tier: str) -> float:
        """Return queue-wait seconds (0 if admitted immediately)."""
        loop = asyncio.get_event_loop()
        async with self._lock:
            start, finish = self._tag(tier)
            if self.in_flight < self.capacity:
                self.in_flight += 1
                # Advance virtual time to the STARTING request's start tag — NOT its finish
                # tag. Advancing to finish tags lets a flooding low-weight flow drag vtime up
                # and erase a latency-sensitive flow's accrued priority, degenerating WFQ to
                # FIFO. (This bug was masked while interactive traffic was low-rate; a
                # high-rate slow_api flood exposed it — Phase 6.)
                self._vtime = max(self._vtime, start)
                return 0.0
            fut: asyncio.Future = loop.create_future()
            heapq.heappush(self._waiters, (finish, next(self._seq), fut, start))
        t0 = loop.time()
        try:
            await fut  # released to us when a slot is handed over (slot count unchanged)
        except asyncio.CancelledError:
            # Cancelled after the slot was already handed to us (future resolved, task not
            # yet resumed): we own a slot nobody will release, so give it back. A waiter
            # cancelled while still queued owns nothing; release() skips its future.
            if fut.done() and not fut.cancelled():
                await self.release()
            raise
        return loop.time() - t0

    def _pop_live_waiter(self) -> asyncio.Future | None:
        """Pop the highest-priority waiter that is still waiting, discarding cancelled ones.
        Must be called with the lock held."""
        while self._waiters:
            _finish, _seq, fut, start = heapq.heappop(self._waiters)
            if fut.done():
                continue  # cancelled while queued: it never held a slot
            self._vtime = max(self._vtime, start)   # served request's start tag
            return fut
        return None

    async def release(self) -> None:
        async with self._lock:
            # If the controller shrank capacity below the current in-flight count, shed
            # the slot instead of handing it over so in_flight drains to the new cap.
            if self.in_flight > self.capacity:
                self.in_flight = max(0, self.in_flight - 1)
                return
            fut = self._pop_live_waiter()
            if fut is not None:
                fut.set_result(None)  # hand the slot directly to the highest-priority waiter
                return
            self.in_flight = max(0, self.in_flight - 1)

    async def set_capacity(self, capacity: int) -> None:
        """Controller actuator: change the admission capacity. Increases admit waiters
        immediately (in WFQ order); decreases drain naturally as in-flight calls finish."""
        async with self._lock:
            self.capacity = max(1, int(capacity))
            while self.in_flight < self.capacity:
                fut = self._pop_live_waiter()
                if fut is None:
                    break
                self.in_flight += 1
                fut.set_result(None)


# ── Reserved interactive lane (E16, docs/21 §12.4) ────────────────────────────────────
# OFF by default. With QOS_LANE_FRACTION unset or 0, every gate is the plain _BackendGate above
# and nothing in this section runs (tests/test_lane.py pins that). When > 0, gates are
# _LaneBackendGate: the interactive tier is guaranteed ``r`` slots INSIDE the total cap, so the
# backend sees exactly the same concurrency trajectory as without the lane.

LANE_TIER = "interactive"


def lane_fraction() -> float:
    """Fraction of a backend's admission cap reserved for the interactive tier (0 = lane off)."""
    try:
        return max(0.0, min(0.9, float(os.environ.get("QOS_LANE_FRACTION", "0"))))
    except ValueError:
        return 0.0


class _LaneBackendGate(_BackendGate):
    """Gate with a strictly reserved interactive lane inside the total cap.

    r = min(max(1, floor(fraction * cap)), cap - 1) slots (0 when cap < 2) are never used by
    the batch/background tiers; interactive requests may use any free slot up to ``cap``.
    Reserved slots are NOT lent to other tiers (strict reservation), so protection is not
    eroded by borrowed slots; the cost is idle reserved slots when interactive demand is low.
    Waiters stay in WFQ (finish-tag) order; the first *eligible* waiter in that order is
    admitted, so an ineligible low tier never blocks an eligible interactive request.
    """

    def __init__(self, capacity: int, fraction: float) -> None:
        super().__init__(capacity)
        self.fraction = fraction
        self.ni_in_flight = 0          # non-interactive slots currently held
        # heap entries here are (vfinish, seq, fut, vstart, tier)

    def _reserved(self) -> int:
        c = self.capacity
        if c < 2:
            return 0
        return min(max(1, int(self.fraction * c)), c - 1)

    def _can_admit(self, tier: str) -> bool:
        if self.in_flight >= self.capacity:
            return False
        return tier == LANE_TIER or self.ni_in_flight < self.capacity - self._reserved()

    def _take(self, tier: str, start: float) -> None:
        self.in_flight += 1
        if tier != LANE_TIER:
            self.ni_in_flight += 1
        self._vtime = max(self._vtime, start)

    def _dispatch(self) -> None:
        """Admit eligible waiters in WFQ order. Must be called with the lock held."""
        skipped: list = []
        while self.in_flight < self.capacity and self._waiters:
            entry = heapq.heappop(self._waiters)
            _finish, _seq, fut, start, tier = entry
            if fut.done():
                continue                       # cancelled while queued: it never held a slot
            if not self._can_admit(tier):
                skipped.append(entry)
                continue
            self._take(tier, start)
            fut.set_result(None)
        for entry in skipped:
            heapq.heappush(self._waiters, entry)

    async def acquire(self, tier: str) -> float:
        loop = asyncio.get_event_loop()
        async with self._lock:
            start, finish = self._tag(tier)
            if self._can_admit(tier):
                self._take(tier, start)
                return 0.0
            fut: asyncio.Future = loop.create_future()
            heapq.heappush(self._waiters, (finish, next(self._seq), fut, start, tier))
        t0 = loop.time()
        try:
            await fut
        except asyncio.CancelledError:
            if fut.done() and not fut.cancelled():
                await self.release_tier(tier)  # slot was handed to us but never used
            raise
        return loop.time() - t0

    async def release_tier(self, tier: str) -> None:
        async with self._lock:
            self.in_flight = max(0, self.in_flight - 1)
            if tier != LANE_TIER:
                self.ni_in_flight = max(0, self.ni_in_flight - 1)
            self._dispatch()

    async def release(self) -> None:
        raise RuntimeError("lane gate needs the tier: release through the slot token")

    async def set_capacity(self, capacity: int) -> None:
        async with self._lock:
            self.capacity = max(1, int(capacity))
            self._dispatch()


class _LaneSlot:
    """Token returned for lane gates so callers keep using ``await gate.release()``."""

    __slots__ = ("_gate", "_tier", "_done")

    def __init__(self, gate: _LaneBackendGate, tier: str) -> None:
        self._gate, self._tier, self._done = gate, tier, False

    async def release(self) -> None:
        if not self._done:
            self._done = True
            await self._gate.release_tier(self._tier)


class WFQAdmission:
    """Holds one gate per backend_id."""

    def __init__(self) -> None:
        self._gates: dict[str, _BackendGate] = {}
        self._lock = asyncio.Lock()

    async def _gate(self, backend_id: str) -> _BackendGate:
        async with self._lock:
            g = self._gates.get(backend_id)
            if g is None:
                frac = lane_fraction()
                if frac > 0:
                    g = _LaneBackendGate(_capacity_for(backend_id), frac)
                else:
                    g = _BackendGate(_capacity_for(backend_id))
                self._gates[backend_id] = g
            return g

    async def acquire(self, backend_id: str, tier: str) -> tuple[_BackendGate, float]:
        g = await self._gate(backend_id)
        wait_s = await g.acquire(tier)
        if isinstance(g, _LaneBackendGate):
            return _LaneSlot(g, tier), wait_s      # type: ignore[return-value]
        return g, wait_s

    async def set_capacity(self, backend_id: str, capacity: int) -> None:
        g = await self._gate(backend_id)
        await g.set_capacity(capacity)

    def snapshot(self) -> dict[str, dict]:
        """Point-in-time gate state for the control plane (no locks: read-only ints)."""
        return {bid: {"capacity": g.capacity, "in_flight": g.in_flight,
                      "waiting": len(g._waiters)}
                for bid, g in self._gates.items()}
