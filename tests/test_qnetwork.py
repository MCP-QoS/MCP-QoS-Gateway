"""Unit tests for control.qnetwork_model — exact load-dependent MVA (C-B)."""
from __future__ import annotations

from control.qnetwork_model import predict, knee, Prediction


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
