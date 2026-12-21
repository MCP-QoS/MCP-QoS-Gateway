# Chapter 4 — Theory: Queueing, Scheduling, Admission, Control

> *Four bodies of theory, one purpose: to predict the cliff, decide who goes next, keep the
> decision meaningful, and adapt it online. Enough to defend every design decision — no more.*

This is the load-bearing theory chapter. It is deliberately compact: each section teaches only
what the system actually uses and shows *where* the system uses it. Read §4.1–4.2 to understand
*why* the cliff exists and where its knee is; §4.3 to understand the scheduler and the single
most important implementation subtlety in the codebase; §4.4–4.5 for admission and the control
loop.

---

## 4.1 Queueing essentials

**Little's Law.** For any stable system, the mean number in the system equals arrival rate
times mean time in system:

> **`L = λ · W`**

It is assumption-free (no distribution needed) and we use it constantly. Its closed-loop form:
with `N` agents, throughput `X`, response time `R`, and think time `Z`, every agent is either
in the system (`R`) or thinking (`Z`), so `N = X·(R + Z)`, i.e.

> **`X(N) = N / (R(N) + Z)`**   and   **`R(N) = N/X(N) − Z`**

**Utilization and the M/M/c server.** Model the backend as `c` identical servers, Poisson
arrivals rate `λ`, exponential service mean `S`. Offered load `a = λS`; utilization `ρ = a/c`.
Throughput saturates at `X_max = c/S`. The probability an arrival must queue (Erlang-C) rises
steeply as `ρ→1`; mean queue delay `Wq = C(c,a)·S / (c(1−ρ))` — the `1/(1−ρ)` term is the cliff
in analytic form.

**Kingman's formula (why the cliff is *sharp* and variability makes it worse).** For a general
G/G/1 queue the mean wait is approximately

> **`Wq ≈ ( ρ / (1−ρ) ) · ( (C_a² + C_s²) / 2 ) · S`**

Three factors: a **utilization** term `ρ/(1−ρ)` that explodes near saturation, a **variability**
term averaging the squared coefficients of variation of interarrival (`C_a`) and service (`C_s`)
times, and the service time `S`. Two lessons for MCP-QoS: (1) the blow-up is driven by `1/(1−ρ)`,
so keeping `ρ` off 1 (via admission) is worth far more than shaving `S`; (2) **high-variance
service makes it worse** — which is exactly `db_query_complex` (CV ≈ 0.33, heavy tail). The
simulator carries a per-backend CV knob for this reason (Chapter 8).

## 4.2 Closed networks, MVA, and the knee `N*`

The testbed is a *closed* network (Ch. 2), so we want `R(N)`, `X(N)` exactly. **Mean Value
Analysis** (Reiser–Lavenberg, 1980) computes them by a recursion over population, using the
*arrival theorem*: a customer arriving into an `N`-customer closed network sees the stationary
distribution of the same network with `N−1` customers. For a single bottleneck station:

```
   R(N) = S · ( 1 + Q(N−1) )          # your wait = your service + those you find ahead
   X(N) = N / ( Z + R(N) )            # Little's law, closed form
   Q(N) = X(N) · R(N)                 # Little's law at the station
```

seeded by `Q(0)=0` and iterated `N = 1,2,…`. The multi-server (`c>1`) case uses a
**load-dependent** service rate `μ(k) = min(k,c)/S`; the project implements exactly this in
[`control/qnetwork_model.py`](../../control/qnetwork_model.py), and Gate G3 validates it against
the real testbed at **2.65% MAPE** (7.4% in historical initial calibration).

**The knee, derived from two bounds.** You do not need the full recursion to locate the cliff.
Two ceilings bound throughput:

- *Optimistic* (nobody ever queues): each agent cycles in `Z+S`, so `X(N) ≤ N/(Z+S)`.
- *Capacity* (backend flat out): `X(N) ≤ c/S = X_max`.

The optimistic line rises with `N`; the capacity line is flat. They cross where

> **`N/(Z+S) = c/S  ⟹  N* = c · (1 + Z/S)`**

```
  X(N)                         capacity bound  c/S
   │                     ______________________________
   │                   ╱  ← optimistic bound N/(Z+S)
   │                 ╱ │
   │               ╱   │  below N*: throughput ∝ N (unsaturated)
   │             ╱     │  above N*: throughput pinned at c/S,
   │           ╱       │           extra agents only add delay:
   │         ╱         │           R(N) ≈ N·S/c − Z  (linear ⇒ the cliff)
   └───────╱───────────┼──────────────────────────────▶ N
                       N* = c(1+Z/S)
```

Below `N*`, adding agents adds throughput and barely touches `R`. Above `N*`, throughput is
pinned at `c/S`; by `R(N) = N/X(N) − Z`, response time now grows **linearly** in `N`. That
linear growth past a sharp knee *is* the cliff of Chapter 2 — now with a formula. Two operational
corollaries drive the whole controller:

1. `N*` is proportional to `c`. The admission cap must track `≈ c` to keep enforcement in the
   proxy; too high ⇒ contention migrates; too low ⇒ wasted capacity.
2. `c` is not observable from outside and it changes at runtime — hence *identify it by probing*
   (§4.5, Ch. 7).

**The formal statements.** The prose above is the intuition; the paper states the same results
as propositions with proof sketches, reproduced here. We use this notation throughout:

| Symbol | Meaning |
|---|---|
| `N`, `Z` | closed-loop agent population; mean think time |
| `c`, `ĉ` | backend's true effective concurrency (unknown); its online estimate |
| `S`, `μ(k)` | backend mean service time; load-dependent rate `min(k,c)/S` |
| `R(N)`, `X(N)`, `N*` | modeled response, throughput; migration knee `c(1+Z/S)` |
| `c_adm` | admission cap the proxy enforces |
| `τ_π`, `v_π`, `β_π`, `J` | tier target p99, SLO value, predicted attainment; objective `Σ_π v_π β_π` |

> **Proposition 4.1 (Cliff location).** *Throughput obeys `X(N) ≤ min( N/(Z+S), c/S )` and response
> `R(N) ≥ max( S, N·S/c − Z )`. The two throughput bounds meet at `N* = c(1+Z/S)`, the population at
> which the system turns from think-time-limited to backend-limited.*
>
> *Proof sketch.* The `N/(Z+S)` bound is Little's law on the closed loop (each cycle ≥ `Z+S`); the
> `c/S` bound is the `c`-server station's max rate. Below the crossover the first binds and `X` rises
> ~linearly; above it the second binds, `X` is flat, the surplus queues, and `R` grows linearly.
> Equate the two to get `N*`. ∎

> **Proposition 4.2 (No universally optimal static cap).** *If a backend's concurrency may be either
> `c < c'` under the same load, no single static cap meets the interactive objective at both: a cap
> `= c'` over-admits when the truth is `c`, so the excess `c'−c` queues invisibly inside the backend
> (`β_interactive → 0`); any cap `≤ c` caps throughput below `c'/S` when the truth is `c'`, wasting
> capacity.*
>
> *Proof sketch.* At cap `c' > c` (truth `c`), admission lets `c'` calls into a `c`-server station; by
> Prop 4.1 the excess contributes wait `≥ (c'−c)·S/c` to every admitted call, invisible to WFQ, so
> under load `p99_interactive` exceeds `τ`. At cap `≤ c`, throughput is pinned at `c_adm/S < c'/S`. The
> feasible caps are disjoint. ∎

*These are fluid-limit results:* variance smooths the knee, and a real multi-server station's mean
wait follows an Erlang-C-type expression that can exceed the `(c'−c)S/c` floor. The probe's
knee-detection threshold (0.65× of the plateau; Ch. 7) is exactly the slack that absorbs this, and
the measurements of Chapter 10 (model error ~4–7% MAPE) carry the results to the real system.

## 4.3 Scheduling: GPS → WFQ → SFQ, and the one subtlety that matters

**The ideal: GPS.** Generalized Processor Sharing is a fluid model in which the server splits
capacity continuously among backlogged flows in proportion to weights `w_π`. It is perfectly
fair and gives each tier a guaranteed share, but it's a fiction — you cannot serve fractional
requests.

**The realizable approximation: WFQ.** Weighted Fair Queuing approximates GPS by computing, for
each request, the *virtual time* it would finish under GPS, and serving requests in increasing
order of that tag. It is **work-conserving** (never idle with work pending), gives each tier a
share `w_π / Σw` of the bottleneck, and bounds a tier's extra delay independent of other tiers'
misbehaviour. That last property is the whole point: a background flood cannot inflate an
interactive call's delay beyond a bound set by weights alone.

**Virtual time and the SFQ tags.** A *system virtual time* `v(t)` tracks progress through the
GPS schedule. Each request `p` of flow `f` gets:

```
  start tag   S(p) = max( v(arrival) , F(previous request of f) )
  finish tag  F(p) = S(p) + cost(p) / w_f
```

**Start-time Fair Queuing (SFQ)** serves in increasing order of *start* tags and — critically —
advances the system virtual time to the **start tag of the request currently in service**. This
is the design decision the codebase flags in a comment and it is easy to get wrong:

⚠️ **The bug that erases priority.** If you instead advance `v(t)` to the *finish* tag of the
serviced request (the naive "virtual clock" reading), a **low-weight flood** drags virtual time
forward fast: each heavy background request has a large `F` (its `cost/w` is big because `w` is
small), so servicing one jumps `v(t)` far ahead. The next interactive arrival is then tagged
`S = max(v(arrival), …)` at that inflated `v`, losing the head-start its high weight should buy.
Net effect: interactive priority silently evaporates under exactly the flood it's meant to
survive. Advancing to the **start** tag keeps `v(t)` pinned to the *actual* progress of service,
so a high-weight interactive arrival still tags ahead of queued background work and is served
next. The fix lives at [`dataplane/scheduler.py:84`](../../dataplane/scheduler.py); it is the
single most important line in the data plane.

*Worked intuition.* Weights interactive : batch : background = 8 : 2 : 1. A backlog of one
interactive and ten background requests, equal cost 1. Interactive `F = 1/8 = 0.125`; each
background `F = 1/1 = 1.0`. Under start-tag SFQ the interactive tag stays small across the whole
background backlog, so it is served essentially first — its weight buys it priority *regardless*
of how many background requests are queued. Under finish-tag advancement, servicing a couple of
background requests would push `v` past 0.125 and the interactive request loses its edge.

Why WFQ/SFQ over the alternatives (Ch. 3 menu): strict priority starves lower tiers and is
brittle; EDF needs per-request deadlines and misbehaves in overload; DRR is throughput-fair but
latency-blind. WFQ gives **weighted, work-conserving, bounded-delay** service with a single
knob per tier — exactly the actuator the controller wants.

## 4.4 Admission control: keep the queue where you can see it

Scheduling decides order; **admission decides how many requests are in flight at the backend at
once.** From Chapter 2: if the proxy forwards more than `c`, the surplus queues *inside* the
backend (FIFO, opaque) and WFQ is bypassed. So the operational rule is simple and strict:

> **Admit at most `cap ≈ c` requests into each backend concurrently; hold the rest in the proxy,
> where WFQ still orders them.**

This is a **concurrency limiter**, the cleanest admission primitive for our setting (rate limits
and token buckets police *rate*, but the resource here is *concurrency* — pool slots). The
subtlety is choosing `cap`: `cap > c` re-admits the migration problem; `cap ≪ c` throttles
throughput needlessly. Because `c` is unknown, `cap` cannot be a constant — it is the variable
the controller identifies and sets (§4.5). Each backend has its own `_BackendGate` with a
runtime-mutable capacity ([`dataplane/scheduler.py`](../../dataplane/scheduler.py) `set_capacity`).

## 4.5 Control: observe → estimate → identify → optimize → actuate

The final body of theory ties the rest into a loop. MCP-QoS runs a **receding-horizon
controller** (the QPC, Chapter 7) at ~1 Hz. Each interval it re-plans the *placement*
`(qos_enabled, weights, caps)` from fresh telemetry. The ingredients:

- **EWMA estimation.** Telemetry is noisy; the estimator smooths per-tier and per-backend
  signals with an exponentially-weighted moving average, `x̂ ← α·x + (1−α)·x̂`. EWMA is chosen
  over a fixed window because it is `O(1)` memory, responds smoothly, and its decay `α` sets a
  tunable memory horizon. Service time is tracked by a *floor* (min over recent samples) to
  avoid the internal-queue inflating the estimate ([`control/estimator.py`](../../control/estimator.py)).
- **Capacity identification by probing.** The distinctive mechanism. A small state machine
  (idle → down → settled) sweeps the admission cap *downward* and records throughput `X(cap)`.
  While unsaturated, lowering the cap doesn't reduce throughput; once the cap drops below `c`,
  throughput falls — the **knee** reveals `c`. This *identifies* capacity rather than reacting
  to it (the Chapter-3 delta). During a probe the probe **owns** the cap (the sweep *is* the
  exploration) and the optimizer is frozen so it doesn't act on transient congested estimates.
- **Optimization.** Maximize weighted SLO attainment

  > **`J = Σ_π v_π · β_π`**

  where `β_π ∈ [0,1]` is predicted compliance of tier `π` — a smooth **sigmoid of the p99
  margin** relative to that tier's SLO target — and `v_π` is the tier's value (1.0 / 0.6 / 0.2).
  The sigmoid (not a step) makes `J` differentiable and rewards *approaching* the target, so the
  search has gradient to follow. The optimizer searches `qos_on/off × weight presets` via WFQ
  water-filling ([`control/optimizer.py`](../../control/optimizer.py)).
- **Hysteresis + min-dwell.** Apply a new placement only if its predicted `J` beats the
  incumbent by a margin `ε`, and hold it for `dwell` intervals. This is textbook control
  hygiene: it prevents *oscillation* (chattering between two near-equal placements) and limits
  actuation churn.
- **Regime-change detection & safe fallback.** A z-score change-point on arrival rate, and a
  settled-cap throughput drop sustained 3 intervals, both **invalidate the stale `X(cap)` table
  and re-identify** — this is what makes E9 (capacity shift) recover. If telemetry is missing for
  5 windows, re-apply the last-known-good config.

**Why not a PID controller?** PID regulates a scalar to a setpoint via error, integral, and
derivative terms. Our decision variable is *combinatorial* (which weights, which caps, QoS
on/off), the plant is *non-stationary* (capacity shifts), and we have a *predictive model* (MVA)
worth exploiting. A receding-horizon / model-predictive formulation that *plans* against the
model each interval fits all three; a PID loop fits none of them (no setpoint for "which weight
preset," no way to fold in the model, poor behaviour across a regime change). Hysteresis gives
us the stability PID's derivative term would otherwise provide, without the tuning fragility.

---

## Key takeaways

- **Little's law** (`X = N/(R+Z)`) and **load-dependent MVA** give exact `R(N)`, `X(N)`; two
  asymptotic bounds cross at the knee **`N* = c·(1+Z/S)`**, and past it response time grows
  linearly — the cliff, with a formula (model validated to 2.65% MAPE, hist. 7.4%).
- **Kingman** explains the sharpness (`1/(1−ρ)`) and why high-variance service (`db_query_complex`)
  worsens it — keeping `ρ` off 1 via admission beats shaving `S`.
- **SFQ** with virtual-time tags gives weighted, bounded-delay scheduling; the **must-get-right**
  detail is advancing virtual time to the **start** tag, not the finish tag — otherwise a
  low-weight flood erases interactive priority ([`scheduler.py:84`](../../dataplane/scheduler.py)).
- **Admission is a concurrency limiter** that keeps the queue in the proxy; its cap must track
  `≈ c`, which is unknown ⇒ must be **identified by probing**.
- The controller is **receding-horizon / MPC**, not PID: combinatorial decision, non-stationary
  plant, exploitable model. **Hysteresis + min-dwell** buy stability; **regime detection** buys
  shift-robustness.

## Design decisions

| Decision | Why | Alternative rejected |
|---|---|---|
| Load-dependent MVA for prediction | exact for closed nets; cheap; validated | open-loop M/M/c (wrong dynamics) |
| SFQ start-tag virtual time | preserves priority under floods (proof by the bug) | finish-tag virtual clock (starves interactive) |
| Concurrency-limit admission | the resource *is* concurrency (pool slots) | rate/token-bucket (polices rate, not slots) |
| Probe to identify `c` | finds the true knee, adapts on shift | AIMD reaction (finds *a* point, re-converges blindly) |
| Sigmoid `β` in objective | differentiable; rewards approaching SLO | step function (no gradient for search) |
| Receding-horizon + hysteresis | combinatorial, non-stationary, model-driven | PID (no setpoint for discrete placement) |

## References

- Little (1961); Reiser & Lavenberg, *MVA of Closed Multichain Queueing Networks* (1980).
- Kingman, *The single server queue in heavy traffic* (1961).
- Parekh & Gallager (GPS/WFQ, 1993); Goyal, Vin, Cheng, *Start-time Fair Queueing* (SIGCOMM 1996).
- Rawlings & Mayne, *Model Predictive Control* (2009) — the receding-horizon framing.

## Links to the implementation

- Queueing model & `N*` — [`control/qnetwork_model.py`](../../control/qnetwork_model.py)
- SFQ start-tag scheduler & per-backend gate — [`dataplane/scheduler.py`](../../dataplane/scheduler.py)
- Estimator (EWMA, service floor, `X(cap)`) — [`control/estimator.py`](../../control/estimator.py)
- Optimizer (objective `J`, water-filling) — [`control/optimizer.py`](../../control/optimizer.py)
- Controller loop, probe, regime detection — [`control/qpc_controller.py`](../../control/qpc_controller.py)

---

*End of Volume I. Volume II opens the system itself — starting with the architecture that turns
this theory into a running, actuable control system.*
