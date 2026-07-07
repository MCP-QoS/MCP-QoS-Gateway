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

Prediction, per backend station b with offered population N_b, mean service time S_b,
effective capacity c_hat_b (from the estimator; unknown -> assumed unbounded), and
admission cap c_b:

    n_adm      = min(N_b, c_b)                    jobs the proxy lets through
    T_srv(b)   = S_b * max(1, n_adm / c_hat_b)    service + INTERNAL backend queue: if
                                                  we admit past the backend's real
                                                  concurrency, the excess queues inside
                                                  the backend where tiers mix FIFO
                                                  (unprotectable by WFQ)

The station serves rate_cap = min(c_b, c_hat_b)/S_b jobs/s. WFQ approximates GPS, so
the external (proxy) queue is split by WATER-FILLING the service rate over tiers by
weight: each round, active tiers get rate_cap * w_pi / sum(w_active); tiers whose
demand (estimator's slow-decay peak rate, NOT the observed throughput — a starved
tier's throughput collapses but its demand has not) fits inside their share are
SATISFIED and wait ~only for service; the leftover rate is re-split among the rest.
Unsatisfied tiers queue: their share of the external backlog max(0, N_b - c_b) is
proportional to unmet demand, and it drains at their granted rate g_pi:

    W_pi(b) = backlog * unmet_pi / sum(unmet) / g_pi

This captures the two facts the naive "1/w conservation split" misses: a light
high-weight tier (interactive) under WFQ is effectively UN-queued regardless of the
preset, and starving a backlogged tier shows up as a real, large predicted wait. With
QoS off there is no external queue and all waiting happens FIFO inside the stack:
every tier sees S_b * max(1, N_b / c_hat_b).

Per-tier end-to-end mean = mix-weighted sum over backends; predicted p99 = tail ratio
gamma_pi (estimator) times the mean; beta_hat_pi = smooth sigmoid of the p99 margin
against the tier's SLO target. This is deliberately a RANKING model — coarse but
monotone in the decisions that matter (where waiting happens and who absorbs it);
absolute accuracy lives in the validated queueing model (Phase 3 / Gate G3).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from control.estimator import Estimator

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
# Ranking COUNTERFACTUAL weight settings on a saturated closed loop needs the
# multi-class closed-network model (P6): the observed per-tier rates are throughput
# shares, not demands, so a static-window heuristic systematically mis-scores what a
# different weight split would do to the backlogged tiers. Until then the controller
# optimizes what it can identify — enforcement placement and per-backend capacity —
# and weight exploration stays behind an explicit flag (see solve(explore_weights=)).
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
    """Per-tier predicted {mean_ms, p99_ms, beta} under candidate (qos, weights, caps)."""
    # Per-backend station model, shared across tiers.
    per_backend_wait: dict[str, dict[str, float]] = {}   # backend -> tier -> wait_ms
    per_backend_srv: dict[str, float] = {}               # backend -> service(+internal) ms
    for backend, b in est.backends.items():
        S = b.service_ms or b.mean_server_ms or 1.0
        c_real = float(b.capacity_est() or 1e9)          # unknown -> effectively unbounded
        N = max(b.population, 0.0)
        demand = {t: te.demand_rps * (est.mix.get(t) or {}).get(backend, 0.0)
                  for t, te in est.tiers.items()}
        if not qos:
            # No admission gate: all N jobs pile into the backend FIFO, tiers mixed.
            fifo = S * max(1.0, N / c_real)
            per_backend_srv[backend] = fifo
            per_backend_wait[backend] = {t: 0.0 for t in demand}
            continue
        cap = float(caps.get(backend, 32))
        n_adm = min(N, cap)
        per_backend_srv[backend] = S * max(1.0, n_adm / c_real)
        rate_cap = max(1.0, min(cap, c_real)) / (S / 1000.0)  # jobs/s through the station
        granted = _water_fill(rate_cap, weights, demand)
        backlog = max(0.0, N - cap)
        unmet = {t: max(0.0, demand[t] - granted.get(t, 0.0)) for t in demand}
        tot_unmet = sum(unmet.values())
        waits: dict[str, float] = {}
        for t in demand:
            if unmet[t] <= 1e-9 or tot_unmet <= 1e-9:
                waits[t] = 0.0
            else:
                g = granted.get(t, 0.0)
                waits[t] = (backlog * unmet[t] / tot_unmet / g * 1000.0) if g > 1e-9 else 60_000.0
        per_backend_wait[backend] = waits

    out: dict[str, dict] = {}
    for tier, test in est.tiers.items():
        slo = DEFAULT_SLOS.get(tier, TierSLO(2000.0, 0.5, 0.1))
        mean_ms = sum(frac * (per_backend_wait.get(backend, {}).get(tier, 0.0)
                              + per_backend_srv.get(backend, 0.0))
                      for backend, frac in (est.mix.get(tier) or {}).items() if frac > 0)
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
