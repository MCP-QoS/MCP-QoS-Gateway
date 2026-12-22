"""
QoS Placement Controller — QPC (C-A, the headline contribution) — Phase 4.

Receding-horizon control loop over the data plane:

    every interval T:
        1. observe    GET /control/state        (rolling telemetry window)
        2. estimate   Estimator.update()        (lambda_pi, S_b, X(cap), N_b, drift)
        3. identify   capacity probing          (per-backend admission caps c_b)
        4. optimize   optimizer.solve()         (argmax over e_MCP, w_pi given c_b)
        5. actuate    POST /control/config      (qos_enabled, WFQ weights, caps)

Capacity identification (step 3) is deliberately separated from optimization (step 4):
a backend's effective concurrency is UNIDENTIFIABLE from one operating point — an
over-admitted saturated station satisfies the utilization law c = X*S_obs degenerately
at c = cap, because its internal queue inflates S_obs by exactly cap/c_real. So the
controller PROBES: while a backend is saturated it steps the cap down (cap // 4); a
work-conserving station keeps throughput X flat while cap >= c_real and X collapses
once cap < c_real, so the smallest cap with undiminished X (estimator's X(cap) table)
IS the effective capacity, and the probe settles there. Unsaturated backends get the
budget cap (no reason to throttle). A regime change (estimator's change-point flag)
clears the identification table and restarts the probe.

Stability discipline (plan section 7.4 — don't oscillate the placement):
  * hysteresis  — the (e_MCP, w_pi) decision only changes when its predicted objective
    beats the incumbent's (scored under the SAME estimates) by more than EPSILON;
  * min dwell   — probe steps and placement changes hold for DWELL intervals,
    EXCEPT when the change-point flag fires (regime change overrides dwell, C-D);
  * safe fallback — if the proxy is unreachable or telemetry is empty for
    FALLBACK_AFTER consecutive intervals, re-apply the last-known-good config.

The k8s replica actuator (K) is carried in the config but not actuated locally; on a
cluster it maps to a Deployment scale call whose delay is modeled as extra dwell.

Run (proxy must be up):
    python -m control.qpc_controller --proxy http://127.0.0.1:8010 --interval 1.0
Writes one JSON line per interval to --log (default results/scratch/qpc_log.jsonl).
"""
from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

import httpx

from mcpqos.control import optimizer
from mcpqos.control.estimator import Estimator


# Knee-detection tolerance: settle when a level's throughput drops below this fraction of the
# nearest lossless level above. Wide (0.65) to absorb ±20-30% ramp/mix noise. Env-overridable
# for the sensitivity study (Section 6, RQ8) that shows identification is robust across it.
KNEE_RATIO = float(os.environ.get("QOS_KNEE_RATIO", "0.65"))

# Capacity-shift detection in the settled phase must be robust to throughput noise: only a
# LARGE, SUSTAINED deviation from the anchor is a real shift, not run-to-run jitter. Too
# sensitive a detector false-fires and triggers a spurious re-probe that floods the backend and
# inflates the interactive tail (the transient that dominated early RQ4 variance). Threshold
# 0.40 (a real cut is >=50%; RQ6 cuts 8->2, a 75% drop) over a 5-interval streak.
SHIFT_RATIO = float(os.environ.get("QOS_SHIFT_RATIO", "0.40"))
SHIFT_STREAK = int(os.environ.get("QOS_SHIFT_STREAK", "5"))

# Persistence: how often to save probe state (intervals) and max age to load (seconds).
_SAVE_EVERY = int(os.environ.get("QOS_PROBE_SAVE_EVERY", "5"))
_MAX_STATE_AGE = float(os.environ.get("QOS_PROBE_MAX_STATE_AGE", "300"))  # 5 min
_STATE_DIR = Path(os.environ.get("MCPQOS_STATE_DIR", str(Path.home() / ".mcpqos")))
_STATE_FILE = _STATE_DIR / "probe_state.json"


class _Probe:
    """Per-backend capacity identification state machine."""

    def __init__(self, budget_cap: int, dwell: int) -> None:
        self.budget = budget_cap
        self.dwell = dwell
        self.cap = budget_cap
        self.phase = "idle"          # idle | down | settled
        self.age = 0                 # intervals at the current cap
        self.settled_x: float | None = None   # throughput anchor at the settled cap (C-D)
        self._shift_streak = 0       # consecutive settled intervals X deviates from anchor
        self.reidentified = False    # set the interval a capacity shift forces a re-probe

    def snapshot(self) -> dict:
        """Serialize probe state for persistence (excludes transient streak)."""
        return {
            "phase": self.phase,
            "cap": self.cap,
            "settled_x": self.settled_x,
        }

    def restore(self, data: dict) -> None:
        """Restore probe state from a snapshot (loaded from disk)."""
        self.phase = data.get("phase", "idle")
        self.cap = data.get("cap", self.budget)
        self.settled_x = data.get("settled_x")
        self.age = 0

    def step(self, saturated: bool, est_backend) -> int:
        self.age += 1
        self.reidentified = False
        if not saturated:
            # No backpressure: never throttle. Keep the table; demand may return.
            if self.phase != "idle" and self.age >= self.dwell:
                self.phase, self.cap, self.age = "idle", self.budget, 0
            return self.cap
        if self.phase == "idle":
            self.phase, self.age = "down", 0
            return self.cap
        if self.age < self.dwell:
            return self.cap                      # let X(cap) accumulate at this level
        if self.phase == "down":
            # Descend through the cap grid, waiting at each level until its throughput
            # X(cap) is actually recorded (on a slow backend the reading lands a couple of
            # intervals after the cap changes — deciding from an empty table sails past the
            # real capacity). The overshoot test is PAIRWISE against the nearest recorded
            # level above, with a wide 0.65 tolerance: between-level readings differ by
            # ramp/mix noise (~±20-30% observed), while a genuine overshoot cuts X roughly
            # linearly (cap 2 on a pool of 8 -> ~25%), far below the line. On a decisive
            # drop, settle one step back up — the smallest lossless cap.
            x = est_backend.xput_by_cap
            if self.cap not in x:
                # Not recorded yet. Either it needs more intervals, or this cap is ABOVE
                # the offered load so the gate never binds and X will never record here —
                # descend to find a binding level.
                if self.age >= 2 * self.dwell and self.cap > 1:
                    self.cap = max(1, self.cap // 4)
                    self.age = 0
                return self.cap
            above = [c for c in x if c > self.cap]
            prev = min(above) if above else None
            if prev is not None and x[prev] > 0 and x[self.cap] < KNEE_RATIO * x[prev]:
                self.cap = prev                      # decisive drop: prev was lossless
                self.phase, self.age = "settled", 0
                self.settled_x = x.get(self.cap)
            elif self.cap <= 1:
                self.phase, self.age = "settled", 0  # floor: a serialized backend
                self.settled_x = x.get(self.cap)
            else:
                self.cap = max(1, self.cap // 4)     # still lossless: probe lower
                self.age = 0
            return self.cap
        # settled: mostly frozen (re-chasing the estimate every interval oscillated the
        # cap on noise), BUT watch for a CAPACITY SHIFT — the adaptation the stretch phase
        # is about (C-D). The settled cap's throughput is the identification anchor; a
        # persistent deviation means the backend's real concurrency changed (a rate limit
        # tightened, a replica died, a neighbour freed up) even though DEMAND did not, so
        # the demand-side change-point flag would miss it. On a confirmed deviation, clear
        # the stale X(cap) table and re-identify from scratch.
        cur = est_backend.xput_by_cap.get(self.cap)
        if self.settled_x and self.settled_x > 0 and cur:
            if abs(cur - self.settled_x) > SHIFT_RATIO * self.settled_x:
                self._shift_streak += 1
            else:
                self._shift_streak = 0
            if self._shift_streak >= SHIFT_STREAK:
                # Confirmed shift: re-identify, but WARM-START from just above the old cap
                # rather than the full budget. A cold reset to budget re-floods the backend on
                # every re-probe (the interactive-tail transient that dominated early RQ4
                # variance); the new capacity is almost always near the old one, so descending
                # from 2x the old cap converges without over-admitting. Clears the stale table.
                est_backend.xput_by_cap.clear()
                warm = max(2, min(self.budget, self.cap * 2))
                self.cap, self.phase, self.age = warm, "down", 0
                self.settled_x, self._shift_streak = None, 0
                self.reidentified = True
        return self.cap

    def reset(self) -> None:
        self.cap, self.phase, self.age = self.budget, "idle", 0
        self.settled_x, self._shift_streak = None, 0


# ── persistence ────────────────────────────────────────────────────────────────
# The probe's xput_by_cap table and phase/cap state are saved to disk periodically
# so the next controller incarnation can WARM-START from the last-known good
# identification instead of descending from the full budget cap (paper limitation #7).
# State older than _MAX_STATE_AGE seconds is discarded (the backend may have changed).

def _load_probe_state() -> dict | None:
    """Load persisted probe state from disk, or None if absent/stale/invalid."""
    try:
        raw = _STATE_FILE.read_text()
        data = json.loads(raw)
        ts = data.get("ts", 0)
        if time.time() - ts > _MAX_STATE_AGE:
            return None
        if "probes" not in data or "xput_by_cap" not in data:
            return None
        return data
    except (OSError, json.JSONDecodeError, KeyError):
        return None


def _save_probe_state(probes: dict[str, _Probe], est: Estimator) -> None:
    """Persist probe state and xput_by_cap tables to disk."""
    data = {
        "ts": time.time(),
        "probes": {name: p.snapshot() for name, p in probes.items()},
        "xput_by_cap": {
            name: {str(k): v for k, v in b.xput_by_cap.items()}
            for name, b in est.backends.items()
        },
    }
    _STATE_DIR.mkdir(parents=True, exist_ok=True)
    _STATE_FILE.write_text(json.dumps(data))


def run(proxy: str, interval: float, epsilon: float, dwell: int, budget_cap: int,
        duration: float, log_path: str, window_s: float, fallback_after: int = 5,
        explore_weights: bool = False, warm_start: bool = True,
        apply_model_caps: bool = False) -> None:
    est = Estimator()
    os.makedirs(os.path.dirname(log_path) or ".", exist_ok=True)
    log = open(log_path, "a", buffering=1)

    probes: dict[str, _Probe] = {}
    placement: tuple | None = None       # (qos_enabled, sorted weights, sorted caps)
    weights = dict(optimizer.WEIGHT_PRESETS[0])
    caps: dict[str, int] = {}
    qos_enabled = True
    last_payload: dict | None = None
    dwell_left = 0
    misses = 0
    intervals_since_save = 0
    t_end = time.time() + duration if duration > 0 else float("inf")

    # Warm start: load persisted probe state if available and recent. Experiments disable
    # it (--no-warm-start) so a run never inherits a previous run's identification — that
    # would both couple reps and give the probe the foreknowledge the evaluation denies it.
    saved = _load_probe_state() if warm_start else None
    if saved is not None:
        for name, p_data in saved["probes"].items():
            probe = _Probe(budget_cap, dwell)
            probe.restore(p_data)
            probes[name] = probe
        for name, x_data in saved.get("xput_by_cap", {}).items():
            # Probe state was saved; the estimator will create BackendEstimate on first
            # update, but we need to pre-populate xput_by_cap. Store temporarily and
            # merge when the estimator first sees this backend.
            if name not in est.backends:
                from mcpqos.control.estimator import BackendEstimate
                est.backends[name] = BackendEstimate()
            est.backends[name].xput_by_cap = {int(k): v for k, v in x_data.items()}

    with httpx.Client(timeout=httpx.Timeout(5.0)) as client:
        while time.time() < t_end:
            t0 = time.time()
            record: dict = {"ts": round(t0, 3)}
            try:
                state = client.get(f"{proxy}/control/state",
                                   params={"window_s": window_s}).json()
            except Exception as e:  # noqa: BLE001 -- proxy down: fall back, keep looping
                misses += 1
                record["error"] = f"state: {e}"
                if misses >= fallback_after and last_payload is not None:
                    try:
                        client.post(f"{proxy}/control/config", json=last_payload)
                        record["action"] = "fallback_reapplied"
                        misses = 0
                    except Exception:  # noqa: BLE001
                        pass
                log.write(json.dumps(record) + "\n")
                time.sleep(max(0.0, interval - (time.time() - t0)))
                continue

            if not state.get("per_tier"):
                log.write(json.dumps({**record, "idle": True}) + "\n")
                time.sleep(max(0.0, interval - (time.time() - t0)))
                continue
            misses = 0

            est.update(state)
            if est.regime_change:
                # Old X(cap) observations describe the old regime: re-identify.
                for b in est.backends.values():
                    b.xput_by_cap.clear()
                for p in probes.values():
                    p.reset()
                dwell_left = 0
                record["regime_change"] = True
                # Invalidate persisted state so a restart doesn't load stale data.
                try:
                    _STATE_FILE.unlink(missing_ok=True)
                except OSError:
                    pass

            # 3. capacity identification. The probe sweeps the admission cap DOWN to
            # observe throughput X(cap) and locate the backend's real concurrency. While
            # it sweeps, the probe OWNS the cap (that sweep IS the exploration) and the
            # placement is frozen with enforcement on; the estimates produced meanwhile
            # (service time inflated by transient congestion) are exactly the ones the
            # optimizer must not act on yet.
            probe_caps: dict[str, int] = {}
            for backend, b_est in est.backends.items():
                probe = probes.setdefault(backend, _Probe(budget_cap, dwell))
                probe_caps[backend] = probe.step(b_est.saturated, b_est)
            identifying = any(p.phase == "down" for p in probes.values())
            any_saturated = any(b.saturated for b in est.backends.values())
            record["probe"] = {b: {"phase": p.phase, "cap": p.cap} for b, p in probes.items()}
            shifted = [b for b, p in probes.items() if p.reidentified]
            if shifted:
                # A capacity shift was detected on these backends; the probe cleared its
                # table and is re-identifying. Break dwell so the new cap applies promptly.
                dwell_left = 0
                record["capacity_shift"] = shifted

            # 4. placement decision. The probe owns the admission cap: it settles at the
            # backend's identified concurrency (the throughput knee), which moves the
            # unprotectable internal FIFO queue out to the WFQ-ordered proxy so the
            # latency-critical tier is protected. The optimizer decides enforcement
            # on/off (and, behind a flag, weights). The multi-class closed-network MVA
            # (Tier 2.1) now correctly scores the volume tiers' gain from a larger gate
            # against the interactive tier's protection, so model-driven cap search is
            # enabled by default when the probe has settled.
            probe_settled = all(p.phase == "settled" for p in probes.values())
            sol = optimizer.solve(est, caps=probe_caps, explore_weights=explore_weights,
                                  search_caps=probe_settled, budget_cap=budget_cap)
            record["estimates"] = est.snapshot()
            record["proposal"] = {"qos": sol.config.qos_enabled, "weights": sol.config.weights,
                                  "caps": sol.config.caps, "objective": round(sol.objective, 4),
                                  "predicted": sol.predicted}

            # The probe OWNS the admission caps — during the sweep AND after it settles (a
            # freshly-settled cap must be pushed, else the last probed level stays applied).
            # The model-driven cap search above is LOGGED ("proposal") but, by default, not
            # actuated: every published QPC result was produced with probe-owned caps.
            # --apply-model-caps opts in to actuating the optimizer's caps once settled.
            caps = dict(probe_caps)
            if apply_model_caps and probe_settled:
                caps.update({b: int(c) for b, c in sol.config.caps.items() if b in caps})
                record["model_caps_applied"] = True

            j_now, _ = optimizer.score(est, qos_enabled, weights, caps)
            record["incumbent_objective"] = round(j_now, 4)
            proposed = (sol.config.qos_enabled, tuple(sorted(sol.config.weights.items())))
            if identifying or (any_saturated and not qos_enabled):
                # Gates are load-bearing while any managed backend is contended (and are the
                # probe's measurement instrument): keep enforcement on.
                qos_enabled = True
                record["identifying"] = identifying
            elif dwell_left <= 0 and proposed != placement and sol.objective > j_now + epsilon:
                qos_enabled, weights = (sol.config.qos_enabled or any_saturated), dict(sol.config.weights)
                placement = proposed
                dwell_left = dwell
                record["placement_changed"] = True
            else:
                dwell_left = max(0, dwell_left - 1)

            # 5. actuate.
            payload = {"qos_enabled": qos_enabled, "weights": weights, "caps": caps}
            try:
                client.post(f"{proxy}/control/config", json=payload)
                last_payload = payload
                record["applied"] = payload
            except Exception as e:  # noqa: BLE001
                record["error"] = f"actuate: {e}"

            log.write(json.dumps(record) + "\n")
            # Periodically persist probe state for warm start on next incarnation.
            intervals_since_save += 1
            if warm_start and intervals_since_save >= _SAVE_EVERY:
                _save_probe_state(probes, est)
                intervals_since_save = 0
            time.sleep(max(0.0, interval - (time.time() - t0)))
    # Save on exit so the next controller can warm-start from the last settled state.
    if warm_start:
        _save_probe_state(probes, est)
    log.close()


def main() -> None:
    p = argparse.ArgumentParser(description="QoS Placement Controller (Phase 4, C-A)")
    p.add_argument("--proxy", default="http://127.0.0.1:8010")
    p.add_argument("--interval", type=float, default=1.0, help="control interval seconds")
    p.add_argument("--window", type=float, default=2.0, help="telemetry window seconds")
    p.add_argument("--epsilon", type=float, default=0.05,
                   help="hysteresis: min predicted-objective improvement to re-place")
    p.add_argument("--dwell", type=int, default=3,
                   help="min intervals between changes / per probe step")
    p.add_argument("--budget-cap", type=int, default=32, help="max admission cap per backend")
    p.add_argument("--duration", type=float, default=0.0, help="seconds to run (0 = forever)")
    p.add_argument("--log", default="results/scratch/qpc_log.jsonl")
    p.add_argument("--explore-weights", action="store_true",
                   help="also search weight presets (experimental; see optimizer note)")
    p.add_argument("--no-warm-start", action="store_true",
                   help="neither load nor save persisted probe state (use for experiments)")
    p.add_argument("--apply-model-caps", action="store_true",
                   help="actuate the optimizer's model-chosen caps once the probe settles "
                        "(default: probe-owned caps, as in all published results)")
    a = p.parse_args()
    run(a.proxy, a.interval, a.epsilon, a.dwell, a.budget_cap, a.duration, a.log, a.window,
        explore_weights=a.explore_weights, warm_start=not a.no_warm_start,
        apply_model_caps=a.apply_model_caps)


if __name__ == "__main__":
    main()
