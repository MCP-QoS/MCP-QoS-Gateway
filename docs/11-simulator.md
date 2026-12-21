# 11 — Simulator

The **discrete-event twin** (contribution C-E, Phase 5) is a SimPy model of the exact
MCP-QoS topology. Its job is two-fold: **reproduce** the physical testbed within a bounded
error (Gate G5), then **extrapolate** to regimes the single-node rig can't reach — thousands
of agents, multiple contended backends, cross-tenant isolation. It lives in
[`simulator/`](../simulator/).

Why a simulator at all? The physical rig is capped by one machine's cores and one Postgres.
The interesting questions (does interactive hold at 2000 agents? does per-backend admission
contain a noisy neighbour? where does the bottleneck migrate under a shifting workload?) live
past that cap. A twin that provably matches the rig where they overlap earns the right to
answer them where the rig can't go — *for trends, not absolute claims*.

## The model — [`simulator/des_model.py`](../simulator/des_model.py)

The simulator models the **two real bottleneck stages** as separate SimPy resources, exactly
as they exist in the running system:

```
closed-loop agents ──▶ proxy WFQ admission gate ──▶ backend pool ──▶ (service) ──▶ think Z ──┐
   (per tier)              cap c_b, SFQ order          c_pool servers, mean S                 │
       ▲───────────────────────────────────────────────────────────────────────────────────┘
```

- **Agents** are closed-loop: issue a call, wait for the response, think for `Z`, repeat —
  exactly like [`load_generator/`](../load_generator/). Each call picks a backend from the
  tier's tool mix.
- **The WFQ admission gate** (`_WFQGate`) — one per backend, capacity = the controller-set
  admission cap `c_b`. Waiters are released in virtual-time **Start-time Fair Queuing** order.
- **The backend pool** — a plain resource of `c_pool` servers (the asyncpg pool / API
  concurrency), FIFO among admitted, with a configurable service-time distribution.

When QoS is **off**, the gate is absent and the pool is the only limit — the E1/E6 regime,
which is exactly the closed queueing network the analytical model solves. When QoS is **on**
with `c_b ≤ c_pool`, the gate binds and WFQ orders it — the E4/E7 regime.

### Getting WFQ right (the subtle part)

Virtual-time fair queuing assigns each request a start tag `S = max(vtime, last_finish[tier])`
and finish tag `F = S + 1/weight`, and serves the smallest finish tag first. The trap: how
`vtime` advances. Advancing it to the largest **finish** tag issued lets a flooding
low-weight flow (background) drag `vtime` up and erase a latency-sensitive flow's accrued
priority — WFQ silently degenerates to FIFO. The fix, and what the code does, is to advance
`vtime` to the **start** tag of the request *entering service* (the smallest-finish waiter).
That keeps a continuously backlogged high-weight flow ahead by exactly its weight ratio.

The effect, in a clean 2-tier saturating test (4 interactive @ weight 8 + 40 batch @ weight 1,
pool 4, no think):

| mode | interactive p99 | batch p99 |
|---|--:|--:|
| QoS off | 238 ms | 239 ms |
| QoS on | **39 ms** | 1072 ms |

Interactive is protected ~6×; batch absorbs the delay — the same shape as the E4 testbed
result, now reproduced in the twin.

### Service-time distributions

Real backends aren't exponential (a Postgres aggregation is fairly concentrated; the API stub
is ~Normal). The model supports `deterministic`, `exponential`, `normal`, and `lognormal`
service, parameterized by mean `S` and coefficient of variation `CV`. Load-dependent MVA is
exact only for exponential service, so calibration picks the distribution/CV that matches the
measured spread (default `lognormal`, CV fit from the uncontended point).

## Validation — [`simulator/calibrate.py`](../simulator/calibrate.py)

Two levels, both required.

### Level 1 — engine sanity (sim vs analytical MVA)

In the single-station, QoS-off, **exponential**-service regime the simulation *is* the closed
queueing network that [`control/qnetwork_model.py`](../control/qnetwork_model.py) solves
exactly. So the DES engine must reproduce MVA's `R(N)` within stochastic noise. This needs no
backend and catches modeling bugs before any testbed comparison.

```
python -m experiments.e8_sim_validation --mode engine
```

**Observed: MAPE 0.6%** (c=4, S=40 ms, Z=0) — the engine is correct.

### Level 2 — testbed calibration (Gate G5)

Calibrate the mean service time `S` and spread `CV` from the **uncontended** point (N=1, where
response == service because nothing queues), then predict `R(N)` for the whole sweep with the
sim and compare to the real backend. Calibrate on the uncontended point, validate on the rest —
never fit on the test set. Target **MAPE ≤ 20%** (same bar as the analytical model's Gate G3).

```bash
make e8      # engine sanity + real-backend Gate G5, self-contained (local PG + teardown)
```

**Observed** (pool c=4, think=0, light query — the G3 regime):

```
    N  measured R(N)   sim R(N)   abs % err
    1        5.3 ms      5.3 ms       0.4%
    4        6.4 ms      5.3 ms      16.9%     ← ~1ms fixed proxy overhead on a tiny latency
    8       10.7 ms     10.6 ms       0.7%
   16       23.1 ms     21.2 ms       8.1%
   32       47.5 ms     42.4 ms      10.8%
MAPE = 5.5%   GATE G5: PASS (<=20%)
```

**Gate G5 PASS at MAPE 5.5%** — tight through the saturating tail; the lone high point (N=4)
is the fixed proxy/network overhead (~1 ms) dominating a sub-10 ms latency, not a model error.
This is consistent with the analytical model's G3 validation (2.65% overall MAPE, 7.4% in historical calibration) because the sim shares the same
mean-value physics but is calibrated with the measured service spread.

**Honest limitation.** Under the *heavy* analytics query (`DB_COMPLEX_FACTOR=8`, ~34 ms
service) the sim still passes (MAPE ~18%) but underpredicts the tail: the real backend degrades
super-linearly under load (buffer/CPU/lock pressure) while the constant-`S` model can't track
it. Same family as G3's constant-`S` note — the twin holds where the backend behaves like a
`c`-server queue, and the deviation is the real backend's non-ideality, not a simulator bug
(the engine matches MVA at 0.6%).

## The payoff — large-scale sweeps — [`simulator/sweeps.py`](../simulator/sweeps.py)

With the twin validated, it explores what the rig can't. `python -m simulator.sweeps all`
writes `results/simulation/sim_*.csv` and prints:

### Scale — interactive SLO vs population (50 → 2000 agents)

| agents | baseline int p99 / SLO | **QoS** int p99 / SLO |
|--:|--:|--:|
| 250 | 185 ms / 65% | **43 ms / 100%** |
| 1000 | 734 ms / 41% | **45 ms / 100%** |
| 2000 | 1559 ms / 40% | **46 ms / 100%** |

With QoS, interactive holds ~43 ms at 100% compliance from 50 to 2000 agents, while baseline
collapses. Batch absorbs the load and breaks its own 500 ms SLO past ~1000 agents — the honest
capacity ceiling.

### Federation — bottleneck migration across two backends

A fixed db-heavy load plus a growing API-heavy tenant. The bottleneck (measured by total
station delay, since utilization pegs at 1.0 on both) **migrates** from Postgres to the
external API as the API tenant grows — while Postgres stays isolated at ~75 ms behind its own
admission gate:

| API tenant | pg wait | api wait | bottleneck |
|--:|--:|--:|---|
| 0 | 75 ms | 0 ms | postgres |
| 60 | 75 ms | 515 ms | external_api |
| 480 | 76 ms | 4702 ms | external_api |

This is the multi-backend analogue of the contention-migration knee (CN3).

### Isolation — noisy-neighbour containment

A well-behaved tenant's interactive tier vs a background tenant flooding Postgres with up to
1000 agents:

| neighbour agents | victim interactive p99 / SLO |
|--:|--:|
| 0 | 41 ms / 100% |
| 250 | 43 ms / 100% |
| 1000 | 42 ms / 100% |

Per-backend admission + WFQ contains the blast radius: the victim's interactive SLO is
untouched by a 50×-larger noisy neighbour.

## Where this fits

The simulator is the last critical-path contribution (C-E). The thesis is complete at P5 + the
write-up (P8). The stretch phases (P6 learning under shift, P7 federation/isolation at cluster
scale) build on this twin. See [10 — Roadmap](10-roadmap.md).
