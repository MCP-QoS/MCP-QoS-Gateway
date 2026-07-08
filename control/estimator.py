"""
Online estimator (C-D, Phase 4) — turns the proxy's telemetry window into the model
inputs the placement optimizer needs.

Consumes GET /control/state payloads (per-tier and per-backend aggregates over the last
few seconds) once per control interval and maintains:

  * per-tier arrival rate lambda_pi and tail ratio gamma_pi = p99/mean (EWMA) — used to
    turn the model's predicted MEAN latency into a predicted p99 for SLO scoring;

  * per-backend mean service time S_b — EWMA of mean server_exec_ms. server_exec_ms at
    the reference server INCLUDES its internal queue (pool-acquire wait), so this is
    the true service time only while the admission cap is at or below the backend's
    real concurrency; the controller's capacity probing (below) drives the system into
    exactly that region, where the estimate self-corrects;

  * per-backend throughput-vs-cap table X(cap) — the identification signal for the
    EFFECTIVE capacity c_hat_b. A single operating point cannot separate capacity from
    service time: an over-admitted saturated station degenerately satisfies the
    utilization law c = X * S_observed at c = cap, because the internal queue inflates
    S_observed by exactly cap/c_real. But a work-conserving station under saturation
    has X(cap) = min(cap, c_real)/S — flat in cap above c_real, linear below — so
    c_hat_b is the SMALLEST cap whose observed throughput matches the best observed
    throughput. The controller supplies the exploration by probing caps downward; this
    table does the identification;

  * per-backend offered population N_b — read directly off the admission gate
    (waiting + in_flight), EWMA-smoothed; falls back to Little's law (lambda x sojourn)
    when enforcement is off and no gate exists;

  * a change-point flag (z-score mean-shift on total arrival rate and backend service
    time) that lets the controller override its dwell timer on regime change (C-D).

Pure Python, no deps: EWMA + Welford-style EW variance. The heavier change-point
machinery (`ruptures`) is only warranted for the P6 shift experiments.
"""
from __future__ import annotations

from dataclasses import dataclass, field


def _ewma(old: float | None, new: float, alpha: float) -> float:
    return new if old is None else (1 - alpha) * old + alpha * new


@dataclass
class TierEstimate:
    rate_rps: float = 0.0
    demand_rps: float = 0.0          # slow-decay peak rate: a STARVED tier's observed
                                     # throughput collapses, but its demand has not —
                                     # the optimizer must not mistake starvation for
                                     # satisfaction, so demand tracks the recent peak
    mean_ms: float = 0.0
    p99_ms: float = 0.0
    mean_queue_ms: float = 0.0
    tail_ratio: float = 3.0          # gamma = p99/mean, clamped to [1.5, 6]
    ok_frac: float = 1.0


@dataclass
class BackendEstimate:
    rate_rps: float = 0.0            # completions/s = throughput X at the current cap
    service_ms: float | None = None  # mean per-call service time (valid at cap <= c_real)
    mean_server_ms: float = 0.0      # raw observed (includes internal queue if any)
    mean_queue_ms: float = 0.0       # proxy-side WFQ wait for calls to this backend
    population: float = 0.0          # N_b: jobs at the proxy gate + in flight
    saturated: bool = False          # sticky: see _sat_streak
    _sat_streak: int = 0             # rises fast on backpressure, decays slowly, so one
                                     # quiet telemetry window can't flicker the probe
    cap_seen: int | None = None      # gate capacity during the last window
    _cap_streak: int = 0             # consecutive updates at the same cap: X(cap) is
                                     # only recorded once the cap has been stable for a
                                     # full telemetry window, otherwise the reading
                                     # mixes two cap levels (drain transients observed)
    _seen: int = 0                   # traffic windows observed: X is not recorded during
                                     # the first few (the startup ramp's completion mix is
                                     # biased toward short calls, which once recorded a
                                     # spuriously HIGH X at the budget cap and made the
                                     # whole descent settle wide open)
    xput_by_cap: dict[int, float] = field(default_factory=dict)  # cap -> EWMA X

    def capacity_est(self) -> int | None:
        """Walk the probed caps downward pairwise: keep descending while throughput
        holds (>= 80% of the previous level's), stop at the first real drop. Pairwise
        comparison — NOT against the global max — because entries measured at a
        different load level (e.g. the warmup burst at the budget cap) go stale and a
        single old spike must not mask a genuinely flat chain. Window-to-window noise
        is ~±15%; a genuine drop below c_real scales X ~linearly, far past 20%."""
        if not self.xput_by_cap:
            return None
        chain = sorted(self.xput_by_cap, reverse=True)
        c_hat = chain[0]
        for c in chain[1:]:
            if self.xput_by_cap[c] >= 0.80 * self.xput_by_cap[c_hat]:
                c_hat = c
            else:
                break
        return c_hat


@dataclass
class _Drift:
    """EW mean/variance tracker with a z-score change-point flag."""
    mean: float | None = None
    var: float = 0.0
    alpha: float = 0.1

    def update(self, x: float) -> bool:
        if self.mean is None:
            self.mean, self.var = x, 0.0
            return False
        sigma = max(self.var ** 0.5, 0.05 * abs(self.mean) + 1e-6)
        changed = abs(x - self.mean) > 3.0 * sigma
        d = x - self.mean
        self.mean += self.alpha * d
        self.var = (1 - self.alpha) * (self.var + self.alpha * d * d)
        return changed


@dataclass
class Estimator:
    alpha: float = 0.35                 # EWMA for rates/latencies (control interval scale)
    tiers: dict[str, TierEstimate] = field(default_factory=dict)
    backends: dict[str, BackendEstimate] = field(default_factory=dict)
    mix: dict[str, dict[str, float]] = field(default_factory=dict)  # tier -> backend -> frac
    regime_change: bool = False
    svc_drift: bool = False
    _rate_drift: _Drift = field(default_factory=_Drift)
    _svc_drift: dict[str, _Drift] = field(default_factory=dict)

    def update(self, state: dict) -> None:
        """Fold one /control/state payload into the running estimates."""
        gates = (state.get("config") or {}).get("gates") or {}
        qos_on = bool((state.get("config") or {}).get("qos_enabled"))
        total_rate = 0.0
        svc_changed = False

        for tier, t in (state.get("per_tier") or {}).items():
            est = self.tiers.setdefault(tier, TierEstimate())
            est.rate_rps = _ewma(est.rate_rps or None, t["rate_rps"], self.alpha)
            est.demand_rps = max(t["rate_rps"], est.demand_rps * 0.98)  # peak, slow decay
            est.mean_ms = _ewma(est.mean_ms or None, t["mean_ms"], self.alpha)
            est.p99_ms = _ewma(est.p99_ms or None, t["p99_ms"], self.alpha)
            est.mean_queue_ms = _ewma(est.mean_queue_ms or None, t.get("mean_queue_ms", 0.0),
                                      self.alpha)
            est.ok_frac = _ewma(est.ok_frac, t["ok_frac"], self.alpha)
            if t["mean_ms"] > 0:
                ratio = max(1.5, min(6.0, t["p99_ms"] / t["mean_ms"]))
                est.tail_ratio = _ewma(est.tail_ratio, ratio, self.alpha)
            total_rate += t["rate_rps"]

        for backend, b in (state.get("per_backend") or {}).items():
            est = self.backends.setdefault(backend, BackendEstimate())
            est.rate_rps = _ewma(est.rate_rps or None, b["rate_rps"], self.alpha)
            est.mean_server_ms = _ewma(est.mean_server_ms or None, b["mean_server_ms"], self.alpha)
            est.mean_queue_ms = _ewma(est.mean_queue_ms or None, b.get("mean_queue_ms", 0.0), self.alpha)
            # Service-time FLOOR (not the mean): ratchet down to the lowest per-call server
            # time seen (min over the window), climb only very slowly. The min catches a
            # near-uncontended call even under load; the MEAN is inflated by the backend's
            # internal queue, so tracking the mean here would blind the saturation test
            # (a value can't exceed 1.5x itself) — the bug that let a wide-open gate read as
            # "not saturated" while requests piled up inside the backend. A capacity shift
            # adds queueing but not per-call service, so the floor holds across it.
            obs_floor = max(0.1, min(b.get("min_server_ms", b["mean_server_ms"]), b["mean_server_ms"]))
            if est.service_ms is None or obs_floor < est.service_ms:
                est.service_ms = obs_floor
            else:
                est.service_ms = _ewma(est.service_ms, obs_floor, 0.02)

            gate = gates.get(backend) or {}
            waiting = gate.get("waiting", 0)
            in_flight = gate.get("in_flight", 0)
            cap = gate.get("capacity")
            est._cap_streak = est._cap_streak + 1 if cap == est.cap_seen else 0
            est.cap_seen = cap
            # Over-admission shows up as backend-internal queueing: the mean per-call server
            # time runs well above the uncontended floor. This fires even at a wide-open gate
            # (where `waiting` is 0 because the queue is inside the backend, not the proxy).
            # BOTH a relative (>1.5x) AND an absolute (>15ms) gap are required: on a fast
            # backend (fs file_read, ~5ms) the natural min/mean spread trips a pure 1.5x test,
            # which made the probe throttle a lightly loaded fast station to cap 1 and hurt
            # the tiers using it. Real over-admission adds far more than 15ms of queueing.
            floor = est.service_ms or 0
            internal_queueing = floor > 0 and b["mean_server_ms"] > 1.5 * floor \
                and (b["mean_server_ms"] - floor) > 15.0
            raw_sat = waiting > 0 or internal_queueing
            # Sticky saturation: the probe must not bounce back to idle because one
            # telemetry window happened to catch a momentarily drained gate.
            est._sat_streak = min(6, est._sat_streak + 2) if raw_sat \
                else max(0, est._sat_streak - 1)
            est.saturated = est._sat_streak > 0

            # Identification table: throughput observed at this cap level. Record only when
            # the gate is (a) under backpressure — an idle station says nothing about
            # capacity — and (b) NOT still draining after a cap decrease. Right after the
            # cap drops, in_flight sits ABOVE the new cap and completions keep flowing at
            # the old rate, so X reads spuriously HIGH at the lower cap and the descent
            # sails past the real capacity (observed: settled at cap 2 when it should stop
            # at 8). Requiring in_flight <= cap excludes that transient physically — far more
            # reliable than the time-based streak guard alone, which the slow_api backend's
            # long drain (8 x 80ms) outlasted.
            est._seen += 1
            if qos_on and cap is not None and est._cap_streak >= 2 and est._seen >= 5 \
                    and in_flight <= cap and (waiting > 0 or in_flight >= cap):
                est.xput_by_cap[cap] = _ewma(est.xput_by_cap.get(cap), b["rate_rps"], 0.5)

            # Offered population: gate queue + in-flight when enforcement is on,
            # Little's law over the observed sojourn otherwise.
            if qos_on and gate:
                n_obs = waiting + in_flight
            else:
                sojourn_ms = b.get("mean_queue_ms", 0.0) + b["mean_exec_ms"]
                n_obs = b["rate_rps"] * sojourn_ms / 1000.0
            est.population = _ewma(est.population or None, float(n_obs), self.alpha)

            drift = self._svc_drift.setdefault(backend, _Drift())
            svc_changed = drift.update(b["mean_server_ms"]) or svc_changed

        for tier, per_backend in (state.get("mix") or {}).items():
            n = sum(per_backend.values()) or 1
            slot = self.mix.setdefault(tier, {})
            for backend, cnt in per_backend.items():
                slot[backend] = _ewma(slot.get(backend), cnt / n, self.alpha)

        # Regime change = DEMAND-side shift only. Service-time drift is tracked (svc
        # drift feeds the snapshot) but must not reset identification: observed service
        # inflates and deflates with our own admission decisions while a queue builds,
        # and mistaking that self-inflicted congestion for a regime change restarts the
        # capacity probe forever (observed before this guard was added).
        rate_changed = self._rate_drift.update(total_rate)
        self.svc_drift = svc_changed
        self.regime_change = rate_changed

    def snapshot(self) -> dict:
        """JSON-serializable view for the controller log."""
        return {
            "tiers": {k: vars(v) for k, v in self.tiers.items()},
            "backends": {k: {**vars(v), "capacity_est": v.capacity_est()}
                         for k, v in self.backends.items()},
            "mix": self.mix,
            "regime_change": self.regime_change,
        }
