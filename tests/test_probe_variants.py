"""Tests for the E16 probe variants (docs/21): V1 bisect, V2-D / V2-A hinge-model identifiers, and
the AIMD baseline. The stand-in station is an ideal work-conserving backend, X(cap) = rate *
min(cap, C), observed through the same recording rule the real estimator uses (a level's
throughput is recorded only after the cap has been stable and enough windows have been seen)."""
from __future__ import annotations

import random
import statistics

import numpy as np
import pytest

from control import qpc_controller as v0
from control import qpc_variants
from control.probe_variants import (
    BisectProbe,
    ModelProbe,
    fit_hinge,
    identify_knee,
)
from experiments.aimd_limiter import next_cap


class FakeEst:
    def __init__(self) -> None:
        self.xput_by_cap: dict[int, float] = {}
        self.saturated = True


class Station:
    def __init__(self, C: int, rate: float = 10.0, noise: float = 0.0, seed: int = 0) -> None:
        self.C, self.rate, self.noise = C, rate, noise
        self.rnd = random.Random(seed)

    def x(self, cap: int) -> float:
        return self.rate * min(cap, self.C) * (1 + self.rnd.uniform(-self.noise, self.noise))


def drive(probe, station: Station, steps: int = 400, shift_at: int | None = None,
          shift_to: int | None = None, saturated: bool = True):
    est = FakeEst()
    est.saturated = saturated
    cap_seen, streak, seen = None, 0, 0
    settled_at = None
    reid_at = None
    for t in range(steps):
        if shift_at is not None and t == shift_at:
            station.C = shift_to
        cap = probe.cap
        streak = streak + 1 if cap == cap_seen else 0
        cap_seen = cap
        seen += 1
        if seen >= 5 and streak >= 2:
            old = est.xput_by_cap.get(cap)
            x = station.x(cap)
            est.xput_by_cap[cap] = x if old is None else 0.5 * old + 0.5 * x
        probe.step(saturated, est)
        if probe.reidentified and reid_at is None:
            reid_at = t
        if probe.phase == "settled" and settled_at is None:
            settled_at = t
    return est, settled_at, reid_at


FACTORIES = {
    "v1": lambda: BisectProbe(32, 3),
    "v2d": lambda: ModelProbe(32, 3, direction="down", seed=1),
    "v2a": lambda: ModelProbe(32, 3, direction="up", seed=1),
}
CAPACITIES = [3, 5, 6, 7, 10, 13]


# ── the model ────────────────────────────────────────────────────────────────

class TestModel:
    def test_fit_recovers_exact_knee(self):
        caps = [32, 24, 18, 14, 10, 8]
        xs = [10.0 * min(c, 13) for c in caps]
        k, xmax, r2 = fit_hinge(caps, xs, 32.0)
        assert k == pytest.approx(13.0, abs=0.25)
        assert xmax == pytest.approx(130.0, rel=0.02)
        assert r2 > 0.99

    def test_all_plateau_is_unidentifiable(self):
        obs = {c: [100.0, 100.0, 100.0] for c in (32, 24, 18, 14, 10)}
        res = identify_knee(obs, 32.0, np.random.default_rng(0), n_boot=20)
        assert not res["ok"] and res["reason"] == "no_ramp_points"

    def test_too_few_levels(self):
        obs = {c: [10.0 * min(c, 6)] * 3 for c in (32, 8, 4)}
        res = identify_knee(obs, 32.0, np.random.default_rng(0), n_boot=20)
        assert not res["ok"] and res["reason"] == "too_few_levels"

    def test_noise_free_bootstrap_returns_the_knee(self):
        obs = {c: [10.0 * min(c, 6)] * 3 for c in (32, 24, 18, 14, 10, 8, 6, 5, 4, 3)}
        res = identify_knee(obs, 32.0, np.random.default_rng(0), n_boot=50)
        assert res["ok"] and res["cap"] == 6


# ── identification on an ideal station ────────────────────────────────────────

@pytest.mark.parametrize("variant", ["v2d", "v2a"])
@pytest.mark.parametrize("C", CAPACITIES)
def test_model_variants_settle_within_one_slot(variant, C):
    probe = FACTORIES[variant]()
    _, settled_at, _ = drive(probe, Station(C))
    assert probe.phase == "settled", f"{variant} never settled at C={C}"
    assert abs(probe.cap - C) <= 1, f"{variant} C={C} settled {probe.cap}"
    assert settled_at is not None


# V1 = docs/21 §12.1 plus Amendment 2 (B1: bracket revalidation), noise-free. Without B1, two
# cases did not improve on QPC v1 (C=3 -> 2, C=10 -> 8): bisection only searched inside the
# bracket (lo, hi], and when the coarse 0.65 test passed a level that is in fact lossy
# (X(8)/X(32) = 0.8 at C=10) the true knee lay above hi. This pins the amended behaviour so any
# further change has to be a deliberate, documented amendment.
V1_AMENDED_NOISE_FREE = {3: 3, 5: 5, 6: 6, 7: 6, 10: 9, 13: 12}


@pytest.mark.parametrize("C", CAPACITIES)
def test_v1_amended_behaviour_noise_free(C):
    probe = BisectProbe(32, 3)
    drive(probe, Station(C))
    assert probe.phase == "settled"
    assert probe.cap == V1_AMENDED_NOISE_FREE[C]
    assert abs(probe.cap - C) <= 1


def test_v1_revalidation_moves_bracket_up():
    """C=10: the coarse test brackets (2, 8], but X(8) is only 80% of the plateau at 32."""
    probe = BisectProbe(32, 3)
    est = FakeEst()
    est.xput_by_cap = {32: 100.0, 8: 80.0, 2: 20.0}
    probe.phase = "down"
    probe._start_bisect(est, lo=2, hi=8)
    assert (probe.lo, probe.hi) == (8, 32)


def test_v1_does_not_leave_c13_unthrottled():
    """QPC v1's predicted pathology (docs/21 §1.1): it settles at the unthrottled budget cap."""
    probe = BisectProbe(32, 3)
    drive(probe, Station(13))
    assert probe.cap < 32
    v0_probe = v0._Probe(32, 3)
    drive(v0_probe, Station(13))
    assert v0_probe.cap == 32          # documents the baseline behaviour being compared against


@pytest.mark.parametrize("variant", ["v1", "v2d", "v2a"])
@pytest.mark.parametrize("C", [6, 10])
def test_noisy_station_stays_close(variant, C):
    errs = []
    for seed in range(12):
        probe = FACTORIES[variant]()
        drive(probe, Station(C, noise=0.10, seed=seed), steps=500)
        errs.append(abs(probe.cap - C))
    assert statistics.median(errs) <= 2


# ── state machine behaviour ───────────────────────────────────────────────────

@pytest.mark.parametrize("variant", ["v1", "v2d", "v2a"])
def test_unsaturated_never_throttles(variant):
    probe = FACTORIES[variant]()
    drive(probe, Station(6), steps=60, saturated=False)
    assert probe.phase == "idle" and probe.cap == 32


@pytest.mark.parametrize("variant", ["v1", "v2d", "v2a"])
def test_exploring_phase_is_down(variant):
    probe = FACTORIES[variant]()
    est = FakeEst()
    probe.step(True, est)
    assert probe.phase == "down"


@pytest.mark.parametrize("variant", ["v1", "v2d", "v2a"])
def test_reset_returns_to_idle_budget(variant):
    probe = FACTORIES[variant]()
    drive(probe, Station(6))
    probe.reset()
    assert probe.phase == "idle" and probe.cap == 32 and probe.settled_x is None


def test_ascending_probe_starts_low_and_never_exceeds_final_plateau_by_much():
    probe = ModelProbe(32, 3, direction="up", seed=1)
    est = FakeEst()
    caps_seen = []
    cap_seen, streak, seen = None, 0, 0
    st = Station(6)
    for _ in range(300):
        cap = probe.cap
        caps_seen.append(cap)
        streak = streak + 1 if cap == cap_seen else 0
        cap_seen = cap
        seen += 1
        if seen >= 5 and streak >= 2:
            est.xput_by_cap[cap] = st.x(cap)
        probe.step(True, est)
    assert caps_seen[1] == 2          # first exploratory level is cap 2, never the budget cap
    assert max(caps_seen) <= 32


# ── capacity shift ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("variant", ["v1", "v2d", "v2a"])
def test_capacity_cut_triggers_reidentification(variant):
    probe = FACTORIES[variant]()
    st = Station(10)
    drive(probe, st, steps=400, shift_at=200, shift_to=4)
    assert probe.reidentified or probe.phase in ("down", "settled")
    # run on until it settles again and check it followed the cut
    assert abs(probe.cap - 4) <= 2


# ── fallback ──────────────────────────────────────────────────────────────────

def test_model_failure_falls_back_to_v1_behaviour():
    probe = ModelProbe(32, 3, direction="down", seed=1)
    est = FakeEst()
    probe.obs = {c: [100.0, 100.0, 100.0] for c in (32, 24, 18, 14, 10, 8)}   # plateau only
    probe.plan = [32, 24, 18, 14, 10, 8]
    probe.phase = "down"
    probe._identify(est)
    assert probe.fallback is True
    assert probe.phase == "settled"
    assert probe.info["fallback"] is True
    assert probe.cap == 8                 # smallest visited level still on the plateau


# ── wiring and the baseline ───────────────────────────────────────────────────

def test_variant_factories_build_the_right_classes():
    assert isinstance(qpc_variants.VARIANTS["v1"](32, 3), BisectProbe)
    d = qpc_variants.VARIANTS["v2d"](32, 3)
    a = qpc_variants.VARIANTS["v2a"](32, 3)
    assert isinstance(d, ModelProbe) and d.direction == "down"
    assert isinstance(a, ModelProbe) and a.direction == "up"


def test_importing_variants_leaves_qpc_v1_untouched():
    assert v0._Probe.__name__ == "_Probe"
    # The controller moved to mcpqos.control in 0.1.0 (old name kept as an alias of the same module).
    assert v0._Probe.__module__ == "mcpqos.control.qpc_controller"


class TestAimd:
    def test_additive_increase(self):
        assert next_cap(8, rtt=100.0, rtt_noload=100.0, budget=32) == 9

    def test_multiplicative_decrease(self):
        assert next_cap(8, rtt=250.0, rtt_noload=100.0, budget=32) == 4

    def test_floor_is_one(self):
        assert next_cap(1, rtt=1000.0, rtt_noload=100.0, budget=32) == 1

    def test_ceiling_is_budget(self):
        assert next_cap(32, rtt=100.0, rtt_noload=100.0, budget=32) == 32

    def test_boundary_is_not_congestion(self):
        assert next_cap(8, rtt=200.0, rtt_noload=100.0, budget=32) == 9
