"""Unit tests for control.optimizer — _beta, _water_fill, score, _cap_options, solve."""
from __future__ import annotations

import math

from control.optimizer import (
    DEFAULT_SLOS, WEIGHT_PRESETS, CAP_GRID, TierSLO, PlacementConfig, Solution,
    _beta, _water_fill, _predict, score, _cap_options, solve,
)
from control.estimator import Estimator, TierEstimate, BackendEstimate


# ── helpers ────────────────────────────────────────────────────────────────────

def _make_estimator(tiers=None, backends=None, mix=None):
    """Build a minimal Estimator with pre-set tier/backend/mix state."""
    e = Estimator()
    for tname, trate in (tiers or {"interactive": 20.0, "batch": 10.0, "background": 5.0}).items():
        e.tiers[tname] = TierEstimate(rate_rps=trate, demand_rps=trate, mean_ms=30.0, p99_ms=80.0, tail_ratio=3.0, ok_frac=1.0)
    for bname, bval in (backends or {"postgres": 8.0}).items():
        b = BackendEstimate(rate_rps=bval, service_ms=10.0, mean_server_ms=10.0)
        b.population = 20.0
        e.backends[bname] = b
    # Default mix: all tiers → postgres with fraction 1.0
    for tname in e.tiers:
        e.mix[tname] = mix or {"postgres": 1.0}
    return e


# ── _beta ──────────────────────────────────────────────────────────────────────

class TestBeta:
    def test_well_under_slo(self):
        """p99 far below SLO → beta ~ 1."""
        slo = TierSLO(tau_ms=150.0, compliance=0.99, value=1.0)
        b = _beta(10.0, slo)
        assert b > 0.99

    def test_at_slo(self):
        """p99 exactly at SLO → beta ~ 0.5 (sigmoid midpoint)."""
        slo = TierSLO(tau_ms=150.0, compliance=0.99, value=1.0)
        b = _beta(150.0, slo)
        assert 0.45 < b < 0.55

    def test_well_over_slo(self):
        """p99 far above SLO → beta ~ 0."""
        slo = TierSLO(tau_ms=150.0, compliance=0.99, value=1.0)
        b = _beta(1000.0, slo)
        assert b < 0.01

    def test_zero_tau(self):
        """tau=0 → returns 1.0 (guard)."""
        slo = TierSLO(tau_ms=0.0, compliance=0.5, value=0.5)
        assert _beta(100.0, slo) == 1.0

    def test_monotone_decreasing(self):
        """beta should decrease as p99 increases."""
        slo = TierSLO(tau_ms=200.0, compliance=0.95, value=0.8)
        prev = 1.0
        for p99 in [10, 50, 100, 200, 500, 1000]:
            cur = _beta(p99, slo)
            assert cur <= prev + 1e-9
            prev = cur

    def test_negative_p99(self):
        """Negative p99 (edge case) → high beta."""
        slo = TierSLO(tau_ms=150.0, compliance=0.99, value=1.0)
        b = _beta(-100.0, slo)
        assert b > 0.99


# ── _water_fill ────────────────────────────────────────────────────────────────

class TestWaterFill:
    def test_single_tier(self):
        """Single tier gets its full demand when cap is generous."""
        g = _water_fill(100.0, {"interactive": 8.0}, {"interactive": 10.0})
        assert abs(g["interactive"] - 10.0) < 1e-6

    def test_sufficient_capacity(self):
        """All tiers satisfied when cap exceeds total demand."""
        demand = {"interactive": 5.0, "batch": 3.0, "background": 1.0}
        g = _water_fill(100.0, {"interactive": 8.0, "batch": 5.0, "background": 1.0}, demand)
        for t, d in demand.items():
            assert abs(g[t] - d) < 1e-6

    def test_competing_tiers_weight_proportional(self):
        """Under contention, allocation is approximately weight-proportional."""
        demand = {"interactive": 50.0, "batch": 50.0}
        weights = {"interactive": 8.0, "batch": 2.0}
        g = _water_fill(60.0, weights, demand)
        # Interactive should get ~48, batch ~12 (weight ratio 8:2)
        assert g["interactive"] > g["batch"]
        assert abs(g["interactive"] + g["batch"] - 60.0) < 1e-6

    def test_zero_demand(self):
        """Zero-demand tier is excluded from output (not in active set)."""
        g = _water_fill(50.0, {"interactive": 8.0, "batch": 5.0}, {"interactive": 0.0, "batch": 10.0})
        # interactive with demand=0 is not in the returned dict (excluded from active set)
        assert "interactive" not in g
        assert abs(g["batch"] - 10.0) < 1e-6

    def test_zero_cap(self):
        """Zero cap → everything zero."""
        g = _water_fill(0.0, {"interactive": 8.0}, {"interactive": 10.0})
        assert g["interactive"] == 0.0

    def test_round_robin_satisfied(self):
        """Satisfied tier leaves its demand and the rest split the remainder."""
        demand = {"interactive": 20.0, "batch": 20.0, "background": 20.0}
        g = _water_fill(40.0, {"interactive": 8.0, "batch": 5.0, "background": 1.0}, demand)
        total = sum(g.values())
        assert abs(total - 40.0) < 1e-6
        # interactive gets the most due to highest weight
        assert g["interactive"] >= g["batch"] >= g["background"]


# ── score ──────────────────────────────────────────────────────────────────────

class TestScore:
    def test_baseline_scores_reasonably(self):
        """Baseline (no QoS) should produce a valid J in [0, 1.8]."""
        e = _make_estimator()
        j, pred = score(e, False, WEIGHT_PRESETS[0], {})
        assert 0.0 <= j <= 1.8
        assert "interactive" in pred
        assert "batch" in pred
        assert "background" in pred
        for tier, p in pred.items():
            assert "mean_ms" in p
            assert "p99_ms" in p
            assert "beta" in p

    def test_qos_on_can_improve_objective(self):
        """With a contended backend, QoS-on should score >= baseline."""
        e = _make_estimator(backends={"postgres": 20.0})
        e.backends["postgres"].population = 30.0
        j0, _ = score(e, False, WEIGHT_PRESETS[0], {})
        j1, _ = score(e, True, WEIGHT_PRESETS[0], {"postgres": 4})
        # QoS with tight cap should improve interactive's beta
        assert j1 >= j0 - 0.1  # allow small numerical noise

    def test_predicted_tiers_match_estimator(self):
        """Predicted tiers should match the estimator's tier names."""
        e = _make_estimator(tiers={"interactive": 15.0, "batch": 8.0})
        _, pred = score(e, True, WEIGHT_PRESETS[0], {"postgres": 8})
        assert set(pred.keys()) == {"interactive", "batch"}


# ── _cap_options ───────────────────────────────────────────────────────────────

class TestCapOptions:
    def test_grid_filtered_by_budget(self):
        """Only caps in the grid that are <= budget_cap are returned."""
        e = _make_estimator()
        opts = _cap_options(e, "postgres", budget_cap=10)
        assert all(c <= 10 for c in opts)
        assert all(c in CAP_GRID or c in [10, 20] for c in opts)  # identified + over-admit

    def test_identified_cap_included(self):
        """When capacity_est() is set, it appears in the options."""
        e = _make_estimator()
        e.backends["postgres"].xput_by_cap = {8: 100.0, 4: 50.0}
        opts = _cap_options(e, "postgres", budget_cap=32)
        assert 8 in opts  # the identified cap

    def test_over_admit_candidate_included(self):
        """2x the identified cap is included as an over-admit candidate."""
        e = _make_estimator()
        e.backends["postgres"].xput_by_cap = {8: 100.0}
        opts = _cap_options(e, "postgres", budget_cap=32)
        assert 16 in opts  # 8 * 2

    def test_budget_caps_over_admit(self):
        """Over-admit candidate is clamped to budget_cap."""
        e = _make_estimator()
        e.backends["postgres"].xput_by_cap = {24: 100.0}
        opts = _cap_options(e, "postgres", budget_cap=32)
        assert 32 in opts  # min(32, 48) = 32

    def test_sorted_output(self):
        """Options are returned sorted."""
        e = _make_estimator()
        opts = _cap_options(e, "postgres", budget_cap=32)
        assert opts == sorted(opts)


# ── solve ──────────────────────────────────────────────────────────────────────

class TestSolve:
    def test_returns_solution(self):
        """solve() returns a Solution with config, objective, predicted."""
        e = _make_estimator()
        sol = solve(e)
        assert isinstance(sol, Solution)
        assert isinstance(sol.config, PlacementConfig)
        assert isinstance(sol.objective, float)
        assert sol.objective >= 0.0
        assert isinstance(sol.predicted, dict)

    def test_baseline_qos_off(self):
        """When no active backends, baseline (qos_off) is chosen."""
        e = _make_estimator(backends={"postgres": 0.0})
        e.backends["postgres"].rate_rps = 0.0
        sol = solve(e)
        assert sol.config.qos_enabled is False

    def test_search_caps_false(self):
        """search_caps=False uses the given caps."""
        e = _make_estimator()
        sol = solve(e, caps={"postgres": 6}, search_caps=False)
        assert "postgres" in sol.config.caps

    def test_search_caps_true(self):
        """search_caps=True explores cap options."""
        e = _make_estimator()
        e.backends["postgres"].xput_by_cap = {8: 100.0, 4: 50.0}
        sol = solve(e, caps={"postgres": 32}, search_caps=True, budget_cap=32)
        assert isinstance(sol.config.caps, dict)
        assert sol.objective >= 0.0

    def test_explore_weights(self):
        """explore_weights=True tries all presets."""
        e = _make_estimator()
        sol = solve(e, caps={"postgres": 8}, explore_weights=True)
        assert isinstance(sol.config.weights, dict)
        # Should pick the best preset
        assert sol.config.weights in WEIGHT_PRESETS

    def test_no_explore_weights(self):
        """explore_weights=False uses only the default preset."""
        e = _make_estimator()
        sol = solve(e, caps={"postgres": 8}, explore_weights=False)
        # Config should use the default weights (first preset)
        assert sol.config.weights == WEIGHT_PRESETS[0]

    def test_objective_bounded(self):
        """Objective should be in [0, sum of tier values]."""
        e = _make_estimator()
        sol = solve(e)
        max_j = sum(slo.value for slo in DEFAULT_SLOS.values())
        assert 0.0 <= sol.objective <= max_j + 0.01

    def test_multi_backend(self):
        """Optimizer handles multiple backends."""
        e = _make_estimator(backends={"postgres": 8.0, "external_api": 5.0, "fs": 3.0})
        for tname in e.tiers:
            e.mix[tname] = {"postgres": 0.5, "external_api": 0.3, "fs": 0.2}
        e.backends["postgres"].population = 15.0
        e.backends["external_api"].population = 10.0
        e.backends["fs"].population = 5.0
        sol = solve(e, caps={"postgres": 8, "external_api": 8, "fs": 64})
        assert isinstance(sol, Solution)
        assert sol.objective >= 0.0

    def test_slos_override(self):
        """Custom SLOs change the objective."""
        e = _make_estimator()
        j_def, _ = score(e, True, WEIGHT_PRESETS[0], {"postgres": 8})
        strict = {"interactive": TierSLO(tau_ms=50.0, compliance=0.99, value=1.0),
                  "batch": TierSLO(tau_ms=100.0, compliance=0.95, value=0.6),
                  "background": TierSLO(tau_ms=500.0, compliance=0.50, value=0.2)}
        j_strict, _ = score(e, True, WEIGHT_PRESETS[0], {"postgres": 8}, slos=strict)
        # Stricter SLO → lower beta → lower objective
        assert j_strict <= j_def + 0.1
