# Glossary

Terms and abbreviations used across MCP-QoS and its documentation.

## Core concepts

**MCP (Model Context Protocol)** — the protocol agents use to call tools. Stateless
JSON-RPC 2.0 request/response; the server runs a tool and returns a result. MCP-QoS proxies
`tools/call` without modifying the servers.

**Tier** — a class of agent traffic with a distinct SLO: **interactive** (latency-critical,
low-volume), **batch** (throughput, medium), **background** (best-effort, high-volume). Set via
the `X-Agent-Tier` header (with a call-rate fallback, CN4).

**Effect class** — READ / WRITE / EXTERNAL. Drives retry/coalesce policy (READs can be
single-flighted; WRITEs retry only with an idempotency key).

**Cost class** — S / M / L, the predicted expense of a call. From a static table today; from
argument features + EWMA in later phases.

**Backend** — a shared, contended resource behind the MCP servers: `postgres` (bounded pool),
`external_api` (bounded concurrency), `fs` (local). The key that enables per-backend admission.

**SLO (Service-Level Objective)** — a latency/compliance target, e.g. interactive p99 ≤ 150 ms
at 99%. See [08 — Theory & Models](08-theory-and-models.md).

**Session SLO** — the probability that *all* calls in a session succeed and their total latency
fits a budget. The controller's objective is value-weighted session-SLO attainment.

## The cliff and the knee

**The cliff** — the steep rise in p99 latency once agent concurrency crosses the backend's
capacity. Below capacity, latency is flat; above it, requests queue for a connection.

**Contention-migration knee (CN3)** — `N* = c·(1 + Z/S)`, the agent population at which the
backend saturates and becomes the dominant waiting term. "Migration" = as you scale MCP
replicas over a fixed backend, the bottleneck moves from the proxy/server to the shared backend.

## Scheduling & control

**WFQ (Weighted Fair Queuing)** — releases queued requests in virtual-finish-tag order; a
tier's tag increment is `1/weight`, so higher-weight tiers are served sooner with a bounded
delay vs a fair share. Implemented as virtual-time SFQ / WF2Q+ intuition (Parekh–Gallager).

**SFQ (Start-time Fair Queuing)** — the virtual-time discipline the simulator uses: each
request gets start tag `S = max(vtime, last_finish[flow])` and finish tag `S + 1/weight`,
served smallest-finish first, and **virtual time advances to the start tag of the request
entering service** (Goyal–Vin–Cheng). Advancing it to finish tags instead lets a flooding
low-weight flow erase a high-weight flow's priority — a subtle way WFQ degenerates to FIFO.

**DES (Discrete-Event Simulation)** — simulation that advances time event-to-event (arrival,
service completion) rather than in fixed ticks. The simulator (`simulator/des_model.py`) is a
DES built on SimPy.

**SimPy** — a pure-Python discrete-event simulation framework; processes are Python generators
that `yield` events. Used for the twin (C-E).

**Admission control (per-backend)** — one gate per backend with capacity ≈ the backend's real
concurrency; caps in-flight forwards so the shared backend isn't driven past its knee.

**Token bucket** — classic per-tier rate policing (capacity + refill rate); optional, off by
default so the WFQ + admission effect is measured cleanly.

**Receding-horizon steady-state optimizer** — the controller re-plans each interval by evaluating
candidate placements against the current estimator snapshot (no multi-step trajectory prediction).
Hysteresis, dwell, and safe-fallback prevent oscillation — the stability mechanisms a true MPC
would provide via its cost-to-go.

**Hysteresis** — only reconfigure when the predicted objective improves by more than ε; prevents
placement oscillation.

**Dwell (minimum dwell time)** — hold a configuration for a minimum number of intervals before
changing it again (scale-out is a slow actuator); regime change overrides it.

**Capacity probing / identification** — the controller sweeps the admission cap down and reads
throughput `X(cap)` to locate the backend's real concurrency, which is unidentifiable from a
single operating point.

**Water-filling (GPS)** — the optimizer's model of how the WFQ external queue splits across
tiers: satisfied tiers wait ≈ 0, leftover service rate is re-split among backlogged tiers by
weight.

**Change-point detection** — a z-score mean-shift detector on the arrival rate that flags a
regime change, letting the controller bypass its dwell timer.

## Modeling

**MVA (Mean Value Analysis)** — exact iterative solution of a closed queueing network
(Reiser–Lavenberg); yields per-call response `R(N)`, throughput `X(N)`, and utilization.

**Closed queueing network** — a model where the number of jobs is bounded by a fixed population
(here, the agent count), circulating between a think-time delay center and the backend queue.

**Load-dependent station** — a queue whose service rate depends on the number of jobs present:
`μ(j) = min(j, c)/S` for a `c`-server pool.

**Little's law** — `N = λ · R` (jobs in system = arrival rate × residence time); used to read
offered population from throughput × sojourn.

**EWMA (Exponentially Weighted Moving Average)** — the smoothing the estimator uses for rates,
service times, and tail ratios across control intervals.

**Tail ratio (γ)** — p99 / mean, used to turn a predicted mean latency into a predicted p99.

**MAPE (Mean Absolute Percentage Error)** — the model-validation error metric for E6 / Gate G3
(2.65% observed across 9-point sweep; 7.4% historical initial calibration).

## Contribution & claim tags

| Tag | Meaning |
|---|---|
| **C-A** | QoS Placement Controller (the headline) |
| **C-B** | Queueing-network model |
| **C-C** | Payload-semantic classification & scheduling |
| **C-D** | Online estimation & adaptation |
| **C-E** | Calibrated simulator |
| **CN2** | Payload-semantic vs opaque scheduling |
| **CN3** | Contention migration / the knee |
| **CN4** | Dynamic tiering (call-rate fallback) |
| **CN5** | Latency decomposition |

## Experiments, gates, figures

| Tag | Meaning |
|---|---|
| **E1** | Degradation characterization |
| **E3** | Proxy overhead |
| **E4** | Payload-semantic WFQ + admission vs baseline |
| **E6** | Queueing-model validation |
| **E7** | QPC controller vs static placement |
| **E8** | Simulator calibration & validation + large-scale sweeps |
| **E9** | Adaptation under a mid-run capacity shift (QPC vs static) |
| **G0…G7** | Go/No-Go gates (see [07 — Experiments & Gates](07-experiments-and-gates.md)) |
| **F1…F9** | Thesis figures (degradation, decomposition, model-vs-measured, …) |

## Infrastructure

**Stateless server** — an MCP server that keeps no per-session state; any replica can serve any
request. Required by the MCP stateless spec and by the round-robin LB.

**Pool (bounded connection pool)** — the asyncpg pool of size `PG_POOL_MAX`; the primary
contention knob.

**API stub** — a bounded-concurrency, rate-limited HTTP server (M/M/c/K-style) used as a second
backend type; sheds load with HTTP 429 past its wait budget.

**Regime** — an operating condition that changes the optimal placement; in E7, two regimes
differ only in `PG_POOL_MAX` (cliff = 8, mismatch = 1).

**Capacity shift** — a runtime change in a backend's real concurrency (a rate limit tightening, a
replica dying). It changes the *optimal* admission cap, so a static config that was right becomes
wrong. The E9 adaptation experiment injects one via the resizable API stub.

**Re-identification** — the controller clearing its stale throughput table and re-running the
capacity probe after detecting a shift (via the demand-side change-point or the capacity anchor).
