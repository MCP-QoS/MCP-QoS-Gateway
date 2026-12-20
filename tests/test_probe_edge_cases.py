"""Edge cases and properties for the E16 probes and the reserved lane (pre-pilot validation).

These are development checks on an idealised station and a randomised gate, not E16 evidence. They
exist to show that the probes terminate, stay inside the budget, and behave sensibly on curves that
do not look like the textbook knee.
"""
from __future__ import annotations

import asyncio
import random

import pytest
from test_probe_variants import FACTORIES, FakeEst, Station, drive

from control.probe_variants import BisectProbe, ModelProbe
from dataplane.scheduler import _LaneBackendGate, _LaneSlot

BUDGET = 32
STEPS = 1200


def _trace(probe, station, steps=STEPS):
    """Drive a probe on a station and return (per-step caps, settled?)."""
    est = FakeEst()
    cap_seen, streak, seen = None, 0, 0
    caps = []
    for _ in range(steps):
        cap = probe.cap
        caps.append(cap)
        streak = streak + 1 if cap == cap_seen else 0
        cap_seen = cap
        seen += 1
        if seen >= 5 and streak >= 2:
            x = station.x(cap)
            old = est.xput_by_cap.get(cap)
            est.xput_by_cap[cap] = x if old is None else 0.5 * old + 0.5 * x
        probe.step(True, est)
    return caps, probe.phase == "settled"


# ── termination and budget ────────────────────────────────────────────────────

@pytest.mark.parametrize("variant", ["v1", "v2d", "v2a"])
def test_random_curves_stay_in_budget_and_settle(variant):
    rnd = random.Random(2026)
    unsettled = []
    for k in range(60):
        C = rnd.randint(1, 40)                      # includes capacities above the budget cap
        noise = rnd.choice([0.0, 0.05, 0.10, 0.20])
        probe = FACTORIES[variant]()
        caps, settled = _trace(probe, Station(C, noise=noise, seed=k))
        assert all(1 <= c <= BUDGET for c in caps), f"{variant} C={C} left [1,{BUDGET}]"
        if not settled:
            unsettled.append((C, noise))
    assert not unsettled, f"{variant} never settled for {unsettled}"


@pytest.mark.parametrize("variant,expected", [("v1", 1), ("v2d", 1), ("v2a", 2)])
def test_flat_curve_means_serialised_backend(variant, expected):
    """X independent of the cap is a backend with C = 1. The descending probes reach cap 1; the
    ascending probe starts at cap 2 (docs/21 section 12.3) and so cannot test cap 1, a floor of 2
    that is irrelevant to the E16 capacities (all >= 3) but is a real limit of V2-A."""
    probe = FACTORIES[variant]()
    caps, settled = _trace(probe, Station(1))
    assert settled and probe.cap == expected


@pytest.mark.parametrize("variant", ["v1", "v2d", "v2a"])
def test_capacity_above_budget_never_exceeds_budget(variant):
    """True C = 40 > budget 32: throughput keeps rising to the cap, so no knee can be found."""
    probe = FACTORIES[variant]()
    caps, settled = _trace(probe, Station(40))
    assert settled and 1 <= probe.cap <= BUDGET
    assert max(caps) <= BUDGET


def test_revalidation_terminates_on_a_pathological_table():
    """Every level fails the 0.85 test against the levels above it: the bracket climbs to the top."""
    probe = BisectProbe(BUDGET, 3)
    est = FakeEst()
    est.xput_by_cap = {32: 100.0, 24: 50.0, 8: 10.0}
    probe.phase = "down"
    probe._start_bisect(est, lo=4, hi=8)
    assert probe.hi <= BUDGET and probe.lo < probe.hi
    assert (probe.lo, probe.hi) == (24, 32)


def test_revalidation_never_leaves_recorded_levels():
    rnd = random.Random(7)
    for _ in range(200):
        caps = sorted(rnd.sample(range(1, 33), rnd.randint(3, 8)), reverse=True)
        xs = {c: rnd.uniform(5, 100) for c in caps}
        lo, hi = caps[-1], caps[-2]
        probe = BisectProbe(BUDGET, 3)
        est = FakeEst()
        est.xput_by_cap = dict(xs)
        probe.phase = "down"
        probe._start_bisect(est, lo=lo, hi=hi)
        assert probe.lo in xs or probe.lo == lo
        assert probe.hi in xs
        assert probe.lo < probe.hi or probe.phase == "settled"


# ── observation budget (documented, not equalised) ────────────────────────────

def test_probing_effort_is_recorded_per_variant():
    """The variants intentionally use different search budgets; this pins the ideal-station cost
    so the difference is a documented property and not a surprise in the E16 results."""
    steps = {}
    for variant in ("v1", "v2d", "v2a"):
        row = {}
        for C in (3, 6, 13):
            probe = FACTORIES[variant]()
            _, settled_at, _ = drive(probe, Station(C))
            row[C] = settled_at
        steps[variant] = row
    for variant, row in steps.items():
        assert all(v is not None and v < 100 for v in row.values()), (variant, row)
    # V2-D never settles faster than coarse-then-bisect, and is slower where the knee is small
    assert all(steps["v2d"][c] >= steps["v1"][c] for c in (3, 6, 13))
    assert steps["v2d"][3] > steps["v1"][3] and steps["v2d"][6] > steps["v1"][6]


# ── change detection is separate from identification ─────────────────────────

@pytest.mark.parametrize("variant", ["v1", "v2d", "v2a"])
def test_capacity_growth_is_not_detected(variant):
    """4 -> 10: X at a binding settled cap is unchanged, so no re-probe fires (documented limit)."""
    probe = FACTORIES[variant]()
    _, _, reid = drive(probe, Station(4), steps=500, shift_at=250, shift_to=10)
    assert reid is None
    assert abs(probe.cap - 4) <= 1


@pytest.mark.parametrize("variant", ["v1", "v2d", "v2a"])
def test_capacity_cut_is_detected(variant):
    probe = FACTORIES[variant]()
    _, _, reid = drive(probe, Station(10), steps=500, shift_at=250, shift_to=4)
    assert reid is not None and reid >= 250


def test_growth_detection_depends_on_overshoot_not_on_better_identification():
    """The detector watches X at the settled cap. QPC v1 settles at 8 for C = 4 (it over-admits),
    so when capacity grows to 10 its X(8) jumps and the shift IS detected; an accurate identifier
    settled at 4 sees no change. A growth-recovery gap between variants in Stage 3 therefore says
    nothing about identification quality (docs/21 Amendment 3 reporting rule)."""
    from control import qpc_controller as v0
    probe = v0._Probe(BUDGET, 3)
    drive(probe, Station(4), steps=250)
    assert probe.cap > 4                                   # QPC v1 over-admits at C = 4
    _, _, reid = drive(v0._Probe(BUDGET, 3), Station(4), steps=500, shift_at=250, shift_to=10)
    assert reid is not None and reid >= 250


# ── lane: randomised invariants ───────────────────────────────────────────────

class _CheckedLaneGate(_LaneBackendGate):
    """Asserts the admission rule at the exact moment a slot is taken."""

    def _take(self, tier, start):
        assert self.in_flight < self.capacity, "admitted over capacity"
        assert tier == "interactive" or self.ni_in_flight < self.capacity - self._reserved(), \
            "non-interactive admitted into the reserved lane"
        super()._take(tier, start)


@pytest.mark.asyncio
@pytest.mark.parametrize("seed", range(8))
async def test_lane_random_operations_keep_invariants(seed):
    rnd = random.Random(seed)
    gate = _CheckedLaneGate(rnd.randint(1, 6), 0.25)
    tiers = ["interactive", "batch", "background", "other"]       # unknown tiers count as non-interactive
    done = 0

    async def worker():
        nonlocal done
        tier = rnd.choice(tiers)
        await gate.acquire(tier)
        await asyncio.sleep(rnd.random() * 0.004)
        await _LaneSlot(gate, tier).release()
        done += 1

    async def resizer():
        for _ in range(20):
            await asyncio.sleep(rnd.random() * 0.004)
            await gate.set_capacity(rnd.randint(1, 8))

    tasks = [asyncio.create_task(worker()) for _ in range(60)] + [asyncio.create_task(resizer())]
    await asyncio.sleep(0.15)
    await gate.set_capacity(8)                                   # make sure everything can drain
    await asyncio.wait_for(asyncio.gather(*tasks), timeout=5.0)
    assert done == 60
    assert gate.in_flight == 0 and gate.ni_in_flight == 0
    assert not [w for w in gate._waiters if not w[2].done()]


def test_modelprobe_rejects_a_bad_direction():
    with pytest.raises(ValueError):
        ModelProbe(BUDGET, 3, direction="sideways")
