"""Tests for the reserved interactive lane (E16, docs/21 §12.4).

Two groups: (1) with the lane OFF (the default) the data plane is unchanged — gates are the plain
_BackendGate and acquire() hands back the gate itself; (2) with the lane ON the reservation is
strict, never exceeds the total cap, and never starves the other tiers.
"""
from __future__ import annotations

import asyncio

import pytest

from dataplane.scheduler import (
    WEIGHTS,
    WFQAdmission,
    _BackendGate,
    _LaneBackendGate,
    _LaneSlot,
    lane_fraction,
    set_weights,
)


@pytest.fixture(autouse=True)
def _restore_weights():
    orig = WEIGHTS.copy()
    yield
    WEIGHTS.clear()
    WEIGHTS.update(orig)


async def _settle() -> None:
    await asyncio.sleep(0.01)


# ── lane OFF: nothing changes ─────────────────────────────────────────────────

class TestLaneOff:
    def test_default_fraction_is_zero(self, monkeypatch):
        monkeypatch.delenv("QOS_LANE_FRACTION", raising=False)
        assert lane_fraction() == 0.0

    @pytest.mark.parametrize("raw", ["0", "0.0", "-1", "abc", ""])
    def test_off_values(self, monkeypatch, raw):
        monkeypatch.setenv("QOS_LANE_FRACTION", raw)
        assert lane_fraction() == 0.0

    @pytest.mark.asyncio
    async def test_default_gate_is_plain_backend_gate(self, monkeypatch):
        monkeypatch.delenv("QOS_LANE_FRACTION", raising=False)
        sched = WFQAdmission()
        gate, wait = await sched.acquire("external_api", "batch")
        assert type(gate) is _BackendGate          # exact type, not a subclass
        assert wait == 0.0
        assert sched._gates["external_api"] is gate  # the gate itself, not a wrapper token
        await gate.release()

    @pytest.mark.asyncio
    async def test_default_admission_order_golden(self, monkeypatch):
        """Golden order on the unchanged path: interactive, then batch, then background."""
        monkeypatch.delenv("QOS_LANE_FRACTION", raising=False)
        set_weights({"interactive": 8.0, "batch": 5.0, "background": 1.0})
        sched = WFQAdmission()
        await sched.set_capacity("external_api", 1)
        holder, _ = await sched.acquire("external_api", "batch")
        order: list[str] = []

        async def go(tier: str):
            gate, _ = await sched.acquire("external_api", tier)
            order.append(tier)
            await gate.release()

        tasks = [asyncio.create_task(go(t)) for t in ("background", "batch", "interactive")]
        await _settle()
        await holder.release()
        await asyncio.wait_for(asyncio.gather(*tasks), timeout=2.0)
        assert order == ["interactive", "batch", "background"]


# ── lane ON: reservation arithmetic ───────────────────────────────────────────

class TestReserved:
    @pytest.mark.parametrize("cap,frac,expected", [
        (1, 0.25, 0), (2, 0.25, 1), (3, 0.25, 1), (4, 0.25, 1), (8, 0.25, 2),
        (13, 0.25, 3), (32, 0.25, 8), (2, 0.9, 1), (4, 0.9, 3),
    ])
    def test_reserved_slots(self, cap, frac, expected):
        assert _LaneBackendGate(cap, frac)._reserved() == expected


# ── lane ON: admission behaviour ──────────────────────────────────────────────

@pytest.mark.asyncio
class TestLaneAdmission:
    async def test_non_interactive_capped_below_total(self):
        gate = _LaneBackendGate(4, 0.25)            # r = 1, so batch/background max = 3
        for _ in range(3):
            assert await gate.acquire("batch") == 0.0
        t = asyncio.create_task(gate.acquire("batch"))
        await _settle()
        assert not t.done()                         # 4th batch waits although a slot is free
        assert gate.in_flight == 3 and gate.ni_in_flight == 3
        t.cancel()
        with pytest.raises(asyncio.CancelledError):
            await t

    async def test_interactive_uses_reserved_slot_immediately(self):
        gate = _LaneBackendGate(4, 0.25)
        for _ in range(3):
            await gate.acquire("batch")
        assert await gate.acquire("interactive") == 0.0
        assert gate.in_flight == 4 and gate.ni_in_flight == 3

    async def test_total_never_exceeds_capacity(self):
        gate = _LaneBackendGate(3, 0.34)            # r = 1
        await gate.acquire("batch")
        await gate.acquire("batch")
        await gate.acquire("interactive")
        t = asyncio.create_task(gate.acquire("interactive"))
        await _settle()
        assert gate.in_flight == 3 and not t.done()
        t.cancel()
        with pytest.raises(asyncio.CancelledError):
            await t

    async def test_ineligible_waiter_does_not_block_interactive(self):
        set_weights({"interactive": 8.0, "batch": 5.0, "background": 1.0})
        gate = _LaneBackendGate(2, 0.5)             # r = 1, so non-interactive max = 1
        await gate.acquire("batch")                 # uses the only non-interactive slot
        await gate.acquire("interactive")           # in_flight == 2 (full)
        t_batch = asyncio.create_task(gate.acquire("batch"))
        t_int = asyncio.create_task(gate.acquire("interactive"))
        await _settle()
        slot_int = _LaneSlot(gate, "interactive")
        await slot_int.release()                    # frees one slot; interactive waiter is eligible
        await _settle()
        assert t_int.done() and not t_batch.done()
        t_batch.cancel()
        with pytest.raises(asyncio.CancelledError):
            await t_batch

    async def test_release_hands_slot_to_waiting_batch_when_eligible(self):
        gate = _LaneBackendGate(2, 0.5)
        await gate.acquire("batch")
        t = asyncio.create_task(gate.acquire("batch"))
        await _settle()
        assert not t.done()
        await _LaneSlot(gate, "batch").release()
        await asyncio.wait_for(t, timeout=1.0)
        assert gate.ni_in_flight == 1 and gate.in_flight == 1

    async def test_no_starvation_at_capacity_one(self):
        gate = _LaneBackendGate(1, 0.25)            # r = 0 at cap 1
        assert await gate.acquire("batch") == 0.0
        assert gate.in_flight == 1

    async def test_slot_release_is_idempotent(self):
        gate = _LaneBackendGate(4, 0.25)
        await gate.acquire("batch")
        slot = _LaneSlot(gate, "batch")
        await slot.release()
        await slot.release()
        assert gate.in_flight == 0 and gate.ni_in_flight == 0

    async def test_plain_release_is_rejected(self):
        gate = _LaneBackendGate(4, 0.25)
        with pytest.raises(RuntimeError):
            await gate.release()

    async def test_shrink_drains_without_admitting(self):
        gate = _LaneBackendGate(4, 0.25)
        for _ in range(3):
            await gate.acquire("batch")
        await gate.acquire("interactive")
        await gate.set_capacity(2)
        t = asyncio.create_task(gate.acquire("interactive"))
        await _settle()
        assert gate.in_flight == 4 and not t.done()     # over capacity: nothing admitted
        for _ in range(3):
            await _LaneSlot(gate, "batch").release()
        await asyncio.wait_for(t, timeout=1.0)          # drained below the new cap
        assert gate.in_flight <= 2

    async def test_set_capacity_up_admits_waiters(self):
        gate = _LaneBackendGate(2, 0.5)
        await gate.acquire("batch")
        t = asyncio.create_task(gate.acquire("batch"))
        await _settle()
        assert not t.done()
        await gate.set_capacity(4)                      # r = 2, non-interactive max = 2
        await asyncio.wait_for(t, timeout=1.0)
        assert gate.ni_in_flight == 2

    async def test_cancel_while_queued_holds_nothing(self):
        gate = _LaneBackendGate(2, 0.5)
        await gate.acquire("batch")
        t = asyncio.create_task(gate.acquire("batch"))
        await _settle()
        t.cancel()
        with pytest.raises(asyncio.CancelledError):
            await t
        await _LaneSlot(gate, "batch").release()
        assert gate.in_flight == 0 and gate.ni_in_flight == 0

    async def test_cancel_after_handover_returns_slot(self):
        gate = _LaneBackendGate(2, 0.5)
        await gate.acquire("batch")
        t = asyncio.create_task(gate.acquire("batch"))
        await _settle()
        await _LaneSlot(gate, "batch").release()        # hands the slot to the waiter
        t.cancel()
        try:
            await t
        except asyncio.CancelledError:
            pass
        await _settle()
        assert gate.in_flight in (0, 1)                 # slot is either used or given back
        if t.cancelled():
            assert gate.in_flight == 0 and gate.ni_in_flight == 0


@pytest.mark.asyncio
class TestWFQAdmissionWithLane:
    async def test_lane_on_returns_slot_token(self, monkeypatch):
        monkeypatch.setenv("QOS_LANE_FRACTION", "0.25")
        sched = WFQAdmission()
        await sched.set_capacity("external_api", 4)
        slot, wait = await sched.acquire("external_api", "batch")
        assert isinstance(slot, _LaneSlot) and wait == 0.0
        snap = sched.snapshot()["external_api"]
        assert snap["capacity"] == 4 and snap["in_flight"] == 1
        await slot.release()
        assert sched.snapshot()["external_api"]["in_flight"] == 0
