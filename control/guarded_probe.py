"""Guarded capacity probe (E21, docs/25): a second identifier next to QPC's, which is unchanged.

QPC's probe failed on recorded agent traffic in three ways (docs/23): it read costly queries as
queueing, it judged each cap against its neighbour so that losses added up, and it settled on one
noisy reading. This probe asks the question the cap exists for, per backend and cap:

  x  completed calls per second, all tiers,
  t  mean response time of the most urgent tier at this backend (gateway wait + backend time).

It halves the cap from the budget. A level has a LOSS if x falls, or t rises, beyond a tolerance
relative to the best level of the search (not the neighbour); a loss must be confirmed by reading the
best level and the candidate once more. A level has a GAIN if it lowers t. A cap above the capacity
leaves urgent calls in a queue inside the backend, and a cap below it makes them wait at the gate, so
t has its minimum near the capacity. The probe settles at the smallest loss-free cap with a gain; with
no gain anywhere it returns to the budget and leaves the traffic alone. Once settled it tests higher
and lower caps in turn, so a wrong or outdated cap can be left. Losses conceded by earlier searches
are remembered, so repeated searches cannot exceed the tolerance either.
"""
from __future__ import annotations

import argparse
import json
import os
import time
from dataclasses import dataclass

import httpx

SETTLE_S = 1.0      # ignored after a cap change, while calls admitted earlier drain
MEASURE_S = 8.0     # length of one reading; x varies by about 15 % over 3 s and 5 % over 10 s (cap sweep)
MIN_CALLS = 30      # extend a reading until it holds this many urgent calls ...
MAX_MEASURE_S = 16.0  # ... or this long
X_LOSS = 0.15       # tolerated fall of x against the best level
T_LOSS = 0.50       # tolerated rise of t against the best level ...
SLACK_MS = 10.0     # ... plus this; a smaller change of t is never a loss or a gain
GAIN = 0.10         # t must fall by this share, and by the slack, for a cap to be worth installing
RETEST_S = 40.0     # settled: time between tests of the next cap up


@dataclass(frozen=True)
class Reading:
    x: float
    t: float


class GuardedProbe:
    """One backend. `on_reading` receives the reading taken at `cap` and sets the next `cap`."""

    def __init__(self, budget: int = 32) -> None:
        self.budget = budget
        self.reset()

    def reset(self) -> None:
        self.cap = self.kept = self.budget    # kept: smallest loss-free cap that brought a gain
        self.phase = "start"                  # start | down | confirm_old | confirm_new | settled | up
        self.x_share, self.t_share = 1.0, 1.0  # x and t at `kept` relative to the best ever accepted
        self._go_up = False

    # -- judging
    def loss(self, new: Reading, best: Reading, x_share: float = 1.0, t_share: float = 1.0) -> bool:
        return (new.x * x_share < (1 - X_LOSS) * best.x
                or new.t * t_share > (1 + T_LOSS) * best.t + SLACK_MS)

    def _loses(self, v: Reading) -> bool:
        """Against the best level of this search; losses conceded by earlier searches count as well."""
        return self.loss(v, self.seen[self._best()], self.x_share, self.t_share)

    def _best(self) -> int:
        return max(self.seen, key=lambda c: self.seen[c].x)

    # -- moving
    def _search(self, ref: Reading) -> None:
        self.seen, self.low = {self.cap: ref}, self.cap
        self.gain_t = ref.t
        self._step()

    def _step(self) -> None:
        if self.cap == 1:
            self._finish()
        else:
            self.cap, self.phase = self.low // 2, "down"

    def _accept(self, v: Reading) -> None:
        self.seen[self.cap], self.low = v, self.cap
        if v.t <= min((1 - GAIN) * self.gain_t, self.gain_t - SLACK_MS):
            self.kept, self.gain_t = self.cap, v.t
        self._step()

    def _finish(self) -> None:
        best, v = self.seen[self._best()], self.seen[self.kept]
        self.x_share = min(1.0, self.x_share * v.x / best.x)
        self.t_share = max(1.0, self.t_share * v.t / best.t)
        self.cap, self.phase = self.kept, "settled"

    def on_reading(self, v: Reading) -> None:
        if self.phase == "start":
            self._search(v)
        elif self.phase == "down":
            if self._loses(v):
                # Re-read the best level (not the neighbour: small losses would add up), then this one.
                self._cand = self.cap
                self.cap, self.phase = self._best(), "confirm_old"
            else:
                self._accept(v)
        elif self.phase == "confirm_old":
            self.seen[self.cap], self._ref = v, self.cap
            self.cap, self.phase = self._cand, "confirm_new"
        elif self.phase == "confirm_new":
            # Only the two fresh readings count: load may have drifted since the search began.
            if self.loss(v, self.seen[self._ref], self.x_share, self.t_share):
                self._finish()
            else:
                self._accept(v)
        elif self.phase == "settled":           # fresh reference, then test up and down in turn
            self._go_up = not self._go_up
            if self._go_up and self.kept < self.budget:
                self.ref = v
                self.cap, self.phase = min(self.budget, 2 * self.kept), "up"
            else:
                self._search(v)
        elif self.phase == "up":
            if self.loss(self.ref, v):          # the lower cap loses against the higher one
                self.x_share = min(1.0, self.x_share * v.x / self.ref.x)
                self.t_share = max(1.0, self.t_share * v.t / self.ref.t)
                self.kept = self.cap
            self.cap, self.phase = self.kept, "settled"


def reading(state: dict, backend: str, tier: str, span: float) -> Reading | None:
    """x over all tiers, t of `tier`; None while that tier has too few calls.

    The tier is fixed by the caller. Falling back to another tier on a thin reading compares
    cheap urgent calls with costly batch calls (development run 3)."""
    n = {t: m.get(backend, 0) for t, m in state["mix"].items()}
    return Reading(sum(n.values()) / span, state["tier_backend_ms"][tier][backend]) if n.get(tier, 0) >= MIN_CALLS else None


def most_urgent(state: dict, backend: str, weights: dict[str, float]) -> str | None:
    seen = [t for t, m in state["mix"].items() if m.get(backend, 0)]
    return max(seen, key=lambda t: weights.get(t, 0.0)) if seen else None


def run(proxy: str, log_path: str, weights: dict[str, float], budget: int = 32, tick: float = 0.5) -> None:
    os.makedirs(os.path.dirname(log_path) or ".", exist_ok=True)
    probes: dict[str, GuardedProbe] = {}
    since: dict[str, float] = {}                # when the current cap was installed
    tier: dict[str, str] = {}                   # most urgent tier seen at each backend
    with open(log_path, "a", buffering=1) as log, httpx.Client(timeout=5.0) as client:
        while True:
            t0 = time.time()
            try:
                known = client.get(f"{proxy}/control/state", params={"window_s": 2.0}).json()["per_backend"]
                for name in known:
                    if name not in probes:
                        probes[name], since[name] = GuardedProbe(budget), t0
                for name, p in probes.items():
                    # A settled cap is left alone for RETEST_S, then re-read over the last MEASURE_S.
                    rest = RETEST_S - MEASURE_S if p.phase == "settled" else SETTLE_S
                    span = time.time() - since[name] - rest
                    if span < MEASURE_S:
                        continue
                    s = client.get(f"{proxy}/control/state", params={"window_s": span}).json()
                    top = most_urgent(s, name, weights)
                    if top and weights.get(top, 0.0) > weights.get(tier.get(name, ""), -1.0):
                        tier[name] = top
                        if p.phase != "start":  # earlier readings described another tier
                            p.reset()
                            since[name] = time.time()
                            continue
                    read = reading(s, name, tier.get(name, ""), span)
                    if read is None and span < MAX_MEASURE_S + rest:
                        continue
                    if read is None:            # too little traffic to judge: do not throttle
                        p.reset()
                    else:
                        p.on_reading(read)
                    since[name] = time.time()
                    log.write(json.dumps({"ts": round(since[name], 3), "backend": name, "phase": p.phase,
                                          "kept": p.kept, "next_cap": p.cap,
                                          "reading": read and [round(read.x, 2), round(read.t, 1)]}) + "\n")
                payload = {"qos_enabled": True, "weights": weights, "caps": {n: p.cap for n, p in probes.items()}}
                client.post(f"{proxy}/control/config", json=payload).raise_for_status()
                log.write(json.dumps({"ts": round(time.time(), 3), "applied": payload}) + "\n")
            except httpx.HTTPError as ex:       # gateway unreachable: the last installed caps stay in force
                log.write(json.dumps({"ts": round(t0, 3), "error": repr(ex)}) + "\n")
            time.sleep(max(0.0, tick - (time.time() - t0)))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--proxy", default="http://127.0.0.1:8010")
    p.add_argument("--log", default="results/scratch/guarded_probe.jsonl")
    p.add_argument("--budget-cap", type=int, default=32)
    a = p.parse_args()
    run(a.proxy, a.log, {"interactive": 8.0, "batch": 5.0, "background": 1.0}, a.budget_cap)


if __name__ == "__main__":
    main()
