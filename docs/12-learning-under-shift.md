# 12 — Learning Under Shift

Phase 6 (a stretch phase) tests the **adaptation** half of contribution C-D: when the world
changes mid-run, does the controller notice and re-place so the latency-critical tier keeps
its SLO — where a static config, optimal a moment ago, now drops it? This is experiment **E9**
(the plan's E7 / figure F7, Gate **G6**).

## The shift that matters: capacity, not demand

For the controller to demonstrably beat a static config, the shift has to change the *optimal*
configuration. A pure demand surge doesn't — the right admission cap is still the backend's real
concurrency. A **capacity shift** does: if a backend's real concurrency drops (a rate limit
tightens, a replica dies, a neighbour tenant grabs connections), an admission cap tuned for the
old capacity now **over-admits** into the smaller backend, and the queue migrates *inside* the
backend where tiers mix FIFO and WFQ can no longer protect interactive.

The [`backends/api_stub`](../backends/api_stub/server.py) is made **runtime-resizable** for
exactly this: `POST /admin/concurrency {"value": N}` resizes its concurrency `C` while calls are
in flight (a manual counter behind a condition, since `asyncio.Semaphore` can't shrink below its
outstanding permits). That is the capacity-shift injector.

## The experiment — [`experiments/e9_shift.py`](../experiments/e9_shift.py)

All traffic is `slow_api` → the resizable stub (no Postgres needed). One timeline per policy:

```
[ warmup ][ ===== phase 1: C = 8 ===== | SHIFT C→2 | ===== phase 2: C = 2 ===== ]
  dropped    static config well matched       ↑         static over-admits 8 into a
  (qpc                                    injected       backend serving 2; interactive
   converges)                                            queues inside the backend
```

Two policies, scored on interactive SLO (p99 ≤ 300 ms at 95%, since `slow_api` is an ~80 ms
backend) in each phase:

- **static** — QoS on, weights 8/5/1, `external_api` cap = 8 (the phase-1 optimum, frozen).
- **qpc** — the controller adapts caps online.

A settle window after the shift is dropped (the adaptation transient); G6 is about the
post-adaptation steady state.

```bash
make e9      # fresh stub+server+proxy per policy; static then qpc; then the G6 report
```

## Result — Gate G6 PASS

| policy | phase 1 (C=8) p99 / SLO | phase 2 (C=2) p99 / SLO |
|---|--:|--:|
| static | 305 ms / **98% PASS** | 452 ms / **11% FAIL** |
| **qpc** | 319 ms / **98% PASS** | 221 ms / **100% PASS** |

Both policies protect interactive in phase 1 (the static cap is well matched). After the shift
the static config keeps admitting 8 into a backend serving 2 — interactive collapses to **11%**.
QPC **re-identifies** the new capacity and pulls the cap to 2, holding interactive at **100%**.
**Gate G6 PASS** (QPC holds the SLO where static drops it).

The controller's own decision log shows the adaptation, cap applied to `external_api` over time:

```
t= 1s  probe down   cap 32    (initial identification)
t=15s  settled      cap 8     ← identifies the backend's real concurrency
t=37s  SHIFT C 8→2  injected
t=39s  probe down   cap 32    ← re-identification triggered
t=54s  settled      cap 2     ← adapted to the new capacity
```

## How the controller adapts (C-D)

Re-identification fires on **either** of two signals, both in
[`control/qpc_controller.py`](../control/qpc_controller.py) / [`estimator.py`](../control/estimator.py):

1. **Demand-side change-point** (the active trigger here). The estimator runs a z-score
   mean-shift detector on the total arrival rate. In this closed-loop workload the capacity drop
   also drops throughput — hence the observed rate — so the change-point fires, clears the stale
   `X(cap)` table, and resets the probe.
2. **Capacity anchor** (the complementary backstop). When the probe settles it records the
   throughput at its identified cap as an anchor; if that throughput later deviates by >30% for
   several intervals, the backend's real concurrency changed even though demand did not (the
   open-loop / gradual case the rate detector would miss), and the probe re-identifies.

Either way the probe re-runs its capacity identification and the optimizer re-places. The receding-horizon discipline still holds: hysteresis, minimum dwell (which the change-point overrides), and the
safe static fallback.

## Robustness fixes this phase exposed (and fixed)

Phase 6's heavier, high-rate `slow_api` workload — and the re-identification stress it puts on
the probe — exposed a set of latent defects. Each was found from a failing run's decision log,
fixed, and re-verified (including a full E7/G4 regression run, since these components are shared):

1. **Real WFQ scheduler: SFQ virtual-time bug** ([`dataplane/scheduler.py`](../dataplane/scheduler.py)).
   The same bug the simulator had: virtual time advanced to the **finish** tag, letting a
   flooding low-weight flow drag it up and erase interactive's priority (WFQ degenerated toward
   FIFO). Masked in E4/E7 by interactive's low arrival rate; a high-rate flood on a single slow
   backend broke it (interactive p99 424 ms at a *matched* cap). Fix: advance virtual time to the
   **start** tag of the request entering service — interactive protection improves everywhere.
2. **Estimator: service-time floor, not mean** ([`control/estimator.py`](../control/estimator.py)).
   The saturation test compared the mean server time against itself (an EWMA of the mean), so a
   wide-open gate with the queue hiding *inside* the backend read as "not saturated" and the
   probe never engaged. Fix: a ratcheting min-based floor. A guard requires both a relative
   (>1.5×) **and** absolute (>15 ms) gap, so a fast backend's natural min/mean spread (fs,
   ~3 vs 5 ms) doesn't read as contention — without that, the probe throttled the fs station to
   cap 1 and hurt the very tier it protects (caught by the E7 regression run).
3. **Estimator: transient-proof throughput readings.** X(cap) is recorded only once the gate has
   **drained to its cap** (the post-decrease drain transient reads spuriously high at the lower
   cap) and only after the backend's first few traffic windows (the **startup ramp's** completion
   mix is biased toward short calls, which once recorded a spuriously high X at the budget cap
   and made a descent settle wide open on a pool-of-1 backend).
4. **Probe: wait-for-reading + tolerant pairwise descent** ([`control/qpc_controller.py`](../control/qpc_controller.py)).
   Each descent step waits until its own X(cap) is recorded (on a slow backend the reading lands
   a couple of intervals after the cap changes; deciding from an empty table sails past the real
   capacity), then compares pairwise against the nearest recorded level above with a wide 0.65
   tolerance (between-level readings carry ~±25% ramp/mix noise; a genuine overshoot cuts X
   roughly linearly). A freshly settled cap is now always pushed to the proxy (previously the
   last *probed* level stayed applied).

## Honest scope

- The **bandit / RL** comparison the plan lists as an *optional* stretch-within-stretch is not
  implemented; QPC on the estimated model is the default, and a bandit is a future comparison
  (a negative result would be fine).
- Convergence is reported from the decision log, not yet as a formal adaptation-time
  distribution over many reps — that is the P8 statistics pass.
- The capacity-anchor detector is validated in isolation but was not the active trigger in this
  closed-loop experiment (the rate change-point fired first); it earns its place for the
  open-loop / gradual-shift cases.

See [10 — Roadmap](10-roadmap.md) for where P6 sits (the last stretch demonstration before the
write-up) and [05 — Control Plane](05-control-plane.md) for the estimator/controller internals.
