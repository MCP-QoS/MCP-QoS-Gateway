# 08 — Theory & Models

The formal backbone of MCP-QoS. Three models matter: the **SLO definitions** (what "good"
means), the **queueing-network model** (predict the cliff and the knee, C-B), and the
**placement optimization** (choose where to enforce, C-A). This chapter states them and points
at the code.

## 1. SLO definitions (plan §7.1)

**Per-call SLO.** A tier `π`'s call of cost class `c` is compliant if it finishes within the
tier's target latency at the required rate:

```
P[ L ≤ τ_π | tier=π, cost=c ] ≥ α_π
```

**Session SLO.** A session (an ordered sequence of calls) succeeds iff *all* its calls succeed
**and** the total latency fits a session budget `B_s`:

```
SLO_session(π) = P[ all calls ok  AND  Σ L_i ≤ B_s ] ≥ β_π
P_success(session) = Π_i p_i        (independent-call approximation — Lusser's law; known, model only)
```

The concrete targets used in code (`optimizer.DEFAULT_SLOS`, `e7.SLO`):

| tier | τ (p99) | required compliance α | tier value v |
|---|--:|--:|--:|
| interactive | 150 ms | 99% | 1.0 |
| batch | 500 ms | 95% | 0.6 |
| background | 2000 ms | 50% (soft) | 0.2 |

The controller's objective is the value-weighted session-SLO attainment
`J = Σ_π v_π · β_π`.

## 2. The queueing-network model (C-B)

Implemented in [`control/qnetwork_model.py`](../control/qnetwork_model.py).

### Why closed, not open

The load generator is **closed-loop**: each agent issues a call, waits for the response, then
thinks for an inter-call delay before the next. So the number of jobs in the system is bounded
by the agent population `N`, not by an arrival rate. The contended resource is a bounded
multi-server station (the Postgres pool of size `c`). That is a **finite-source multi-server
queue**, modeled as a single-class closed network with:

- one **delay center** — think time `Z` (inter-call delay + client processing),
- one **load-dependent queue** — the backend: `c` parallel servers, mean service time `S`, so
  the service rate with `j` jobs present is `μ(j) = min(j, c) / S`.

### Exact load-dependent Mean Value Analysis (Reiser–Lavenberg)

Iterating population `p = 1 … N`, maintaining the queue-length distribution `p[j]`:

```
R(p)  = Σ_{j=1..p}  ( j / μ(j) ) · p_prev(j-1)      # mean per-call response at population p
X(p)  = p / (Z + R(p))                              # throughput (little's law over the cycle)
p_new(j) = ( X(p) / μ(j) ) · p_prev(j-1)            # updated queue-length distribution
U     = X · S / c                                   # per-server utilization
```

`predict(n, c, S, Z)` returns `(response_ms, throughput_rps, utilization)`. It is exact for the
single-class model and O(N²), fast enough to call inside the controller loop.

### The contention-migration knee (CN3)

```
N* = c · (1 + Z/S)
```

`knee(c, S, Z)` returns the population at which the backend saturates. Below `N*`, response is
roughly flat (there is a free server most of the time); above it, response grows roughly
linearly with `N` (every arrival queues). This is the **cliff** E1 measures and E6 validates.
The "migration" is that as you scale MCP replicas `K` over a *fixed* backend, the dominant
waiting term moves from the MCP proxy/server to the shared backend once `Σλ → μ_b · ρ*` — the
knee is where enforcement should move layers.

### Validation and limits (E6 / Gate G3)

Calibrate `S` from the uncontended `N=1` latency (`R(1) = S`), then predict `R(N)`. **MAPE
2.65%** in the saturating regime (pool `c=4`, think=0, max error 10.27% at saturation knee; 7.4% in historical prototype calibration). Limitation: with large think time and a
fast query (under-saturated, cache-warming), real `S` drops under load, so the constant-`S`
model overpredicts. The model holds **when the backend is the bottleneck** — which is exactly
the regime the controller cares about.

## 3. Placement optimization (C-A)

Implemented in [`control/optimizer.py`](../control/optimizer.py).

### Decision and objective (plan §7.3)

```
decision   x = ( e_MCP∈{0,1},  e_API∈{0,1},  K∈ℤ⁺,  w_π∈Δ,  c_b∈ℤ⁺ )
objective  max_x  Σ_π v_π · β̂_π(x)      subject to   cost(x) ≤ Budget
```

`e_MCP`/`e_API` are the enforce-at-layer flags, `K` is replica count, `w_π` per-tier weights,
`c_b` per-backend admission caps. Locally the actuated dimensions are `e_MCP`, `w_π`, `c_b`
(`K` is carried, scale-out is a cluster concern modeled with delay).

### The ranking predictor

Coarse but **monotone in the decisions that matter** (where waiting happens and who absorbs
it); absolute accuracy lives in the MVA model above. Per backend `b` with offered population
`N_b`, service `S_b`, identified capacity `ĉ_b`, and admission cap `c_b`:

```
n_adm   = min(N_b, c_b)                          # jobs the proxy admits
T_srv   = S_b · max(1, n_adm / ĉ_b)              # service + INTERNAL backend queue (FIFO, unprotectable)
rate_cap= min(c_b, ĉ_b) / S_b                    # jobs/s the station serves
```

The **external** (proxy WFQ) queue is split across tiers by **GPS water-filling** the service
rate by weight:

```
each round: active tiers get  rate_cap · w_π / Σ w_active
            tiers whose demand fits their share are SATISFIED (wait ≈ 0)
            leftover rate is re-split among the still-backlogged tiers
backlog     = max(0, N_b − c_b)
W_π(b)      = backlog · unmet_π / Σ unmet / g_π   # granted rate g_π drains the tier's backlog
```

This captures two facts a naive `1/w` split misses: a light high-weight tier (interactive) is
effectively **un-queued** under WFQ regardless of the exact weight preset, and starving a
backlogged tier shows up as a real, large predicted wait. With QoS off there is no external
queue and every tier sees the FIFO term `S_b · max(1, N_b / ĉ_b)`.

Then per tier: `mean = Σ_b mix_b · (W_π(b) + T_srv(b))`, `p99 = tail_ratio_π · mean`,
`β̂_π = sigmoid( (τ_π − p99) / (0.2 τ_π) )`.

### The solve

`solve(...)` enumerates a small lattice — enforce on/off × weight preset, per-backend caps
separable — a few hundred closed-form evaluations (<1 ms), so the control loop calls it every
interval and per horizon step. The plan sanctions this "guided heuristic over the discrete
flags with an inner weight allocation"; an OR-Tools MILP is only warranted once the `K`
scale-out dimension is actuated.

### The capacity-identification split

Capacity `ĉ_b` is **not** optimized — it is *identified* by the controller's probe, because it
is unidentifiable from one operating point (see [05 — Control Plane](05-control-plane.md)). The
optimizer takes it as a fixed model input. This separation — estimation vs decision — is
deliberate and is why the controller can protect interactive without knowing the pool size in
advance.

### Known model gap (P6)

The single-class water-fill predictor scores interactive protection well but **underestimates
the volume tiers' gain from a larger admission gate** (their wait barely changes with `c_b` in
the model, whereas in reality a bigger gate lets them into the backend FIFO sooner). So a
model-driven cap search over-throttles the volume tiers, and the controller currently lets the
probe own the cap (at the identified capacity) rather than search it. Closing this needs the
**multi-class closed-network model** — the P6 work. Cap search is implemented behind
`solve(search_caps=True)` and ready to switch on then.

## 4. Stability (plan §7.4)

To avoid oscillating the placement, the controller applies **hysteresis** (only reconfigure
when the predicted objective improves by > ε), **minimum dwell** on cap/placement changes
(scale-out is a slow actuator), and treats regime change (the estimator's change-point flag) as
the override that bypasses dwell. The WFQ delay bound (Parekh–Gallager) is used only for
internal sanity, not claimed novel. See the mechanisms in
[05 — Control Plane](05-control-plane.md).
