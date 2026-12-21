"""
Budgeted placement optimization (C-A, plan section 7.3) — Phase 4.

Chooses the enforcement configuration x = (e_MCP, {w_pi}) that maximizes the predicted
weighted session-SLO attainment

        J(x) = sum_pi  v_pi * beta_hat_pi(x)

given the per-backend admission caps {c_b} supplied by the controller's capacity
identification (probing; see qpc_controller). The split is deliberate: c_b is an
ESTIMATION problem (find the backend's effective concurrency — unidentifiable from a
single operating point, so it needs exploration), while e_MCP and w_pi are a DECISION
problem scored by the model below. The search is the plan's sanctioned "guided
heuristic over the discrete flags with an inner weight allocation": 2 x |presets|
candidates, closed-form arithmetic, well under a millisecond per solve. (The OR-Tools
MILP formulation becomes worthwhile when the K-replica scale-out dimension is actuated
on k8s; K is carried in the config but fixed to 1 locally.)

**Model-driven cap search** (Tier 2.1 — multi-class closed-network MVA, P6):
The optimizer now uses the multi-class MVA (control.qnetwork_model.predict_multiclass)
to predict per-tier response times at each backend, replacing the ad-hoc
water-fill + backlog heuristic. This enables search_caps=True: the model correctly
scores the volume tiers' gain from a larger gate (lower internal queueing) against the
interactive tier's protection from a tighter gate, so it no longer over-throttles
volume tiers.

Prediction, per backend station b:
  1. Per-tier populations N_k = total_agents_k * mix[tier][backend]
  2. Multi-class MVA gives per-tier R_k at this backend (accounts for closed-loop
     feedback: starved tiers' demand drops, freeing capacity for others)
  3. With QoS ON: admission cap c_b limits total jobs; excess tier demand queues at the
     proxy where WFQ orders by weight (water-filling computes per-tier proxy wait)
  4. With QoS OFF: all jobs enter the backend FIFO — no tier differentiation

Per-tier end-to-end mean = mix-weighted sum over backends; predicted p99 = tail ratio
gamma_pi (estimator) times the mean; beta_hat_pi = smooth sigmoid of the p99 margin
against the tier's SLO target.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from mcpqos.control.estimator import Estimator
from mcpqos.control.qnetwork_model import predict_multiclass

# SLO book (plan section 7.1): target p99 latency, required compliance, tier value v_pi.
# Background has no hard SLO; a soft 2s target with low value keeps it from starving
# (E9 starvation-freedom) without letting it drive placement.
@dataclass(frozen=True)
class TierSLO:
    tau_ms: float
    compliance: float
    value: float


DEFAULT_SLOS: dict[str, TierSLO] = {
    "interactive": TierSLO(tau_ms=150.0, compliance=0.99, value=1.0),
    "batch": TierSLO(tau_ms=500.0, compliance=0.95, value=0.6),
    "background": TierSLO(tau_ms=2000.0, compliance=0.50, value=0.2),
}

# Value-proportional weights (w_pi ~ v_pi) — the default the controller keeps pinned.
# Weight exploration is enabled when the controller's --explore-weights flag is set:
# the multi-class closed-network model (Tier 2.1) now correctly scores counterfactual
# weight splits by predicting per-tier response times under each candidate, so the
# optimizer can rank presets without the old static-window heuristic's bias toward
# throughput shares. In practice, value-proportional weights perform well across
# regimes (E7/E9) so exploration is off by default to avoid the 4x search cost.
WEIGHT_PRESETS: list[dict[str, float]] = [
    {"interactive": 8.0, "batch": 5.0, "background": 1.0},   # value-proportional default
    {"interactive": 12.0, "batch": 3.0, "background": 1.0},  # interactive-critical
    {"interactive": 6.0, "batch": 8.0, "background": 1.0},   # batch-critical
    {"interactive": 1.0, "batch": 1.0, "background": 1.0},   # fair share
]


@dataclass
class PlacementConfig:
    qos_enabled: bool
    weights: dict[str, float]
    caps: dict[str, int]
    k_replicas: int = 1        # carried for the k8s scale-out actuator; fixed locally

    def as_control_payload(self) -> dict:
        return {"qos_enabled": self.qos_enabled, "weights": self.weights, "caps": self.caps}


@dataclass
class Solution:
    config: PlacementConfig
    objective: float
    predicted: dict[str, dict] = field(default_factory=dict)  # tier -> {mean, p99, beta}


def _beta(p99_ms: float, slo: TierSLO) -> float:
    """Smooth compliance proxy in [0,1]: ~1 well under the target, ~0 well over."""
    if slo.tau_ms <= 0:
        return 1.0
    margin = (slo.tau_ms - p99_ms) / (0.2 * slo.tau_ms)
    return 1.0 / (1.0 + math.exp(-max(-40.0, min(40.0, margin))))


def _water_fill(rate_cap: float, weights: dict[str, float],
                demand: dict[str, float]) -> dict[str, float]:
    """GPS allocation: granted rate per tier. Satisfied tiers keep their demand; the
    leftover is re-split by weight among the still-backlogged tiers each round."""
    granted: dict[str, float] = {}
    remaining = rate_cap
    active = {t for t, d in demand.items() if d > 0}
    while active and remaining > 1e-9:
        tot_w = sum(max(0.1, weights.get(t, 1.0)) for t in active)
        share = {t: remaining * max(0.1, weights.get(t, 1.0)) / tot_w for t in active}
        done = [t for t in active if demand[t] <= share[t] + 1e-9]
        if not done:
            granted.update(share)
            return granted
        for t in done:
            granted[t] = demand[t]
            remaining -= demand[t]
            active.discard(t)
    for t in active:
        granted[t] = 0.0
    return granted


def _predict(est: Estimator, qos: bool, weights: dict[str, float],
             caps: dict[str, int]) -> dict[str, dict]:
    """Per-tier predicted {mean_ms, p99_ms, beta} under candidate (qos, weights, caps).

    Uses multi-class closed-network MVA (predict_multiclass) for backend response time,
    combined with water-filling for proxy-side WFQ wait when admission caps bind.
    """
    tier_names = sorted(est.tiers.keys())
    per_backend_tier_r: dict[str, dict[str, float]] = {}  # backend -> tier -> backend R_k (ms)
    per_backend_tier_x: dict[str, dict[str, float]] = {}  # backend -> tier -> backend X_k
    per_backend_util: dict[str, float] = {}
    per_backend_wait: dict[str, dict[str, float]] = {}    # backend -> tier -> proxy wait (ms)

    for backend, b in est.backends.items():
        S = b.service_ms or b.mean_server_ms or 1.0
        c_real = int(b.capacity_est() or 32)
        N = max(b.population, 0.0)

        # Per-tier populations at this backend: N_k = total_agents_k * mix[tier][backend].
        # The estimator tracks per-backend population; distribute it across tiers by mix.
        tier_pops = []
        tier_thinks = []
        tier_demands = []
        for t in tier_names:
            mix_frac = (est.mix.get(t) or {}).get(backend, 0.0)
            te = est.tiers.get(t)
            if te is None or mix_frac <= 0:
                tier_pops.append(0)
                tier_thinks.append(500.0)
                tier_demands.append(0.0)
                continue
            pop_k = max(0, int(round(N * mix_frac)))
            tier_pops.append(pop_k)
            # Think time: estimate from demand and population. If demand is available,
            # Z_k ≈ N_k / demand_k - S; fall back to a generous default.
            if te.demand_rps > 0 and pop_k > 0:
                z_est = max(10.0, pop_k / te.demand_rps * 1000.0 - S)
                tier_thinks.append(min(z_est, 5000.0))
            else:
                tier_thinks.append(500.0)
            tier_demands.append(te.demand_rps * mix_frac)

        N_backend = sum(tier_pops)
        if N_backend <= 0:
            per_backend_tier_r[backend] = {t: 0.0 for t in tier_names}
            per_backend_tier_x[backend] = {t: 0.0 for t in tier_names}
            per_backend_util[backend] = 0.0
            per_backend_wait[backend] = {t: 0.0 for t in tier_names}
            continue

        if not qos:
            # No admission gate: single-class MVA — all jobs enter the backend FIFO.
            from mcpqos.control.qnetwork_model import predict
            avg_think = sum(p * z for p, z in zip(tier_pops, tier_thinks)) / N_backend \
                if N_backend > 0 else 500.0
            mc = predict(N_backend, c_real, S, avg_think)
            per_backend_tier_r[backend] = {t: mc.response_ms for t in tier_names}
            per_backend_tier_x[backend] = {t: 0.0 for t in tier_names}
            per_backend_util[backend] = mc.utilization
            per_backend_wait[backend] = {t: 0.0 for t in tier_names}
            continue

        cap = int(caps.get(backend, 32))
        c_eff = min(cap, c_real)

        # Multi-class MVA at the backend station with effective capacity = min(cap, c_real).
        # The admission cap limits total jobs entering the backend.
        effective_pops = [min(p, cap) for p in tier_pops]
        N_adm = sum(effective_pops)
        if N_adm <= 0:
            effective_pops = [0] * len(tier_names)
            N_adm = 0

        mc = predict_multiclass(effective_pops, tier_thinks, S, c_eff)
        for i, t in enumerate(tier_names):
            per_backend_tier_r.setdefault(backend, {})[t] = mc.tier_responses_ms[i]
            per_backend_tier_x.setdefault(backend, {})[t] = mc.tier_throughputs[i]
        per_backend_util[backend] = mc.utilization

        # Proxy-side WFQ wait for jobs that did NOT enter the backend.
        rate_cap = float(c_eff) / (S / 1000.0)
        demand_dict = {t: tier_demands[i] for i, t in enumerate(tier_names)}
        granted = _water_fill(rate_cap, weights, demand_dict)
        backlog = max(0.0, N - cap)
        unmet = {t: max(0.0, demand_dict[t] - granted.get(t, 0.0)) for t in tier_names}
        tot_unmet = sum(unmet.values())
        waits: dict[str, float] = {}
        for t in tier_names:
            if unmet[t] <= 1e-9 or tot_unmet <= 1e-9:
                waits[t] = 0.0
            else:
                g = granted.get(t, 0.0)
                waits[t] = (backlog * unmet[t] / tot_unmet / g * 1000.0) if g > 1e-9 else 60_000.0
        per_backend_wait[backend] = waits

    out: dict[str, dict] = {}
    for tier, test in est.tiers.items():
        slo = DEFAULT_SLOS.get(tier, TierSLO(2000.0, 0.5, 0.1))
        mean_ms = 0.0
        for backend, frac in (est.mix.get(tier) or {}).items():
            if frac <= 0:
                continue
            bknd_r = per_backend_tier_r.get(backend, {}).get(tier, 0.0)
            bknd_wait = per_backend_wait.get(backend, {}).get(tier, 0.0)
            mean_ms += frac * (bknd_wait + bknd_r)
        p99 = mean_ms * test.tail_ratio
        out[tier] = {"mean_ms": round(mean_ms, 2), "p99_ms": round(p99, 2),
                     "beta": round(_beta(p99, slo), 4)}
    return out


def score(est: Estimator, qos: bool, weights: dict[str, float], caps: dict[str, int],
          slos: dict[str, TierSLO] | None = None) -> tuple[float, dict[str, dict]]:
    """Predicted objective J + per-tier detail for one candidate (used for hysteresis too)."""
    book = slos or DEFAULT_SLOS
    pred = _predict(est, qos, weights, caps)
    j = sum(book.get(t, DEFAULT_SLOS["background"]).value * p["beta"] for t, p in pred.items())
    return j, pred


# Candidate admission caps the optimizer ranks per backend once capacity is identified.
# Includes values ABOVE the identified pool size: on a serialized backend (pool=1)
# admitting a few extra lets the volume tiers into the backend's own FIFO sooner —
# trading a little interactive protection for lower-tier throughput — which the weighted
# objective may prefer. The model (t_srv grows with cap, external WFQ backlog shrinks)
# scores that trade; the eval picks the winner.
CAP_GRID = [1, 2, 3, 4, 6, 8, 12, 16, 24, 32]


def _cap_options(est: Estimator, backend: str, budget_cap: int) -> list[int]:
    opts = {c for c in CAP_GRID if c <= budget_cap}
    c_real = est.backends[backend].capacity_est()
    if c_real:
        opts.add(min(budget_cap, c_real))          # the identified throughput knee
        opts.add(min(budget_cap, max(1, c_real * 2)))  # modest over-admit candidate
    return sorted(opts)


def solve(est: Estimator, caps: dict[str, int] | None = None,
          slos: dict[str, TierSLO] | None = None, explore_weights: bool = False,
          search_caps: bool = False, budget_cap: int = 32) -> Solution:
    """Argmax over e_MCP, per-backend admission cap, and (if explore_weights) the weight
    preset. When search_caps is False the given `caps` are held fixed (used while the
    probe still owns the caps during capacity identification). Caps are separable across
    backends in the predictor, so each is optimized independently — linear, not the cross
    product. Weights stay value-proportional by default (see the WEIGHT_PRESETS note)."""
    caps = dict(caps or {})
    presets = WEIGHT_PRESETS if explore_weights else WEIGHT_PRESETS[:1]
    j0, pred0 = score(est, False, WEIGHT_PRESETS[0], {}, slos)
    best = Solution(PlacementConfig(False, dict(WEIGHT_PRESETS[0]), dict(caps)), j0, pred0)

    active = [b for b, e in est.backends.items() if e.rate_rps > 0.05]
    for weights in presets:
        chosen = dict(caps)
        if search_caps:
            for backend in active:
                best_cap, best_j = chosen.get(backend, budget_cap), -1.0
                for cap in _cap_options(est, backend, budget_cap):
                    trial = dict(chosen); trial[backend] = cap
                    j, _ = score(est, True, weights, trial, slos)
                    if j > best_j:
                        best_cap, best_j = cap, j
                chosen[backend] = best_cap
        j, pred = score(est, True, weights, chosen, slos)
        if j > best.objective:
            best = Solution(PlacementConfig(True, dict(weights), dict(chosen)), j, pred)
    return best
