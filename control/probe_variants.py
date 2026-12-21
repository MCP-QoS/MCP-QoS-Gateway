"""
E16 capacity-identification probe variants (docs/21, frozen; constants from Amendment 1).

  V1   BisectProbe      coarse ``cap // 4`` descent exactly as QPC v1 until a decisive drop,
                        then integer bisection inside the bracket (docs/21 §12.1).
  V2-D ModelProbe       descending geometric schedule, hinge-model fit, bootstrap interval,
                        operate at the 25th percentile of the knee (docs/21 §12.2).
  V2-A ModelProbe       the same identifier on an ascending schedule from cap 2 (§12.3).

These classes are drop-in replacements for ``control.qpc_controller._Probe``: they expose the same
surface the control loop uses (``step``, ``reset``, ``snapshot``, ``restore`` and the attributes
``cap``, ``phase``, ``settled_x``, ``reidentified``). QPC v1 (V0) is NOT modified; the entry point
``control.qpc_variants`` swaps the class in at run time. ``phase == "down"`` means "exploring" for
every variant, because the control loop keeps enforcement on while any probe is in that phase.

Capacity-shift handling (settled-phase anchor deviation and re-identification) deliberately reuses
QPC v1's constants so that recovery-time differences come from the identifier, not the detector.
"""
from __future__ import annotations

import json
import os
import statistics
import time

import numpy as np

from control import qpc_controller as _v0

BISECT_RATIO = 0.85            # X(mid) >= 0.85 * plateau  =>  "lossless" (docs/21 §12.1)
DESC_LEVELS = [32, 24, 18, 14, 10, 8, 6, 5, 4, 3, 2, 1]     # docs/21 §12.2
STOP_RATIO = 0.80              # descending stop: two consecutive levels below 0.8 * plateau
ASC_GROWTH = 1.5               # ascending step factor (minimum +1)
ASC_GAIN = 1.15                # ascending: keep going while X grows by >= 15%
ASC_CONFIRM = 2                # extra levels probed after the first non-growing level
START_ASC = 2
QUANTILE = 25.0                # operating cap = round(25th percentile of bootstrap knees)
N_BOOT = 500
R2_MIN = 0.8
WIDTH_MAX = 0.5                # 95% interval width must be <= 0.5 * knee
MIN_DISTINCT = 4
SAMPLES_PER_LEVEL = 3


def _emit(event: dict) -> None:
    """Append one JSON line to $E16_PROBE_LOG when set.

    The unmodified QPC control loop only logs each probe's phase and cap, so identification
    summaries (fit quality, interval, fallback) and shift detections would otherwise be lost.
    """
    path = os.environ.get("E16_PROBE_LOG")
    if not path:
        return
    try:
        with open(path, "a") as fh:
            fh.write(json.dumps({"t": time.time(), **event}, default=float) + "\n")
    except OSError:
        pass


# ── model: X(c) = Xmax * min(c, k) / k  ──────────────────────────────────────────────

def fit_hinge(caps: list[float], xs: list[float], max_k: float) -> tuple[float, float, float]:
    """Profile least squares for the hinge model. Returns (k, xmax, r2).

    For a fixed knee k the optimal Xmax is closed-form, so the knee is found by an exhaustive scan
    over a 0.25-slot grid; ties go to the smallest k. Deterministic, no optimiser tolerances.
    """
    c = np.asarray(caps, float)
    x = np.asarray(xs, float)
    ks = np.arange(1.0, max(max_k, float(c.max())) + 1e-9, 0.25)
    g = np.minimum(c[None, :], ks[:, None]) / ks[:, None]
    denom = (g * g).sum(axis=1)
    xmax = (g * x[None, :]).sum(axis=1) / np.where(denom > 0, denom, 1.0)
    sse = ((x[None, :] - xmax[:, None] * g) ** 2).sum(axis=1)
    j = int(np.argmin(sse))
    sst = float(((x - x.mean()) ** 2).sum())
    r2 = 1.0 - float(sse[j]) / sst if sst > 0 else 0.0
    return float(ks[j]), float(xmax[j]), r2


def identify_knee(obs: dict[int, list[float]], max_k: float, rng: np.random.Generator,
                  n_boot: int = N_BOOT) -> dict:
    """Fit the hinge model to per-level observations and bootstrap the knee.

    Returns a dict with ``ok`` (fit usable), ``cap`` (operating cap), ``k`` (point knee),
    ``q25``, ``lo``/``hi`` (95% bootstrap interval), ``r2`` and, when not ok, ``reason``.
    """
    caps = sorted(obs)
    pts = [statistics.median(obs[c]) for c in caps]
    k, _xmax, r2 = fit_hinge(caps, pts, max_k)
    out = {"ok": False, "k": k, "r2": r2, "n_levels": len(caps)}
    ramp = sum(1 for c in caps if c < k)
    plateau = sum(1 for c in caps if c >= k)
    if len(caps) < MIN_DISTINCT:
        out["reason"] = "too_few_levels"
        return out
    if ramp < 1:
        out["reason"] = "no_ramp_points"      # knee unidentifiable: every level is on the plateau
        return out
    if plateau < 2:
        out["reason"] = "too_few_plateau_points"
        return out
    if r2 < R2_MIN:
        out["reason"] = "poor_fit"
        return out
    ks = []
    for _ in range(n_boot):
        bp = [statistics.median(rng.choice(obs[c], size=len(obs[c]), replace=True).tolist())
              for c in caps]
        ks.append(fit_hinge(caps, bp, max_k)[0])
    lo, q25, hi = (float(v) for v in np.percentile(ks, [2.5, QUANTILE, 97.5]))
    out.update(q25=q25, lo=lo, hi=hi)
    if (hi - lo) > WIDTH_MAX * k:
        out["reason"] = "wide_interval"
        return out
    out.update(ok=True, cap=max(1, int(round(q25))))
    return out


# ── shared probe machinery ───────────────────────────────────────────────────────────────

class _VariantProbe:
    """State machine skeleton shared by every E16 variant (idle -> down -> settled)."""

    name = "variant"

    def __init__(self, budget_cap: int, dwell: int) -> None:
        self.budget = budget_cap
        self.dwell = dwell
        self.cap = budget_cap
        self.phase = "idle"
        self.age = 0
        self.settled_x: float | None = None
        self._shift_streak = 0
        self.reidentified = False
        self.info: dict = {}          # last identification summary (for logs and tests)
        self.fallback = False
        self._begin_exploring_state()

    # -- V0-compatible surface ------------------------------------------------------
    def snapshot(self) -> dict:
        return {"phase": self.phase, "cap": self.cap, "settled_x": self.settled_x}

    def restore(self, data: dict) -> None:
        self.phase = data.get("phase", "idle")
        self.cap = data.get("cap", self.budget)
        self.settled_x = data.get("settled_x")
        self.age = 0

    def reset(self) -> None:
        self.cap, self.phase, self.age = self.budget, "idle", 0
        self.settled_x, self._shift_streak = None, 0
        self._begin_exploring_state()

    def step(self, saturated: bool, est) -> int:
        self.age += 1
        self.reidentified = False
        if not saturated:
            # no backpressure: never throttle (same rule as QPC v1)
            if self.phase != "idle" and self.age >= self.dwell:
                self.phase, self.cap, self.age = "idle", self.budget, 0
                self._begin_exploring_state()
            return self.cap
        if self.phase == "idle":
            self.phase, self.age = "down", 0
            self._begin_exploring_state()
            self._on_begin()
            return self.cap
        if self.age < self.dwell:
            return self.cap
        if self.phase == "down":
            return self._explore(est)
        return self._settled(est)

    # -- hooks ----------------------------------------------------------------------
    def _begin_exploring_state(self) -> None:           # pragma: no cover - overridden
        pass

    def _on_begin(self) -> None:                         # pragma: no cover - overridden
        pass

    def _explore(self, est) -> int:                      # pragma: no cover - overridden
        raise NotImplementedError

    def _restart_after_shift(self) -> None:              # pragma: no cover - overridden
        raise NotImplementedError

    # -- settle + shift detection (identical thresholds to QPC v1) ------------------
    def _settle(self, est, cap: int) -> int:
        self.cap, self.phase, self.age = max(1, int(cap)), "settled", 0
        self.settled_x = est.xput_by_cap.get(self.cap)
        _emit({"event": "settle", "variant": self.name, "cap": self.cap,
               "fallback": self.fallback, "info": self.info})
        return self.cap

    def _settled(self, est) -> int:
        cur = est.xput_by_cap.get(self.cap)
        if self.settled_x is None and cur:
            # A model-chosen cap need not be a level the probe visited, so there may be no
            # reading to anchor on at settle time: anchor on the first reading at the settled
            # cap, otherwise shift detection would stay disabled forever.
            self.settled_x = cur
            return self.cap
        if self.settled_x and self.settled_x > 0 and cur:
            if abs(cur - self.settled_x) > _v0.SHIFT_RATIO * self.settled_x:
                self._shift_streak += 1
            else:
                self._shift_streak = 0
            if self._shift_streak >= _v0.SHIFT_STREAK:
                _emit({"event": "shift_detected", "variant": self.name, "cap": self.cap})
                est.xput_by_cap.clear()
                self._restart_after_shift()
                self.settled_x, self._shift_streak = None, 0
                self.reidentified = True
        return self.cap


class _BisectMixin:
    """Integer bisection on (lo, hi] using ``X(mid) >= BISECT_RATIO * plateau`` as 'lossless'."""

    def _bisect_init(self) -> None:
        self.stage = "coarse"
        self.lo = self.hi = 0
        self.plat = 0.0

    def _start_bisect(self, est, lo: int, hi: int) -> int:
        # Amendment 2 (B1): QPC v1's coarse 0.65 test can pass a level that is in fact lossy, in
        # which case the knee lies ABOVE ``hi`` and bisection inside (lo, hi] could never reach it.
        # Revalidate ``hi`` against the plateau implied by the recorded levels above it, and move
        # the bracket up while it fails the same 0.85 test the bisection itself uses.
        while True:
            above = sorted(c for c in est.xput_by_cap if c > hi)
            x_hi = est.xput_by_cap.get(hi)
            if not above or x_hi is None:
                break
            ref = statistics.median(est.xput_by_cap[c] for c in above)
            if x_hi >= BISECT_RATIO * ref:
                break
            lo, hi = hi, above[0]
        xs = [v for c, v in est.xput_by_cap.items() if c >= hi]
        self.plat = statistics.median(xs) if xs else est.xput_by_cap.get(hi, 0.0)
        self.lo, self.hi = lo, hi
        if hi - lo <= 1:
            return self._settle(est, hi)
        self.stage = "bisect"
        return self._set_mid(est)

    def _set_mid(self, est) -> int:
        mid = (self.lo + self.hi) // 2
        est.xput_by_cap.pop(mid, None)       # judge on a fresh reading, not a stale one
        self.cap, self.age = mid, 0
        return self.cap

    def _bisect_step(self, est) -> int:
        if self.age < 2 * self.dwell:
            return self.cap
        x = est.xput_by_cap.get(self.cap)
        if x is None and self.age < 3 * self.dwell:
            return self.cap                  # reading not recorded yet
        lossless = x is None or x >= BISECT_RATIO * self.plat
        if lossless:
            self.hi = self.cap
        else:
            self.lo = self.cap
        if self.hi - self.lo <= 1:
            return self._settle(est, self.hi)
        return self._set_mid(est)


class BisectProbe(_BisectMixin, _VariantProbe):
    """V1: QPC v1's coarse descent, then bisection between the last lossless and first lossy cap."""

    name = "v1"

    def _begin_exploring_state(self) -> None:
        self._bisect_init()

    def _explore(self, est) -> int:
        if self.stage == "bisect":
            return self._bisect_step(est)
        x = est.xput_by_cap
        if self.cap not in x:
            if self.age >= 2 * self.dwell and self.cap > 1:
                self.cap = max(1, self.cap // 4)
                self.age = 0
            return self.cap
        above = [c for c in x if c > self.cap]
        prev = min(above) if above else None
        if prev is not None and x[prev] > 0 and x[self.cap] < _v0.KNEE_RATIO * x[prev]:
            return self._start_bisect(est, lo=self.cap, hi=prev)
        if self.cap <= 1:
            return self._settle(est, 1)
        self.cap = max(1, self.cap // 4)
        self.age = 0
        return self.cap

    def _restart_after_shift(self) -> None:
        warm = max(2, min(self.budget, self.cap * 2))
        self.cap, self.phase, self.age = warm, "down", 0
        self._begin_exploring_state()


class ModelProbe(_BisectMixin, _VariantProbe):
    """V2-D / V2-A: hinge-model identification on a descending or ascending schedule."""

    def __init__(self, budget_cap: int, dwell: int, direction: str = "down",
                 seed: int | None = None) -> None:
        if direction not in ("down", "up"):
            raise ValueError("direction must be 'down' or 'up'")
        self.direction = direction
        self.name = "v2d" if direction == "down" else "v2a"
        self.rng = np.random.default_rng(int(os.environ.get("E16_SEED", "0")) if seed is None
                                         else seed)
        super().__init__(budget_cap, dwell)

    # -- schedule ---------------------------------------------------------------------
    def _begin_exploring_state(self) -> None:
        self._bisect_init()
        self.obs: dict[int, list[float]] = {}
        self.plan: list[int] = []
        self.idx = 0
        self.trail = 0                # ascending: levels probed after growth stopped
        self.stalled = False
        self.start_cap: int | None = None

    def _build_plan(self, start: int) -> None:
        if self.direction == "down":
            self.plan = [start] + [c for c in DESC_LEVELS if c < start]
        else:
            self.plan = [start]

    def _on_begin(self) -> None:
        start = (self.start_cap if self.start_cap is not None
                 else (self.budget if self.direction == "down" else START_ASC))
        self._build_plan(start)
        self.cap, self.idx, self.age = self.plan[0], 0, 0

    def _level_x(self, cap: int) -> float:
        return statistics.median(self.obs[cap])

    def _next_ascending(self, cap: int) -> int:
        return min(self.budget, max(cap + 1, int(np.ceil(cap * ASC_GROWTH))))

    def _advance(self, est) -> int:
        """Current level finished: decide whether to continue or to identify."""
        c = self.plan[self.idx]
        if self.direction == "down":
            levels = sorted(self.obs, reverse=True)
            plat = statistics.median([self._level_x(v) for v in levels[:3]])
            low = [v for v in levels if self._level_x(v) < STOP_RATIO * plat]
            tail = levels[-2:]
            done = len(levels) >= 2 and all(v in low for v in tail) or c <= 1
            if done:
                return self._identify(est)
            self.idx += 1
            self.cap, self.age = self.plan[self.idx], 0
            return self.cap
        # ascending
        prev = self.plan[self.idx - 1] if self.idx > 0 else None
        grew = prev is None or self._level_x(c) >= ASC_GAIN * self._level_x(prev)
        if not grew:
            self.stalled = True
        if self.stalled:
            self.trail += 1
        if (self.stalled and self.trail > ASC_CONFIRM) or c >= self.budget:
            return self._identify(est)
        nxt = self._next_ascending(c)
        self.plan.append(nxt)
        self.idx += 1
        self.cap, self.age = nxt, 0
        return self.cap

    # -- exploration ------------------------------------------------------------------
    def _explore(self, est) -> int:
        if self.stage == "bisect":
            return self._bisect_step(est)
        c = self.plan[self.idx]
        x = est.xput_by_cap.get(c)
        if x is not None:
            self.obs.setdefault(c, []).append(float(x))
        have = len(self.obs.get(c, []))
        if have >= SAMPLES_PER_LEVEL or (self.age >= 3 * self.dwell and have >= 1):
            return self._advance(est)
        if self.age >= 3 * self.dwell and have == 0:
            # unobservable level (the gate never binds here, so X is never recorded): a
            # descending probe skips it, as QPC v1 does; an ascending probe has run out of
            # load to measure and identifies from what it has.
            if self.direction == "down" and self.idx + 1 < len(self.plan):
                self.idx += 1
                self.cap, self.age = self.plan[self.idx], 0
            else:
                return self._identify(est)
        return self.cap

    # -- identification ---------------------------------------------------------------
    def _identify(self, est) -> int:
        obs = {c: v for c, v in self.obs.items() if v}
        self.info = {"levels": sorted(obs), "direction": self.direction}
        if len(obs) >= 2:
            res = identify_knee(obs, float(self.budget), self.rng)
            self.info.update(res)
            if res["ok"]:
                self.fallback = False
                return self._settle(est, res["cap"])
        else:
            self.info.update(ok=False, reason="too_few_levels")
        return self._fallback(est, obs)

    def _fallback(self, est, obs: dict[int, list[float]]) -> int:
        """Model unusable: behave like V1 on the recorded levels (docs/21 §12.2)."""
        self.fallback = True
        self.info["fallback"] = True
        for c, v in obs.items():
            est.xput_by_cap[c] = statistics.median(v)
        caps = sorted(obs, reverse=True)
        for hi_c, lo_c in zip(caps, caps[1:]):
            xh, xl = statistics.median(obs[hi_c]), statistics.median(obs[lo_c])
            if xh > 0 and xl < _v0.KNEE_RATIO * xh:
                return self._start_bisect(est, lo=lo_c, hi=hi_c)
        if not caps:
            return self._settle(est, self.budget)
        plat = max(statistics.median(v) for v in obs.values())
        ok_caps = [c for c in caps if statistics.median(obs[c]) >= BISECT_RATIO * plat]
        return self._settle(est, min(ok_caps) if ok_caps else caps[0])

    def _restart_after_shift(self) -> None:
        self.phase, self.age = "down", 0
        self._begin_exploring_state()
        self.start_cap = (min(self.budget, max(2, self.cap * 2)) if self.direction == "down"
                          else START_ASC)
        self._on_begin()
