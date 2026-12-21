# 05 — Control Plane

The control plane is the brain: it reads telemetry from the proxy, models the system, and
sets the enforcement configuration online. It lives in [`control/`](../control/) and runs as
a separate process that talks to the proxy over the `/control` HTTP API
([04 — Data Plane](04-data-plane.md)).

The loop, once per control interval:

```
observe  GET /control/state         (rolling telemetry window)
estimate Estimator.update()         (λπ, Sb, X(cap) table, Nb, drift flag)
identify capacity probing           (per-backend admission cap cb)
optimize optimizer.solve()          (argmax J over enforcement + weights)
actuate  POST /control/config       (qos_enabled, weights, caps)
```

## The online estimator — [`control/estimator.py`](../control/estimator.py) (C-D)

Turns each `/control/state` payload into the model inputs the optimizer needs, smoothed with
EWMA across intervals.

**Per tier** (`TierEstimate`):
- `rate_rps` — arrival/throughput rate (EWMA).
- `demand_rps` — a **slow-decay peak** rate. A starved tier's observed throughput collapses
  but its *demand* has not; tracking the recent peak prevents the optimizer from mistaking
  starvation for satisfaction.
- `tail_ratio` = p99 / mean, clamped to `[1.5, 6]` — used to turn a predicted *mean* latency
  into a predicted p99 for SLO scoring.
- `mean_ms`, `p99_ms`, `mean_queue_ms`, `ok_frac`.

**Per backend** (`BackendEstimate`):
- `service_ms` (Sb) — EWMA of mean server time. `server_exec_ms` includes the backend's
  internal pool-acquire queue, so this equals the *true* service time only while the
  admission cap is at or below the backend's real concurrency — which is exactly the region
  the controller's capacity probing drives the system into.
- `xput_by_cap` — the **throughput-vs-cap identification table** `X(cap)`. This is the key
  signal (see below).
- `population` (Nb) — offered concurrency, read directly off the admission gate
  (`waiting + in_flight`) when enforcement is on, or via Little's law over the observed
  sojourn otherwise.
- `saturated` — sticky flag: rises fast under backpressure, decays slowly, so one quiet
  telemetry window can't flicker the capacity probe.

**Capacity identification (why it needs a table, not a formula).** A single operating point
cannot separate capacity from service time: an over-admitted saturated station always
satisfies the utilization law `c = X · S_observed` degenerately at `c = cap`, because its
internal queue inflates `S_observed` by exactly `cap / c_real`. But a work-conserving station
under saturation has `X(cap) = min(cap, c_real) / S` — **flat** in cap above `c_real`, linear
below. So `c_real` is the *smallest cap whose throughput matches the best observed*. The
controller supplies the exploration by probing caps downward; `xput_by_cap` accumulates the
readings; `capacity_est()` walks the chain pairwise (keep descending while throughput holds
within 80% of the level above, stop at the first real drop). Readings are only recorded once
a cap has been stable for a full window (`_cap_streak ≥ 2`) so a reading spanning a cap
change doesn't pollute the table.

**Change-point flag.** A z-score mean-shift detector (`_Drift`) on the total arrival rate
raises `regime_change`, which lets the controller bypass its dwell timer. Deliberately
**demand-side only**: service-time drift is tracked (`svc_drift`) but does *not* reset
identification, because observed service inflates and deflates with the controller's own
admission decisions — mistaking that self-inflicted congestion for a regime change would
restart the capacity probe forever. (The heavier `ruptures` change-point machinery is a P6
concern.)

## The queueing-network model — [`control/qnetwork_model.py`](../control/qnetwork_model.py) (C-B)

A **closed** queueing-network model of the stack, solved with **exact load-dependent Mean
Value Analysis** (Reiser–Lavenberg). The load generator is closed-loop (each agent calls,
waits, thinks, repeats), and the contended resource is a bounded multi-server station (the
Postgres pool of size `c`). The model:

- one **delay center** — think time `Z`,
- one **load-dependent queue** — the backend: `c` parallel servers, mean service `S`, so the
  service rate with `j` jobs present is `μ(j) = min(j, c) / S`.

`predict(n, c, S, Z)` returns, for a population of `n` agents:

- `response_ms` — per-call latency `R(N)`,
- `throughput_rps` — `X(N)`,
- `utilization` — per-server utilization.

`knee(c, S, Z)` returns the **contention-migration knee** `N* = c · (1 + Z/S)`: the
population at which the backend saturates. Below `N*`, response is roughly flat; above it, it
grows roughly linearly. This is validated against the real backend by E6 (Gate G3, overall MAPE
2.65%, historical calibration 7.4%). It is textbook queueing theory applied to the MCP tool layer — its value is that it
predicts *this* system's cliff within a bounded error and is fast enough to call inside the
controller loop. See [08 — Theory & Models](08-theory-and-models.md) for the math.

## The placement optimizer — [`control/optimizer.py`](../control/optimizer.py) (C-A)

Chooses the enforcement configuration `x = (e_MCP, {w_π})` that maximizes the predicted
weighted session-SLO attainment

```
J(x) = Σ_π  v_π · β̂_π(x)
```

subject to the admission caps supplied by the controller's capacity identification. Estimation
(capacity) and optimization (placement) are deliberately separated: capacity is an
*identification* problem needing exploration; enforcement and weights are a *decision* problem
scored by the model.

**SLO book** (`TierSLO`: target p99, required compliance, tier value):

| tier | τ (p99) | compliance | value vπ |
|---|--:|--:|--:|
| interactive | 150 ms | 99% | 1.0 |
| batch | 500 ms | 95% | 0.6 |
| background | 2000 ms | 50% | 0.2 |

**The prediction model** — a coarse but monotone *ranking* model (absolute accuracy lives in
the validated MVA model). Per backend `b` with population `Nb`, service `Sb`, identified
capacity `ĉb`, and cap `cb`:

- `T_srv(b) = Sb · max(1, min(Nb, cb) / ĉb)` — service plus **internal** backend queue: if
  you admit past the real capacity, the excess queues *inside* the backend where tiers mix
  FIFO (unprotectable by WFQ).
- The **external** (proxy WFQ) queue is split across tiers by **water-filling** the service
  rate by weight: satisfied tiers wait only for service; a light high-weight tier
  (interactive) ends up effectively un-queued; a starved backlogged tier shows a real, large
  predicted wait. With QoS off there is no external queue and all waiting is FIFO inside the
  stack.

Per-tier mean = mix-weighted sum over backends; predicted p99 = `tail_ratio × mean`;
`β̂_π = sigmoid(p99 margin vs τ)`.

`solve(...)` enumerates a small lattice (enforce on/off × weight preset, per-backend caps
separable) — a few hundred closed-form evaluations, well under a millisecond, so the control loop
can call it every interval.

**Cap search (behind a flag).** `solve(search_caps=True)` also ranks admission caps per
backend against the objective. It is **off by default**: on a serialized backend the
single-class water-fill model captures interactive protection but not the volume tiers' gain
from a larger gate, so a model-driven cap search over-throttles them. That needs the
multi-class closed-network model (P6). Until then the probe owns the cap (at the identified
capacity) and the optimizer decides enforcement + weights. Weight *search* is likewise behind
`explore_weights` for the same reason; the default keeps weights value-proportional.

## The QPC controller — [`control/qpc_controller.py`](../control/qpc_controller.py) (C-A)

The receding-horizon control loop that ties it together. Key mechanisms:

### Capacity probing (the `_Probe` state machine)

Per backend, a small state machine `idle → down → settled`:

- **idle** — not contended; cap at the budget (no reason to throttle).
- **down** — while saturated, sweep the cap down by factor 4 (`32 → 8 → 2 → 1`), holding each
  level for `dwell` intervals so `X(cap)` averages cleanly. Compare each level's throughput
  **pairwise** against the step just above; if it drops below 65% the real capacity has been
  passed — settle one step back up. (65% sits wide of the ~15% window-to-window noise band;
  a genuine overshoot cuts X roughly linearly.)
- **settled** — frozen. Re-chasing the estimate every interval oscillated the cap between
  noise-crossed levels, so identification is one-shot until `reset()` (regime change) or the
  backend goes idle.

### Stability discipline (hysteresis + dwell)

- **Hysteresis** — the `(e_MCP, w_π)` decision only changes when its predicted objective beats
  the incumbent's (scored under the *same* estimates) by more than `epsilon` (default 0.05).
- **Minimum dwell** — probe steps and placement changes hold for `dwell` intervals, *except*
  when the change-point flag fires (regime change overrides dwell).
- **Enforcement stays on while contended** — gates are load-bearing (and are the probe's
  measurement instrument) whenever any managed backend is saturated.
- **Safe fallback** — if the proxy is unreachable for `fallback_after` consecutive intervals,
  re-apply the last-known-good config and keep trying.

### Actuation

Each interval it POSTs the merged `{qos_enabled, weights, caps}`. The `K` replica dimension is
carried in the config but not actuated locally; on a cluster it maps to a Deployment scale
call whose delay is modeled as extra dwell.

### Running it

```bash
python -m control.qpc_controller --proxy http://127.0.0.1:8010 --interval 1.0 \
    --window 2.0 --epsilon 0.05 --dwell 3 --budget-cap 32 --log results/scratch/qpc_log.jsonl
```

It writes one JSON line per interval to `--log` (the proposal, chosen config, estimates, probe
state, and action taken) — the trace used to explain controller behavior. See
[09 — Configuration](09-configuration.md) for every flag.

## How the pieces connect

```
/control/state ──▶ Estimator.update() ──▶ { λπ, demandπ, tail_ratioπ,
                                            Sb, xput_by_cap→ĉb, Nb, saturated, regime_change }
                                                     │
                     _Probe.step() ◀─── saturated ───┤   (owns admission caps cb)
                                                     ▼
                     optimizer.solve(est, caps) ──▶ argmax J over {e_MCP, weights}
                                                     │
                     hysteresis + dwell + fallback ──┤
                                                     ▼
                                        POST /control/config
```
