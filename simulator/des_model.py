"""
Discrete-event twin of the MCP-QoS stack (C-E, Phase 5).

A SimPy model of the exact topology the testbed runs:

    closed-loop agents  ->  proxy admission gate (WFQ, per backend)  ->  backend pool
         (think Z)              cap c_b, controller-set                  c_pool servers, service S
                                                        └──────── record response ────────┘

Faithfulness matters because the simulator's job (Gate G5) is to REPRODUCE the physical
rig within a bounded error and then extrapolate to scales the rig can't reach. So the two
real bottleneck stages are modeled as separate resources, exactly as they exist in the
running system:

  * the **proxy admission gate** (`dataplane/scheduler.py`): one gate per backend with a
    controller-set capacity `c_b`. Waiters are released in virtual-time WFQ order — higher
    per-tier weight => smaller virtual-finish tag => served sooner. Modeled as a SimPy
    ``PriorityResource`` whose priority is the same virtual-finish tag the real scheduler
    computes, so the ordering is identical.
  * the **backend pool** (the reference server's bounded asyncpg pool / the API stub's
    bounded concurrency): `c_pool` parallel servers, mean service time `S`. Modeled as a
    plain ``Resource`` (FIFO among admitted). When QoS is off the gate is unbounded and the
    pool is the only limit — the E1/E6 regime. When QoS is on with `c_b <= c_pool` the gate
    is the binding limit and WFQ orders it — the E4/E7 regime.

The agent loop is closed: issue a call, wait for the response, think for `Z`, repeat. That
matches the load generator (`load_generator/`) and is why the single-station, QoS-off case
is exactly the closed queueing network the analytical model (`control/qnetwork_model.py`)
solves — the sim must agree with load-dependent MVA there (engine sanity), and with the
real testbed within <=20% after calibration (Gate G5).

Pure SimPy + numpy-free stdlib `random`; deterministic under a fixed seed.
"""
from __future__ import annotations

import heapq
import itertools
import math
import random
from dataclasses import dataclass, field

import simpy

# ---------------------------------------------------------------------------
# Service-time distributions. The real backend is not exponential (a Postgres
# aggregation is fairly concentrated; the API stub is ~Normal). Load-dependent MVA is
# exact only for exponential service, so calibration picks the distribution/CV that best
# matches the measured per-call service-time spread (see simulator/calibrate.py).
# ---------------------------------------------------------------------------

def _sample_service(rng: random.Random, mean_ms: float, cv: float, kind: str) -> float:
    """Draw one service time (ms). cv = stddev/mean; kind in {deterministic,exponential,
    normal,lognormal}."""
    if mean_ms <= 0:
        return 0.0
    if kind == "deterministic" or cv <= 1e-9:
        return mean_ms
    if kind == "exponential":
        return rng.expovariate(1.0 / mean_ms)
    if kind == "normal":
        return max(0.0, rng.gauss(mean_ms, cv * mean_ms))
    if kind == "lognormal":
        # Solve mu,sigma of the underlying normal so E[X]=mean, CV as given.
        sigma2 = math.log(1.0 + cv * cv)
        mu = math.log(mean_ms) - 0.5 * sigma2
        return rng.lognormvariate(mu, math.sqrt(sigma2))
    raise ValueError(f"unknown service distribution: {kind}")


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

@dataclass
class BackendSpec:
    """A shared, contended backend station."""
    name: str
    pool_size: int                 # c_pool: real backend concurrency (asyncpg pool / API C)
    service_ms: float              # S: mean per-call service time
    service_cv: float = 0.3        # coefficient of variation (calibrated)
    service_dist: str = "lognormal"


@dataclass
class TierSpec:
    """An agent tier: how many agents, how they think, what they call."""
    name: str
    n_agents: int
    think_ms: float
    weight: float                  # WFQ weight (used only when qos_enabled)
    # tool mix: backend_name -> probability (must sum ~1). Each call picks a backend.
    mix: dict[str, float] = field(default_factory=dict)
    slo_ms: float | None = None    # per-call p99 target for compliance scoring


@dataclass
class SimConfig:
    backends: list[BackendSpec]
    tiers: list[TierSpec]
    qos_enabled: bool = False
    caps: dict[str, int] = field(default_factory=dict)   # backend -> admission cap c_b
    horizon_s: float = 60.0        # total simulated seconds
    warmup_s: float = 10.0         # discarded transient (measure steady state only)
    seed: int = 0


@dataclass
class CallRecord:
    tier: str
    backend: str
    t_start: float                 # sim seconds
    response_ms: float
    gate_wait_ms: float
    pool_wait_ms: float
    service_ms: float


# ---------------------------------------------------------------------------
# The WFQ admission gate (mirrors dataplane/scheduler.py virtual-time SFQ)
# ---------------------------------------------------------------------------

class _WFQGate:
    """One backend's admission gate: capacity slots + virtual-time WFQ (SFQ) ordering.

    Start-time Fair Queuing (Goyal–Vin–Cheng). Each request gets a virtual start tag
    ``S = max(vtime, last_finish[tier])`` and finish tag ``F = S + 1/weight``; waiters are
    released in increasing finish-tag order. The crucial detail — and the one a naive
    ``max(vtime, finish)`` update gets wrong — is that **virtual time advances to the START
    tag of the request entering service**, not to the largest finish tag issued. Advancing
    to finish tags lets a flooding low-weight flow drag ``vtime`` up and erase a
    latency-sensitive flow's accrued priority, degenerating WFQ to FIFO. Advancing to the
    served request's start tag keeps a continuously backlogged high-weight flow (interactive)
    ahead by exactly its weight ratio.

    Managed explicitly with SimPy events (not ``PriorityResource``) so we can set ``vtime``
    on grant. Capacity is the controller-set admission cap c_b.
    """

    def __init__(self, env: simpy.Environment, capacity: int, weights: dict[str, float]):
        self.env = env
        self.capacity = max(1, capacity)
        self.weights = weights
        self.in_flight = 0
        self._vtime = 0.0
        self._last_finish: dict[str, float] = {t: 0.0 for t in weights}
        self._waiters: list[tuple[float, int, simpy.Event, float]] = []  # (finish, seq, ev, start)
        self._seq = itertools.count()

    def _tag(self, tier: str) -> tuple[float, float]:
        w = self.weights.get(tier, 1.0)
        start = max(self._vtime, self._last_finish.get(tier, 0.0))
        finish = start + 1.0 / w
        self._last_finish[tier] = finish
        return start, finish

    def request(self, tier: str) -> simpy.Event:
        """Return an event that fires when the caller is admitted. Caller must call
        release() exactly once afterwards."""
        start, finish = self._tag(tier)
        ev = self.env.event()
        if self.in_flight < self.capacity:
            self.in_flight += 1
            self._vtime = max(self._vtime, start)      # advance to the served start tag
            ev.succeed()
        else:
            heapq.heappush(self._waiters, (finish, next(self._seq), ev, start))
        return ev

    def release(self) -> None:
        if self._waiters:
            _finish, _seq, ev, start = heapq.heappop(self._waiters)
            self._vtime = max(self._vtime, start)      # advance to the served start tag
            if not ev.triggered:
                ev.succeed()                            # hand the slot to the head of line
        else:
            self.in_flight = max(0, self.in_flight - 1)


# ---------------------------------------------------------------------------
# The simulation
# ---------------------------------------------------------------------------

class Simulation:
    def __init__(self, config: SimConfig):
        self.cfg = config
        self.env = simpy.Environment()
        self.rng = random.Random(config.seed)
        self.records: list[CallRecord] = []

        weights = {t.name: t.weight for t in config.tiers}
        # Backend pools (FIFO among admitted) and, when QoS is on, per-backend WFQ gates.
        self.pools: dict[str, simpy.Resource] = {
            b.name: simpy.Resource(self.env, capacity=max(1, b.pool_size)) for b in config.backends
        }
        self.specs: dict[str, BackendSpec] = {b.name: b for b in config.backends}
        self.gates: dict[str, _WFQGate] = {}
        if config.qos_enabled:
            for b in config.backends:
                cap = config.caps.get(b.name, b.pool_size)
                self.gates[b.name] = _WFQGate(self.env, cap, weights)

    def _pick_backend(self, tier: TierSpec) -> str:
        r = self.rng.random()
        cum = 0.0
        for backend, p in tier.mix.items():
            cum += p
            if r <= cum:
                return backend
        return next(iter(tier.mix))

    def _agent(self, tier: TierSpec, agent_id: int):
        """One closed-loop agent: call -> wait -> think -> repeat, for the whole horizon."""
        while True:
            backend = self._pick_backend(tier)
            spec = self.specs[backend]
            t0 = self.env.now
            gate_wait = pool_wait = 0.0

            gated = self.cfg.qos_enabled and backend in self.gates
            if gated:
                yield self.gates[backend].request(tier.name)
                gate_wait = self.env.now - t0

            t_pool = self.env.now
            with self.pools[backend].request() as pool_req:
                yield pool_req
                pool_wait = self.env.now - t_pool
                service_ms = _sample_service(self.rng, spec.service_ms, spec.service_cv,
                                             spec.service_dist)
                yield self.env.timeout(service_ms / 1000.0)

            if gated:
                self.gates[backend].release()

            response_ms = (self.env.now - t0) * 1000.0
            if self.env.now >= self.cfg.warmup_s:      # steady state only
                self.records.append(CallRecord(
                    tier=tier.name, backend=backend, t_start=t0, response_ms=response_ms,
                    gate_wait_ms=gate_wait * 1000.0, pool_wait_ms=pool_wait * 1000.0,
                    service_ms=service_ms))

            if tier.think_ms > 0:
                yield self.env.timeout(tier.think_ms / 1000.0)

    def run(self) -> list[CallRecord]:
        for tier in self.cfg.tiers:
            for i in range(tier.n_agents):
                self.env.process(self._agent(tier, i))
        self.env.run(until=self.cfg.horizon_s)
        return self.records


def run_sim(config: SimConfig) -> list[CallRecord]:
    """Run one simulation, return the steady-state call records."""
    return Simulation(config).run()


# ---------------------------------------------------------------------------
# Summaries
# ---------------------------------------------------------------------------

def _percentile(xs: list[float], q: float) -> float:
    if not xs:
        return float("nan")
    s = sorted(xs)
    idx = min(len(s) - 1, int(round(q / 100.0 * (len(s) - 1))))
    return s[idx]


def summarize(records: list[CallRecord], config: SimConfig) -> dict:
    """Per-tier latency percentiles + SLO compliance, per-backend utilization, aggregate."""
    measured_s = max(1e-9, config.horizon_s - config.warmup_s)
    slo = {t.name: t.slo_ms for t in config.tiers}
    per_tier: dict[str, dict] = {}
    for tier in {r.tier for r in records}:
        lat = [r.response_ms for r in records if r.tier == tier]
        entry = {
            "n": len(lat), "rate_rps": round(len(lat) / measured_s, 2),
            "mean_ms": round(sum(lat) / len(lat), 2),
            "p50_ms": round(_percentile(lat, 50), 2),
            "p95_ms": round(_percentile(lat, 95), 2),
            "p99_ms": round(_percentile(lat, 99), 2),
        }
        tau = slo.get(tier)
        if tau:
            entry["slo_ms"] = tau
            entry["compliance"] = round(sum(1 for x in lat if x <= tau) / len(lat), 4)
        per_tier[tier] = entry

    per_backend: dict[str, dict] = {}
    for b in config.backends:
        recs = [r for r in records if r.backend == b.name]
        if not recs:
            continue
        busy_s = sum(r.service_ms for r in recs) / 1000.0
        per_backend[b.name] = {
            "n": len(recs), "rate_rps": round(len(recs) / measured_s, 2),
            "utilization": round(busy_s / (b.pool_size * measured_s), 4),
            "mean_service_ms": round(sum(r.service_ms for r in recs) / len(recs), 2),
            "mean_pool_wait_ms": round(sum(r.pool_wait_ms for r in recs) / len(recs), 2),
            "mean_gate_wait_ms": round(sum(r.gate_wait_ms for r in recs) / len(recs), 2),
            # total station delay (proxy gate + pool queue) — the bottleneck signal that
            # distinguishes backends even when both are at ~100% utilization.
            "mean_wait_ms": round(sum(r.gate_wait_ms + r.pool_wait_ms for r in recs) / len(recs), 2),
        }
    return {"per_tier": per_tier, "per_backend": per_backend,
            "total_calls": len(records), "measured_s": round(measured_s, 1)}


if __name__ == "__main__":
    # Smoke demo: single Postgres-like station, 16 closed-loop agents, QoS off.
    cfg = SimConfig(
        backends=[BackendSpec("postgres", pool_size=4, service_ms=20.0, service_cv=0.3)],
        tiers=[TierSpec("batch", n_agents=16, think_ms=0.0, weight=1.0,
                        mix={"postgres": 1.0})],
        horizon_s=30.0, warmup_s=5.0, seed=1)
    recs = run_sim(cfg)
    import json
    print(json.dumps(summarize(recs, cfg), indent=2))
