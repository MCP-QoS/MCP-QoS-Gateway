"""Unit tests for control.qnetwork_model — exact load-dependent MVA (C-B)."""
from __future__ import annotations

from control.qnetwork_model import predict, knee, Prediction, predict_multiclass, MultiClassPrediction


# ── basic correctness ─────────────────────────────────────────────────────────

class TestPredict:
    def test_zero_population(self):
        p = predict(0, c=8, service_ms=10.0, think_ms=100.0)
        assert p.response_ms == 0.0
        assert p.throughput_rps == 0.0
        assert p.utilization == 0.0

    def test_single_user_no_contention(self):
        """N=1: R ≈ S (no queueing), X ≈ 1/(Z+S)."""
        S, Z = 10.0, 100.0
        p = predict(1, c=8, service_ms=S, think_ms=Z)
        expected_R = S  # no queueing with 1 user
        expected_X = 1000.0 / (Z + S)  # 1/(Z+S) in rps
        assert abs(p.response_ms - expected_R) < 0.01
        assert abs(p.throughput_rps - expected_X) < 0.01
        assert p.utilization < 0.2  # single user, low util

    def test_response_increases_with_n(self):
        """R(N) should be monotonically non-decreasing."""
        prev_R = 0.0
        for n in range(1, 33):
            p = predict(n, c=8, service_ms=10.0, think_ms=100.0)
            assert p.response_ms >= prev_R - 0.001
            prev_R = p.response_ms

    def test_throughput_plateaus_at_capacity(self):
        """X(N) should plateau near c/S for large N."""
        c, S = 8, 10.0
        p = predict(100, c=c, service_ms=S, think_ms=100.0)
        max_xput = c / (S / 1000.0)  # c/S in rps = 800
        # should be close to but not exceeding max
        assert p.throughput_rps < max_xput
        assert p.throughput_rps > max_xput * 0.8

    def test_utilization_bounds(self):
        """Utilization should be in [0, 1]."""
        for n in range(1, 50):
            p = predict(n, c=8, service_ms=10.0, think_ms=100.0)
            assert 0.0 <= p.utilization <= 1.01, f"n={n} util={p.utilization}"


# ── knee detection ────────────────────────────────────────────────────────────

class TestKnee:
    def test_knee_scales_with_c(self):
        """N* = c*(1 + Z/S); doubling c should roughly double N*."""
        S, Z = 10.0, 100.0
        k1 = knee(c=4, service_ms=S, think_ms=Z)
        k2 = knee(c=8, service_ms=S, think_ms=Z)
        assert abs(k2 / k1 - 2.0) < 0.01

    def test_knee_value(self):
        """N* = c*(1+Z/S) = 8*(1+10) = 88 for S=10, Z=100."""
        k = knee(c=8, service_ms=10.0, think_ms=100.0)
        assert abs(k - 88.0) < 0.01

    def test_knee_at_least_c(self):
        """N* >= c always (at least c users to fill all servers)."""
        for c in [1, 2, 4, 8, 16]:
            k = knee(c=c, service_ms=10.0, think_ms=100.0)
            assert k >= c


# ── prediction dataclass ─────────────────────────────────────────────────────

class TestPredictionDataclass:
    def test_fields(self):
        p = predict(10, c=4, service_ms=20.0, think_ms=50.0)
        assert isinstance(p, Prediction)
        assert p.n == 10
        assert isinstance(p.response_ms, float)
        assert isinstance(p.throughput_rps, float)
        assert isinstance(p.utilization, float)


# ── edge cases ────────────────────────────────────────────────────────────────

class TestEdgeCases:
    def test_c_equals_1(self):
        """Single-server system."""
        p = predict(5, c=1, service_ms=10.0, think_ms=100.0)
        assert p.response_ms > 10.0  # should have queueing
        assert p.utilization <= 1.0

    def test_large_c(self):
        """c >> N: no contention."""
        p = predict(4, c=100, service_ms=10.0, think_ms=100.0)
        assert p.response_ms < 15.0  # close to S=10

    def test_zero_think_time(self):
        """Z=0: throughput limited only by backend."""
        p = predict(10, c=4, service_ms=10.0, think_ms=0.0)
        assert p.throughput_rps > 0
        assert p.utilization <= 1.0

    def test_large_n(self):
        """Moderately large N stays physically valid (model valid for N ≤ ~5*c)."""
        c = 8
        p = predict(c * 5, c=c, service_ms=10.0, think_ms=100.0)
        assert p.response_ms > 0
        assert p.throughput_rps > 0
        assert 0 <= p.utilization <= 1.01


# ── multi-class MVA (Tier 2.1) ───────────────────────────────────────────────

class TestMultiClassMVA:
    def test_zero_population(self):
        mc = predict_multiclass([0, 0, 0], [50.0, 200.0, 1000.0], 20.0, 8)
        assert isinstance(mc, MultiClassPrediction)
        assert all(r == 0.0 for r in mc.tier_responses_ms)
        assert all(x == 0.0 for x in mc.tier_throughputs)

    def test_single_class_matches_predict(self):
        """Single-tier multi-class should match single-class predict()."""
        N, c, S, Z = 20, 8, 20.0, 50.0
        sc = predict(N, c, S, Z)
        mc = predict_multiclass([N], [Z], S, c)
        assert abs(mc.tier_responses_ms[0] - sc.response_ms) < 1.0
        assert abs(mc.tier_throughputs[0] - sc.throughput_rps) < 5.0

    def test_uniform_demands_equal_response(self):
        """With uniform service demands, all tiers get the same R."""
        mc = predict_multiclass([10, 20, 30], [50.0, 200.0, 1000.0], 20.0, 8)
        R = mc.tier_responses_ms
        assert abs(R[0] - R[1]) < 1.0, f"R diff: {abs(R[0]-R[1]):.2f} ms"
        assert abs(R[1] - R[2]) < 1.0

    def test_shorter_think_higher_throughput(self):
        """Tier with shorter think time should have higher throughput."""
        mc = predict_multiclass([20, 20, 20], [50.0, 200.0, 1000.0], 20.0, 8)
        X = mc.tier_throughputs
        assert X[0] > X[1] > X[2], f"X: {X}"

    def test_utilization_bounds(self):
        """Utilization should be in [0, 1]."""
        for n in range(1, 40):
            mc = predict_multiclass([n, n, n], [50.0, 200.0, 1000.0], 20.0, 8)
            assert 0.0 <= mc.utilization <= 1.01, f"n={n} util={mc.utilization}"

    def test_response_increases_with_total_population(self):
        """More agents → higher or equal response time."""
        prev_R = 0.0
        for n in range(1, 33):
            mc = predict_multiclass([n, n, n], [50.0, 200.0, 1000.0], 20.0, 8)
            avg_R = sum(mc.tier_responses_ms) / 3
            assert avg_R >= prev_R - 0.5
            prev_R = avg_R

    def test_nonuniform_service_demands(self):
        """With different demands, tiers get different response times."""
        mc = predict_multiclass(
            [10, 20, 10], [200.0, 200.0, 200.0], 20.0, 8,
            service_demands_ms=[10.0, 30.0, 5.0],
        )
        R = mc.tier_responses_ms
        # Higher demand tier should see higher response
        assert R[1] > R[0], f"batch R={R[1]:.1f} should exceed interactive R={R[0]:.1f}"

    def test_large_c_no_contention(self):
        """c >> N: response should be close to service demand."""
        mc = predict_multiclass([3, 3, 3], [50.0, 200.0, 1000.0], 20.0, 100)
        for r in mc.tier_responses_ms:
            assert r < 30.0  # close to S=20ms

    def test_empty_one_tier(self):
        """Zero population for one tier should not crash."""
        mc = predict_multiclass([10, 0, 20], [50.0, 200.0, 1000.0], 20.0, 8)
        assert mc.tier_throughputs[1] == 0.0
        assert mc.tier_throughputs[0] > 0
        assert mc.tier_throughputs[2] > 0

    def test_single_server(self):
        """c=1: should show queueing."""
        mc = predict_multiclass([5, 5, 5], [100.0, 200.0, 500.0], 20.0, 1)
        for r in mc.tier_responses_ms:
            assert r > 20.0  # should have queueing
