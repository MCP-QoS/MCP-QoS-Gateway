# Chapter 7 — Control Plane: Estimator, QPC, Optimizer

> *The headline contribution. A controller that discovers each backend's true concurrency by
> probing it, then re-places QoS to protect the tail — with no prior knowledge of capacity, and
> robust to that capacity changing mid-run.*

The data plane enforces a placement `(qos_enabled, weights, caps)`. The control plane *chooses*
it, every ~1 s, from telemetry alone. This chapter walks the three files that do it:
`estimator.py` (telemetry → model inputs), `qpc_controller.py` (the receding-horizon loop and
the capacity probe), and `optimizer.py` (the objective and placement search). The probe is the
novelty; spend your attention on §7.3.

---

## 7.1 The loop, in one glance

`run()` in [`control/qpc_controller.py:133`](../../control/qpc_controller.py) is a `while` loop
at `--interval` seconds:

```
 every interval T:
   1. observe    GET /control/state           → rolling telemetry window
   2. estimate   est.update(state)            → λ_π, S_b, X(cap), N_b, tail γ_π, regime flag
   3. identify   probe.step(saturated, est)   → per-backend admission cap c_b  (the sweep)
   4. optimize   optimizer.solve(est, caps)   → argmax J over {qos_on/off, weights}
   5. actuate    POST /control/config         → {qos_enabled, weights, caps}
      + hysteresis / min-dwell / regime override / safe fallback
```

Steps 3 and 4 are deliberately **separated**, and understanding *why* is the key to the whole
design (§7.3.1). Stated as the paper's **Algorithm 1**, with the stability rules of §7.5 made
explicit:

```
Algorithm 1 — QoS Placement Controller (one interval)
  input:  proxy; budget cap C; hysteresis ε; dwell D
  state:  x_cur (current placement); d (dwell counter)

  s ← GetState()                          # telemetry over the rolling window
  est.Update(s)                           # EWMA λ_π, S_b, N_b; saturation; change-point
  if est.regimeChange:
      clear X(c_adm) tables; reset all probes; d ← 0
  for each backend b:                     # capacity identification — Prop 7.2
      c_adm[b] ← Probe_b.Step(est_b.saturated, est_b)
  x* ← Optimize(est, c_adm, C)            # argmax J over {e, weights}; separable over backends
  if probing or (any saturated and not enforcing):
      e ← 1                               # gates are load-bearing while contended
  elif d ≤ 0 and J(x*) > J(x_cur) + ε:    # re-place only on a strict predicted gain
      x_cur ← x*;  d ← D                  # and hold it for D intervals
  else:
      d ← max(0, d − 1)
  SetConfig(e, weights, c_adm)            # actuate via /control/config
```

(The `Probe_b.Step` sub-procedure is the state machine of §7.3.2 — the paper's Algorithm 2.)

## 7.2 The estimator: telemetry → model inputs

**File:** [`control/estimator.py`](../../control/estimator.py). It folds each `/control/state`
payload into running estimates via EWMA (`α=0.35` at control-interval scale). The load-bearing
subtleties — each one a scar from a real failure:

**Service time is tracked by a floor, not a mean.** `server_exec_ms` from the reference server
*includes* the backend's internal pool-acquire wait, so its mean is inflated exactly when the
backend is saturated. If the estimator tracked the mean, the saturation test ("is observed
service ≫ true service?") could never fire — a value can't exceed 1.5× itself. So it ratchets a
**floor** — the minimum per-call server time seen — which catches a near-uncontended call even
under load, and climbs only very slowly ([`estimator.py:164`](../../control/estimator.py)):

```python
obs_floor = max(0.1, min(b["min_server_ms"], b["mean_server_ms"]))
if est.service_ms is None or obs_floor < est.service_ms:
    est.service_ms = obs_floor              # ratchet down instantly to the true S
else:
    est.service_ms = _ewma(est.service_ms, obs_floor, 0.02)   # climb very slowly
```

A capacity shift adds *queueing* but not per-call *service*, so the floor holds across it — which
is exactly what lets the probe (not the service estimate) detect the shift.

**Saturation is sticky and dual-signalled.** Over-admission shows as backend-internal queueing:
the mean per-call server time runs well above the floor *even at a wide-open gate* (where the
proxy's `waiting` is 0 because the queue is inside the backend). The detector requires **both** a
relative gap (`mean > 1.5×floor`) **and** an absolute one (`mean − floor > 15 ms`), because on a
fast backend (fs, ~5 ms) the natural min/mean spread trips a pure ratio test and would throttle a
lightly-loaded station to cap 1 ([`estimator.py:184`](../../control/estimator.py)). Saturation is
then made **sticky** (a streak that rises by 2, decays by 1, capped at 6) so one momentarily-drained
window can't flicker the probe back to idle ([`estimator.py:189`](../../control/estimator.py)).

**Demand is a slow-decay peak, not throughput.** A *starved* tier's observed throughput
collapses, but its *demand* has not — the optimizer must not mistake starvation for satisfaction.
So `demand_rps = max(observed_rate, 0.98·demand)` tracks the recent peak
([`estimator.py:141`](../../control/estimator.py)). This is the single most important input to the
optimizer's water-filling (§7.4).

**The X(cap) table — the identification signal.** Per backend, `xput_by_cap[cap]` records the
EWMA throughput observed at each admission cap. It is written **only** when the reading is
trustworthy ([`estimator.py:203`](../../control/estimator.py)):

```python
if qos_on and cap is not None and est._cap_streak >= 2 and est._seen >= 5 \
        and in_flight <= cap and (waiting > 0 or in_flight >= cap):
    est.xput_by_cap[cap] = _ewma(est.xput_by_cap.get(cap), b["rate_rps"], 0.5)
```

Every clause is a guard against a specific way the reading lies: `_cap_streak ≥ 2` (the cap has
been stable a full window, else the reading mixes two levels), `_seen ≥ 5` (skip the startup
ramp, whose short-call mix reads a spuriously *high* X), `in_flight ≤ cap` (exclude the drain
transient right after a cap decrease, where completions flow at the *old* rate and read high at
the *new* cap — the bug that made the descent sail past the real capacity), and backpressure
present (`waiting>0 or in_flight≥cap`, because an idle station says nothing about capacity).

**`capacity_est()` — reading `c` off the table.** Given the table, the effective capacity is the
**smallest cap whose throughput still matches the best** — walk caps downward pairwise, keep
descending while `X` holds ≥ 80% of the previous level, stop at the first real drop
([`estimator.py:82`](../../control/estimator.py)). Pairwise (not against the global max) so one
stale spike from an old load level can't mask a genuinely flat chain.

## 7.3 The probe: capacity identification by active exploration

**This is the contribution (C-A, delta #2 of Chapter 3).** `class _Probe`
([`qpc_controller.py:52`](../../control/qpc_controller.py)) is a per-backend state machine that
*sweeps the admission cap to discover `c`*.

### 7.3.1 Why identification must be separate from optimization

You cannot read a backend's concurrency from a single operating point. An over-admitted,
saturated station degenerately satisfies the utilization law `c = X·S_observed` at `c = cap`,
because its internal queue inflates `S_observed` by *exactly* `cap/c_real`. Every cap "explains"
the throughput. The only way to break the degeneracy is to **change the cap and watch**: a
work-conserving station has

> `X(cap) = min(cap, c_real) / S` — **flat** in cap above `c_real`, **linear** below it.

So the knee in `X(cap)` reveals `c_real`. This is *identification by excitation* — the same idea
as system identification in control theory: you cannot observe a parameter the input never
excites, so you deliberately perturb the input. Here the perturbation is sweeping the cap
downward. That is why step 3 (identify) is separate from step 4 (optimize): while probing, the
estimates are transient and congested — precisely the ones the optimizer must *not* act on.

The paper states these two facts formally; we reproduce them here.

> **Lemma 7.1 (Single-point unidentifiability).** *At a saturated operating point with cap
> `c_adm ≥ c`, the admission gate's utilization is 1 independent of the true concurrency `c`. Hence
> `c` cannot be recovered from a single operating point.*
>
> *Proof sketch.* Backend-limited ⇒ `X = c/S` (Prop 4.1). Each admitted call holds a gate slot for
> its full sojourn, whose mean is `S_obs = S·(c_adm/c)` because the internal queue inflates observed
> service by the over-admission factor. Utilization `= X·S_obs/c_adm = (c/S)(S·c_adm/c)/c_adm = 1`
> for every `c_adm ≥ c` — constant in `c`. ∎

> **Proposition 7.2 (Identifiability by probing).** *Under work conservation the saturated
> throughput is `X(c_adm) = min(c_adm, c)/S` — strictly increasing for `c_adm < c`, flat for
> `c_adm ≥ c`. The smallest cap attaining the plateau equals `c`, so descending the cap from any
> budget `≥ c` identifies `c` to the resolution of the cap grid.*
>
> *Proof sketch.* Below `c` the gate binds and `X = c_adm/S` (rising); at/above `c` the backend binds
> and `X = c/S` (flat). The pieces meet at `c_adm = c`, so the plateau value `c/S` is first reached
> exactly there. Descending, throughput holds until the cap crosses below `c`, then drops. ∎
>
> *Fluid-limit caveat:* in practice variance smooths the transition near the knee; the probe does not
> assume a hard kink — its **0.65×** knee test (§7.3.2) is exactly the slack that absorbs this.

### 7.3.2 The state machine

```
        not saturated            saturated              age≥dwell & decisive X-drop
  idle ───────────────▶ idle   idle ──────▶ down ─────────────────────────────────▶ settled
    ▲  (budget cap, no throttle)      (sweep cap DOWN: cap//4 each dwell,                │
    │                                  recording X(cap) at each level)                   │
    └──────────────────────────── regime change / capacity-shift streak ≥ 3 ────────────┘
```

- **idle** → hold the budget cap; never throttle an unsaturated backend (no reason to).
- **down** → the sweep. Every `dwell` intervals, if the current cap's throughput has *not*
  dropped decisively versus the nearest recorded level above (a wide **0.65** tolerance, because
  between-level readings differ by ±20–30% ramp/mix noise while a genuine overshoot cuts `X`
  roughly linearly), divide the cap by 4 and keep descending. On a decisive drop, **settle one
  step back up** — the smallest lossless cap ([`qpc_controller.py:96`](../../control/qpc_controller.py)):

  ```python
  above = [c for c in x if c > self.cap]
  prev  = min(above) if above else None
  if prev is not None and x[prev] > 0 and x[self.cap] < 0.65 * x[prev]:
      self.cap = prev                         # decisive drop → prev was lossless → settle there
      self.phase, self.settled_x = "settled", x.get(prev)
  elif self.cap <= 1:
      self.phase = "settled"                  # floor: a serialized backend
  else:
      self.cap = max(1, self.cap // 4)        # still lossless → probe lower
  ```

  There is also a guard for when the current cap was never *recorded* (it sits above the offered
  load, so the gate never binds): after `2·dwell` intervals, descend anyway to find a binding
  level ([`qpc_controller.py:88`](../../control/qpc_controller.py)).

- **settled** → mostly frozen (re-chasing the estimate every interval oscillated the cap on
  noise). But it watches for a **capacity shift**: the settled cap's throughput is the
  identification anchor, and a persistent deviation (`|X − anchor| > 30%` for 3 consecutive
  intervals) means the backend's real concurrency changed even though *demand* did not — a rate
  limit tightened, a replica died. On confirmation it **clears the stale table and re-identifies
  from scratch** ([`qpc_controller.py:116`](../../control/qpc_controller.py)). This is what makes
  E9 (Chapter 10) recover.

### 7.3.3 The probe owns the cap

While any backend is in `down`, the controller keeps enforcement *on* and lets the probe *own*
the admission caps — "the sweep **is** the exploration" ([`qpc_controller.py:224`](../../control/qpc_controller.py)).
The optimizer's placement (weights, qos on/off) is chosen but the caps come from the probe, not
the optimizer, until it settles. A freshly-settled cap is pushed immediately (else the last
probed level would stay applied).

## 7.4 The optimizer: scoring a placement

**File:** [`control/optimizer.py`](../../control/optimizer.py). **Job:** given the estimator's
state and the probe's caps, choose `(qos_enabled, weights)` maximizing predicted weighted SLO
attainment.

### 7.4.1 The objective and the SLO book

```
                J(x) = Σ_π  v_π · β̂_π(x)
```

The **SLO book** ([`optimizer.py:70`](../../control/optimizer.py)) sets each tier's target,
required compliance, and value `v`:

| Tier | p99 target τ | compliance | value v |
|---|---|---|---|
| interactive | 150 ms | 99% | **1.0** |
| batch | 500 ms | 95% | 0.6 |
| background | 2000 ms | 50% | 0.2 |

`β̂_π` is a **smooth sigmoid of the p99 margin** — ~1 well under the target, ~0 well over
([`optimizer.py:109`](../../control/optimizer.py)): `margin = (τ − p99)/(0.2τ)`,
`β = 1/(1+e^{−margin})`. The sigmoid (not a step) makes `J` differentiable so the search has a
gradient to climb, and rewards *approaching* the SLO, not just meeting it. Max `J = 1.0+0.6+0.2 =
1.8`. Background carries a soft 2 s target with low value purely so it doesn't starve (E9
starvation-freedom) without letting it drive placement.

### 7.4.2 The prediction model: where does waiting happen, and who absorbs it

`_predict()` ([`optimizer.py:140`](../../control/optimizer.py)) is a per-backend station model.
For each backend with offered population `N`, service `S`, identified capacity `c_real`, and
candidate cap `c_b`:

- **Internal (backend) delay**: `T_srv = S · max(1, n_adm/c_real)` where `n_adm = min(N, c_b)`.
  Admit past `c_real` and the excess queues *inside* the backend where tiers mix FIFO — the
  contention-migration penalty, made explicit.
- **External (proxy) delay** via **water-filling** ([`optimizer.py:117`](../../control/optimizer.py)):
  the station serves `rate_cap = min(c_b, c_real)/S` jobs/s; GPS splits it across tiers by
  weight. Each round, tiers whose *demand* fits their weighted share are **satisfied** and the
  leftover rate is re-split among the still-backlogged tiers. Unsatisfied tiers queue; their
  share of the external backlog `max(0, N−c_b)` drains at their granted rate `g_π`:
  `W_π = backlog · unmet_π / Σunmet / g_π`.

This captures the two facts a naive "1/w conservation split" misses: a **light high-weight tier
(interactive) is effectively un-queued** regardless of the preset, and **starving a backlogged
tier shows up as a real, large predicted wait** (this is why `demand` must be the peak, not the
collapsed throughput — §7.2). Per-tier mean = mix-weighted sum over backends; predicted p99 =
mean × tail-ratio `γ_π`; `β̂` from the sigmoid.

⚖️ **Honest scope — it's a *ranking* model.** `_predict` is coarse but *monotone* in the
decisions that matter (where waiting happens, who absorbs it). Absolute accuracy lives in the
validated queueing model (Gate G3); this model only has to rank candidates correctly.

### 7.4.3 The search, and what is (and isn't) searched

**The placement optimization, formally.** Each interval the controller solves

```
maximize    J(x) = Σ_π v_π · β_π(x)
over        x = (e, w, c_adm)
subject to  e ∈ {0,1},   w ∈ W  (finite weight presets),
            1 ≤ c_adm[b] ≤ min(C_budget, ĉ_b)   for every backend b
```

with `β_π = σ( (τ_π − p̂99_π) / (0.2·τ_π) )` the sigmoid attainment and `ĉ_b` the identified
capacity. The cap search (implemented, but gated off today — the probe owns the caps) is cheap
because of separability:

> **Remark 7.3 (Separability of the mean predictor).** *Fix `(e, w)`. Under the additive
> per-station mean predictor (§7.4.2), `c_adm[b]` enters only backend `b`'s terms, so `argmax_c J`
> factorizes over backends and the cap search costs `O(|B|·G)` model evaluations — not `O(G^|B|)` —
> where `G` is the per-backend grid size.*

This is a property of the predictor **by construction**, not a theorem about the true joint tail
(which can couple through an agent that visits several backends in one cycle); it is what makes the
search cheap, while the *ranking* model — validated in Ch. 10 — is what makes acting on it sound. A
control step evaluates `|W|·|B|·G` candidates, each an `O(N)` MVA-and-water-fill solve, well under a
millisecond.

`solve()` ([`optimizer.py:214`](../../control/optimizer.py)) evaluates `2 × |presets|`
candidates in closed-form arithmetic (well under 1 ms). It searches `qos_on/off` and, **behind a
flag**, four weight presets. Two deliberate gates:

- **Weights stay value-proportional by default** (`explore_weights=False`). Ranking
  *counterfactual* weight settings on a saturated closed loop needs the multi-class
  closed-network model (P6): observed per-tier rates are throughput *shares*, not demands, so a
  static-window heuristic systematically mis-scores what a different split would do to backlogged
  tiers. Until that model lands, the controller optimizes what it *can* identify — placement and
  capacity — and weight exploration is opt-in.
- **Model-driven cap search is implemented but gated off** (`search_caps=False`). The single-class
  water-fill captures interactive protection but not the volume tiers' gain from a larger gate, so
  a model-driven cap search over-throttles them ([`qpc_controller.py:210`](../../control/qpc_controller.py)).
  So today the **probe** owns the caps and the **optimizer** owns qos-on/off; the cap-search code
  is ready to switch on once the multi-class model exists. This is a documented, non-blocking
  limitation, stated plainly rather than hidden.

## 7.5 MPC discipline: not oscillating

The loop wraps the optimizer in three control-hygiene mechanisms
([`qpc_controller.py:228–242`](../../control/qpc_controller.py)):

- **Hysteresis** — a new placement applies only if its predicted `J` beats the incumbent
  (scored under the *same* estimates) by `epsilon`. Prevents chattering between near-equal
  placements.
- **Min-dwell** — probe steps and placement changes hold for `dwell` intervals... **except** a
  regime change or capacity shift overrides dwell so the new cap applies promptly.
- **Enforcement stays on while contended** — if any managed backend is saturated (or the probe
  is identifying), QoS is forced on; the gates are both the protection *and* the probe's
  measurement instrument.
- **Safe fallback** — if telemetry is missing for `fallback_after` (5) consecutive intervals,
  re-apply the last-known-good config ([`qpc_controller.py:160`](../../control/qpc_controller.py)).

Every interval writes one JSON line to `results/scratch/qpc_log.jsonl` (the lab's Controller Inspector
reads its tail): the trigger, the proposal + predicted objective, the incumbent objective, the
probe phase/cap per backend, and the applied config. This is the audit trail — real decision
data, no invented numbers — that Chapter 10's shift timeline is built from.

---

## Key takeaways

- The controller is a **receding-horizon loop**: observe → estimate → **identify** → optimize →
  actuate, ~1 Hz.
- **Capacity is unidentifiable from one operating point** (`c=X·S_obs` holds at `c=cap`
  degenerately); the **probe sweeps the cap** and reads `c` from the knee in `X(cap)` — active
  identification by excitation, the core novelty. Identify and optimize are separated because
  probe-time estimates are congested.
- The **estimator's scars** are load-bearing: a service *floor* (not mean), *sticky dual-signal*
  saturation, *peak* demand (not throughput), and heavily-guarded `X(cap)` writes.
- The **objective** `J = Σ v_π·β_π` uses a **sigmoid** β for a climbable gradient; the SLO book
  values interactive at 1.0.
- Two honest, documented gates: **weight exploration** and **model-driven cap search** are off
  pending the multi-class closed-network model; today the probe owns caps, the optimizer owns
  qos-on/off.
- **Settled-cap anchor monitoring** detects a *capacity shift* even when demand is unchanged —
  the mechanism behind E9 recovery.

## Design decisions

| Decision | Why | Alternative rejected |
|---|---|---|
| Separate identify from optimize | probe-time estimates are congested/untrustworthy | one-shot solve on live estimates (acts on transients) |
| Probe by sweeping cap *down* | reveals the throughput knee = `c` | infer `c` from a single point (degenerate) |
| Service *floor* not mean | mean is inflated by internal queue; blinds saturation | track mean S (saturation test can't fire) |
| Peak demand not throughput | starvation ≠ satisfaction | use observed rate (mis-scores starved tiers) |
| Sigmoid β | differentiable; rewards approaching SLO | step compliance (no search gradient) |
| Gate weight/cap search off | needs the multi-class model; would over-throttle | ship it anyway (would regress volume tiers) |
| Hysteresis + dwell + regime override | stability without sluggishness | chase the estimate each tick (oscillates) |

## References

- Ljung, *System Identification: Theory for the User* (1999) — identification by excitation.
- Rawlings & Mayne, *Model Predictive Control* (2009) — receding horizon + hysteresis.
- Åström & Wittenmark, *Adaptive Control* (1995) — regime change / re-identification.

## Links to the implementation

- Controller loop, probe, MPC discipline — [`control/qpc_controller.py`](../../control/qpc_controller.py)
- Estimator (floor, saturation, X(cap), capacity_est) — [`control/estimator.py`](../../control/estimator.py)
- Optimizer (objective, water-fill, search) — [`control/optimizer.py`](../../control/optimizer.py)
- Validated queueing model (absolute accuracy) — [`control/qnetwork_model.py`](../../control/qnetwork_model.py)

---

*Next: Chapter 8 — the digital twin. The SimPy model that mirrors this exact topology, how it's
calibrated to the rig, and how it extends the study to thousands of agents.*
