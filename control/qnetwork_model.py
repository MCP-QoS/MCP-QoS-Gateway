"""
Closed queueing-network model of the MCP agent tool-serving stack (C-B, Phase 3).

The load generator is *closed-loop*: each agent issues a tool call, waits for the
response, then thinks (inter-call delay) before the next. The contended resource is the
bounded shared backend (Postgres connection pool of size c, or the API stub's concurrency
C). That is a finite-source multi-server station. We model the stack as a single-class
closed network with:

    * one delay center  — think time Z (inter-call delay + client processing)
    * one load-dependent queue — the backend: c parallel servers, mean service time S,
      so the service rate with j jobs present is mu(j) = min(j, c) / S.

We solve it with **exact load-dependent Mean Value Analysis** (Reiser-Lavenberg), giving
the per-call response time R(N), throughput X(N), and backend utilization U(N) for a
population of N concurrent agents. The model PREDICTS the degradation cliff and locates
the contention-migration knee (CN3): the population at which the backend saturates.

This is textbook queueing theory applied to the MCP tool layer (depth, not a novel
method). Its value is (a) predicting the measured cliff within a bounded error (Gate G3)
and (b) being fast enough to query inside the QoS Placement Controller's loop (Phase 4).
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Prediction:
    n: int
    response_ms: float      # predicted per-call latency at the backend station, R(N)
    throughput_rps: float   # X(N) in requests/sec
    utilization: float      # per-server utilization of the c-server backend (0..1)


def predict(n: int, c: int, service_ms: float, think_ms: float) -> Prediction:
    """Exact load-dependent MVA for population n. service_ms = S, think_ms = Z (per call)."""
    if n <= 0:
        return Prediction(0, 0.0, 0.0, 0.0)
    S = service_ms / 1000.0          # seconds
    Z = think_ms / 1000.0
    # p[j] = P(j jobs at the backend station | current population), starts at population 0.
    p = [1.0]
    R = X = 0.0
    for pop in range(1, n + 1):
        # R(pop) = sum_{j=1..pop} (j / mu(j)) * p_prev(j-1)
        R = sum((j / (min(j, c) / S)) * p[j - 1] for j in range(1, pop + 1))
        X = pop / (Z + R)
        p_new = [0.0] * (pop + 1)
        for j in range(1, pop + 1):
            mu_j = min(j, c) / S
            p_new[j] = (X / mu_j) * p[j - 1]
        p_new[0] = 1.0 - sum(p_new[1:])
        p = p_new
    util = X * S / c                  # rho per server
    return Prediction(n=n, response_ms=R * 1000.0, throughput_rps=X, utilization=util)


def knee(c: int, service_ms: float, think_ms: float) -> float:
    """Saturation population N* = c * (1 + Z/S): where the backend becomes the bottleneck
    (the contention-migration knee, CN3). Below N*, response is ~flat; above, it grows ~linearly."""
    if service_ms <= 0:
        return float("inf")
    return c * (1.0 + think_ms / service_ms)


def curve(ns: list[int], c: int, service_ms: float, think_ms: float) -> list[Prediction]:
    return [predict(n, c, service_ms, think_ms) for n in ns]


if __name__ == "__main__":
    # Quick sanity demo: c=8, S=20ms, Z=50ms -> knee ~28 agents.
    c, S, Z = 8, 20.0, 50.0
    print(f"knee N* = {knee(c, S, Z):.1f} agents")
    for n in (1, 4, 8, 16, 28, 40, 64):
        pr = predict(n, c, S, Z)
        print(f"N={n:>3}  R={pr.response_ms:7.1f} ms  X={pr.throughput_rps:7.1f}/s  U={pr.utilization:4.2f}")
