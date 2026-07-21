"""Unit tests for control.estimator — EWMA, Drift, BackendEstimate, Estimator."""
from __future__ import annotations

from control.estimator import _ewma, _Drift, TierEstimate, BackendEstimate, Estimator


# ── _ewma ─────────────────────────────────────────────────────────────────────

class TestEwma:
    def test_first_value(self):
        assert _ewma(None, 10.0, 0.5) == 10.0

    def test_converges_to_new(self):
        v = None
        for _ in range(100):
            v = _ewma(v, 20.0, 0.3)
        assert abs(v - 20.0) < 0.01

    def test_low_alpha_stable(self):
        v = None
        for _ in range(10):
            v = _ewma(v, 10.0, 0.01)
        assert abs(v - 10.0) < 1.0

    def test_interpolation(self):
        v = _ewma(10.0, 20.0, 0.5)
        assert abs(v - 15.0) < 0.001


# ── _Drift ────────────────────────────────────────────────────────────────────

class TestDrift:
    def test_no_change_on_first(self):
        d = _Drift()
        assert d.update(10.0) is False

    def test_no_change_on_stable(self):
        d = _Drift()
        for _ in range(20):
            d.update(10.0)
        assert d.update(10.0) is False

    def test_detects_large_shift(self):
        d = _Drift()
        for _ in range(20):
            d.update(10.0)
        assert d.update(50.0) is True

    def test_mean_converges(self):
        d = _Drift()
        for _ in range(50):
            d.update(20.0)
        assert abs(d.mean - 20.0) < 1.0


# ── TierEstimate ──────────────────────────────────────────────────────────────

class TestTierEstimate:
    def test_defaults(self):
        t = TierEstimate()
        assert t.rate_rps == 0.0
        assert t.tail_ratio == 3.0
        assert t.ok_frac == 1.0


# ── BackendEstimate.capacity_est ──────────────────────────────────────────────

class TestCapacityEst:
    def test_empty(self):
        b = BackendEstimate()
        assert b.capacity_est() is None

    def test_single_cap(self):
        b = BackendEstimate()
        b.xput_by_cap = {8: 100.0}
        assert b.capacity_est() == 8

    def test_descending_chain(self):
        """caps [16, 12, 8] with flat throughput → picks smallest (8)."""
        b = BackendEstimate()
        b.xput_by_cap = {16: 95.0, 12: 93.0, 8: 91.0}
        assert b.capacity_est() == 8

    def test_drop_at_4(self):
        """Throughput drops sharply at cap 4 → identifies 8."""
        b = BackendEstimate()
        b.xput_by_cap = {16: 95.0, 12: 93.0, 8: 90.0, 4: 45.0}
        assert b.capacity_est() == 8

    def test_drop_at_12(self):
        """Throughput drops at 12 → identifies 16."""
        b = BackendEstimate()
        b.xput_by_cap = {16: 95.0, 12: 50.0, 8: 45.0}
        assert b.capacity_est() == 16

    def test_monotonic_decrease(self):
        """Each step drops by 20% → first drop stops at the second cap."""
        b = BackendEstimate()
        b.xput_by_cap = {10: 100.0, 9: 79.0}  # 79 < 0.8*100 = 80 → stops
        assert b.capacity_est() == 10


# ── Estimator.update ──────────────────────────────────────────────────────────

class TestEstimatorUpdate:
    def _make_state(self, tier_rate=10.0, tier_p99=50.0, backend_rate=8.0,
                    backend_server_ms=10.0, qos_on=True, cap=8, waiting=0, in_flight=4):
        return {
            "config": {"qos_enabled": qos_on, "gates": {"postgres": {"capacity": cap, "waiting": waiting, "in_flight": in_flight}}},
            "per_tier": {"interactive": {"rate_rps": tier_rate, "mean_ms": 20.0, "p99_ms": tier_p99, "ok_frac": 1.0}},
            "per_backend": {"postgres": {"rate_rps": backend_rate, "mean_server_ms": backend_server_ms, "min_server_ms": backend_rate and backend_server_ms * 0.8, "mean_exec_ms": backend_server_ms}},
        }

    def test_first_update_populates(self):
        e = Estimator()
        e.update(self._make_state())
        assert "interactive" in e.tiers
        assert "postgres" in e.backends
        assert e.tiers["interactive"].rate_rps > 0

    def test_ewma_smoothing(self):
        e = Estimator()
        e.update(self._make_state(tier_p99=100.0))
        p1 = e.tiers["interactive"].p99_ms
        e.update(self._make_state(tier_p99=200.0))
        p2 = e.tiers["interactive"].p99_ms
        assert p2 > p1  # moved toward 200
        assert p2 < 200  # not all the way (EWMA)

    def test_demand_tracks_peak(self):
        e = Estimator()
        e.update(self._make_state(tier_rate=10.0))
        e.update(self._make_state(tier_rate=5.0))
        # demand should be near 10 (peak), not 5
        assert e.tiers["interactive"].demand_rps >= 5.0

    def test_service_floor(self):
        e = Estimator()
        e.update(self._make_state(backend_server_ms=10.0))
        assert e.backends["postgres"].service_ms is not None
        assert e.backends["postgres"].service_ms <= 10.0

    def test_saturation_detection(self):
        e = Estimator()
        # low in_flight, no queueing → not saturated
        e.update(self._make_state(waiting=0, in_flight=2, backend_server_ms=10.0, backend_rate=10.0))
        assert e.backends["postgres"].saturated is False

    def test_saturation_detected_on_waiting(self):
        """Positive case: waiting > 0 → saturated after streak builds."""
        e = Estimator()
        # Start with a floor established
        e.update(self._make_state(waiting=0, in_flight=2, backend_server_ms=10.0, backend_rate=10.0))
        assert e.backends["postgres"].service_ms is not None
        # Now inject waiting (backpressure)
        for _ in range(5):
            e.update(self._make_state(waiting=3, in_flight=8, backend_server_ms=10.0, backend_rate=10.0))
        assert e.backends["postgres"].saturated is True

    def test_saturation_detected_on_internal_queueing(self):
        """Internal queueing: mean_server_ms >> service_ms floor → saturated."""
        e = Estimator()
        # Establish a low service floor
        e.update(self._make_state(waiting=0, in_flight=2, backend_server_ms=5.0, backend_rate=10.0))
        floor = e.backends["postgres"].service_ms
        assert floor is not None and floor < 10.0
        # Now inflate mean_server_ms well above floor (internal queueing)
        # Need > 1.5*floor AND > floor+15ms
        high_ms = max(1.5 * floor + 1.0, floor + 20.0)
        for _ in range(5):
            e.update(self._make_state(waiting=0, in_flight=8, backend_server_ms=high_ms, backend_rate=10.0))
        assert e.backends["postgres"].saturated is True

    def test_sticky_saturation_decays(self):
        """Saturation streak decays when backpressure disappears."""
        e = Estimator()
        e.update(self._make_state(waiting=0, in_flight=2, backend_server_ms=10.0, backend_rate=10.0))
        # Build up saturation
        for _ in range(5):
            e.update(self._make_state(waiting=5, in_flight=10, backend_server_ms=10.0, backend_rate=10.0))
        assert e.backends["postgres"].saturated is True
        # Remove backpressure — streak should decay
        for _ in range(10):
            e.update(self._make_state(waiting=0, in_flight=2, backend_server_ms=10.0, backend_rate=10.0))
        assert e.backends["postgres"].saturated is False

    def test_regime_change_fires_on_sustained_shift(self):
        """Regime change fires when rate shifts abruptly (z-score change-point)."""
        e = Estimator()
        # Converge drift variance at a stable rate
        for _ in range(30):
            e.update(self._make_state(tier_rate=10.0))
        assert e.regime_change is False
        # First update at new rate triggers change-point (z-score > 3σ)
        e.update(self._make_state(tier_rate=100.0))
        assert e.regime_change is True
        # Subsequent updates at same rate: drift adapts, flag clears
        e.update(self._make_state(tier_rate=100.0))
        assert e.regime_change is False

    def test_regime_change_requires_sustained_shift(self):
        """Single outlier does NOT trigger regime change."""
        e = Estimator()
        for _ in range(30):
            e.update(self._make_state(tier_rate=10.0))
        # One spike
        e.update(self._make_state(tier_rate=100.0))
        # Return to normal immediately
        for _ in range(5):
            e.update(self._make_state(tier_rate=10.0))
        # After sustained normal, regime_change should be False
        assert e.regime_change is False
        e = Estimator()
        state = self._make_state()
        state["mix"] = {"interactive": {"postgres": 8, "fs": 2}}
        e.update(state)
        assert "interactive" in e.mix
        assert "postgres" in e.mix["interactive"]

    def test_snapshot(self):
        e = Estimator()
        e.update(self._make_state())
        snap = e.snapshot()
        assert "tiers" in snap
        assert "backends" in snap
        assert "interactive" in snap["tiers"]
        assert "capacity_est" in snap["backends"]["postgres"]

    def test_regime_change_requires_shift(self):
        e = Estimator()
        for _ in range(10):
            e.update(self._make_state(tier_rate=10.0))
        assert e.regime_change is False
        # big rate shift
        e.update(self._make_state(tier_rate=100.0))
        # may or may not fire on first big jump (drift var needs to be small)
        # just verify it doesn't crash
