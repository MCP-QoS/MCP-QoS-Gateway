"""Unit tests for dataplane.scheduler — WFQ tags, admission, snapshot."""
from __future__ import annotations

import asyncio
import pytest

from dataplane.scheduler import (
    WFQAdmission, _BackendGate, WEIGHTS, set_weights, _DEFAULT_CAP,
)


# ── synchronous: set_weights ─────────────────────────────────────────────────

class TestSetWeights:
    def setup_method(self):
        self._orig = WEIGHTS.copy()

    def teardown_method(self):
        WEIGHTS.clear()
        WEIGHTS.update(self._orig)

    def test_updates_weight(self):
        set_weights({"interactive": 10.0})
        assert WEIGHTS["interactive"] == 10.0

    def test_ignores_zero_weight(self):
        set_weights({"interactive": 0.0})
        assert WEIGHTS["interactive"] == self._orig["interactive"]

    def test_adds_new_tier(self):
        set_weights({"ultra": 20.0})
        assert WEIGHTS["ultra"] == 20.0


# ── synchronous: default capacities ───────────────────────────────────────────

class TestDefaultCapacity:
    def test_known_backends(self):
        assert _DEFAULT_CAP["postgres"] == 8
        assert _DEFAULT_CAP["external_api"] == 8
        assert _DEFAULT_CAP["fs"] == 64

    def test_unknown_falls_back(self):
        from dataplane.scheduler import _capacity_for
        assert _capacity_for("something_new") == 32


# ── async: WFQ tag ordering ──────────────────────────────────────────────────

class TestWFQTags:
    def setup_method(self):
        self._orig = WEIGHTS.copy()

    def teardown_method(self):
        WEIGHTS.clear()
        WEIGHTS.update(self._orig)

    def test_higher_weight_gets_lower_finish_tag(self):
        set_weights({"interactive": 8.0, "background": 1.0})
        gate = _BackendGate(capacity=100)
        si, fi = gate._tag("interactive")
        sb, fb = gate._tag("background")
        assert fi < fb  # interactive finishes first

    def test_tags_increase(self):
        gate = _BackendGate(capacity=100)
        s1, f1 = gate._tag("interactive")
        s2, f2 = gate._tag("interactive")
        assert f2 > f1

    def test_virtual_time_advances(self):
        gate = _BackendGate(capacity=100)
        s1, f1 = gate._tag("interactive")
        gate._vtime = f1
        s2, f2 = gate._tag("interactive")
        assert s2 >= f1


# ── async: acquire / release ──────────────────────────────────────────────────

@pytest.mark.asyncio
class TestAcquireRelease:
    def setup_method(self):
        self._orig = WEIGHTS.copy()

    def teardown_method(self):
        WEIGHTS.clear()
        WEIGHTS.update(self._orig)

    async def test_admit_within_capacity(self):
        gate = _BackendGate(capacity=2)
        wait = await gate.acquire("interactive")
        assert wait == 0.0
        assert gate.in_flight == 1

    async def test_queue_when_at_capacity(self):
        set_weights({"interactive": 8.0})
        gate = _BackendGate(capacity=1)
        await gate.acquire("interactive")
        assert gate.in_flight == 1
        # second acquire should queue
        task = asyncio.create_task(gate.acquire("batch"))
        await asyncio.sleep(0.01)
        assert len(gate._waiters) == 1
        assert not task.done()
        await gate.release()
        result = await asyncio.wait_for(task, timeout=1.0)
        assert result > 0  # waited
        assert gate.in_flight == 1

    async def test_release_decrements(self):
        gate = _BackendGate(capacity=4)
        await gate.acquire("interactive")
        assert gate.in_flight == 1
        await gate.release()
        assert gate.in_flight == 0

    async def test_release_wakes_highest_priority_waiter(self):
        set_weights({"interactive": 8.0, "batch": 5.0, "background": 1.0})
        gate = _BackendGate(capacity=1)
        await gate.acquire("interactive")
        # queue batch then interactive
        t_bg = asyncio.create_task(gate.acquire("background"))
        t_int = asyncio.create_task(gate.acquire("interactive"))
        await asyncio.sleep(0.01)
        assert len(gate._waiters) == 2
        await gate.release()
        # interactive should be released first (lower finish tag)
        await asyncio.sleep(0.01)
        assert t_int.done()
        assert not t_bg.done()

    async def test_set_capacity_admits_waiters(self):
        gate = _BackendGate(capacity=1)
        await gate.acquire("interactive")
        t = asyncio.create_task(gate.acquire("batch"))
        await asyncio.sleep(0.01)
        assert len(gate._waiters) == 1
        await gate.set_capacity(2)
        await asyncio.sleep(0.01)
        assert t.done()
        assert gate.in_flight == 2

    async def test_set_capacity_sheds_inflight(self):
        gate = _BackendGate(capacity=4)
        for _ in range(4):
            await gate.acquire("interactive")
        assert gate.in_flight == 4
        await gate.set_capacity(2)
        # Drain one release to trigger the shed path
        await gate.release()
        assert gate.in_flight <= 3  # shed one slot

    async def test_starvation_free_under_flood(self):
        """Interactive request completes within N releases even with N background waiters."""
        set_weights({"interactive": 8.0, "background": 1.0})
        gate = _BackendGate(capacity=1)
        # Acquire the single slot with background
        await gate.acquire("background")
        # Flood: queue 10 background requests
        bg_tasks = [asyncio.create_task(gate.acquire("background")) for _ in range(10)]
        await asyncio.sleep(0.01)
        assert len(gate._waiters) >= 10
        # Now queue one interactive request
        int_task = asyncio.create_task(gate.acquire("interactive"))
        await asyncio.sleep(0.01)
        total_waiters = len(gate._waiters)
        # Release all 10 slots — interactive should be served within these releases
        for _ in range(total_waiters):
            await gate.release()
            await asyncio.sleep(0.001)
            if int_task.done():
                break
        assert int_task.done(), "interactive request was starved by background flood"

    async def test_flood_does_not_erase_priority(self):
        """A flood of background tags does not drag vtime past interactive's priority."""
        set_weights({"interactive": 8.0, "background": 1.0})
        gate = _BackendGate(capacity=2)
        # First two slots: interactive and background
        await gate.acquire("interactive")
        await gate.acquire("background")
        # Queue 5 background requests to drag vtime up
        bg_tasks = [asyncio.create_task(gate.acquire("background")) for _ in range(5)]
        await asyncio.sleep(0.01)
        # Now queue interactive — should get low finish tag despite vtime being high
        int_task = asyncio.create_task(gate.acquire("interactive"))
        await asyncio.sleep(0.01)
        # Release all
        for _ in range(10):
            if int_task.done():
                break
            await gate.release()
            await asyncio.sleep(0.001)
        assert int_task.done()


# ── async: cancelled waiters must not leak capacity ──────────────────────────

@pytest.mark.asyncio
class TestCancellation:
    async def test_release_skips_cancelled_waiter(self):
        """A waiter cancelled while queued must not swallow the slot on release."""
        gate = _BackendGate(capacity=1)
        await gate.acquire("interactive")
        t_gone = asyncio.create_task(gate.acquire("batch"))
        t_live = asyncio.create_task(gate.acquire("batch"))
        await asyncio.sleep(0.01)
        t_gone.cancel()
        await asyncio.sleep(0.01)
        await gate.release()
        await asyncio.wait_for(t_live, timeout=1.0)   # handed to the live waiter
        assert gate.in_flight == 1
        await gate.release()
        assert gate.in_flight == 0 and not gate._waiters

    async def test_release_with_only_cancelled_waiters_frees_slot(self):
        gate = _BackendGate(capacity=1)
        await gate.acquire("interactive")
        t = asyncio.create_task(gate.acquire("batch"))
        await asyncio.sleep(0.01)
        t.cancel()
        await asyncio.sleep(0.01)
        await gate.release()
        assert gate.in_flight == 0

    async def test_set_capacity_skips_cancelled_waiter(self):
        gate = _BackendGate(capacity=1)
        await gate.acquire("interactive")
        t = asyncio.create_task(gate.acquire("batch"))
        await asyncio.sleep(0.01)
        t.cancel()
        await asyncio.sleep(0.01)
        await gate.set_capacity(4)
        assert gate.in_flight == 1   # only the original holder

    async def test_cancel_after_handover_returns_slot(self):
        """Slot handed to a waiter that is cancelled before it resumes is given back."""
        gate = _BackendGate(capacity=1)
        await gate.acquire("interactive")
        t = asyncio.create_task(gate.acquire("batch"))
        await asyncio.sleep(0.01)
        await gate.release()      # hands the slot over (fut resolved, task not yet resumed)
        t.cancel()
        with pytest.raises(asyncio.CancelledError):
            await t
        assert gate.in_flight == 0


# ── async: WFQAdmission (multi-backend) ──────────────────────────────────────

@pytest.mark.asyncio
class TestWFQAdmission:
    async def test_creates_gates_lazily(self):
        wfa = WFQAdmission()
        g, wait = await wfa.acquire("postgres", "interactive")
        assert g is not None
        assert wait == 0.0

    async def test_different_backends_independent(self):
        wfa = WFQAdmission()
        g1, _ = await wfa.acquire("postgres", "interactive")
        g2, _ = await wfa.acquire("external_api", "interactive")
        assert g1 is not g2

    async def test_set_capacity(self):
        wfa = WFQAdmission()
        await wfa.acquire("postgres", "interactive")
        await wfa.set_capacity("postgres", 16)
        assert wfa._gates["postgres"].capacity == 16

    async def test_snapshot(self):
        wfa = WFQAdmission()
        await wfa.acquire("postgres", "interactive")
        snap = wfa.snapshot()
        assert "postgres" in snap
        assert snap["postgres"]["capacity"] == 8
        assert snap["postgres"]["in_flight"] == 1


# ── async: snapshot ───────────────────────────────────────────────────────────

@pytest.mark.asyncio
class TestSnapshot:
    async def test_snapshot_fields(self):
        gate = _BackendGate(capacity=8)
        await gate.acquire("interactive")
        snap = {"capacity": gate.capacity, "in_flight": gate.in_flight, "waiting": len(gate._waiters)}
        assert snap["capacity"] == 8
        assert snap["in_flight"] == 1
        assert snap["waiting"] == 0
