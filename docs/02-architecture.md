# 02 — Architecture

## The big picture

MCP-QoS has three parts: a **data plane** (the request path), a **control plane** (the
brain), and a **simulator** (the twin, Phase 5). The data plane enforces; the control plane
decides; the simulator extrapolates.

```
                                 ┌──────────────────── control plane ────────────────────┐
                                 │                                                        │
                                 │   estimator ──▶ queueing model ──▶ optimizer ──▶ QPC   │
                                 │      ▲                                          │       │
                                 │      │ GET /control/state       POST /control/config   │
                                 └──────┼──────────────────────────────────┼──────────────┘
                                        │ (telemetry)                       │ (actuation)
                                        │                                   ▼
  ┌────────────┐   JSON-RPC    ┌────────┴──────────────────────────────────────────┐
  │   load     │  tools/call   │                MCP-QoS proxy (data plane)          │
  │ generator  │ ─────────────▶│  classify → [token bucket] → WFQ + backend admit   │
  │ (N agents) │◀───────────── │  → forward → decompose (per-stage ns timing)       │
  └────────────┘   result      └───────────────────────┬────────────────────────────┘
                                                        │ httpx round-robin
                                          ┌─────────────▼──────────────┐
                                          │  stateless reference MCP    │  (K replicas)
                                          │  server(s) — JSON-RPC 2.0   │
                                          └─────────────┬──────────────┘
                                                        │
                             ┌──────────────────────────┴───────────────────────────┐
                             ▼                                                        ▼
                  ┌────────────────────┐                              ┌────────────────────────┐
                  │ Postgres (bounded  │                              │ rate-limited API stub   │
                  │ connection pool c) │                              │ (bounded concurrency C) │
                  └────────────────────┘                              └────────────────────────┘
                         the shared, contended backends — the real bottleneck
```

The single most important architectural fact: **the MCP servers are stateless and
unmodified**. All QoS lives in the proxy and the control plane. The contention is real —
it comes from the bounded Postgres pool and the bounded API-stub concurrency, not from
simulated sleeps.

## Data plane — the request path

Every request flows through [`dataplane/proxy.py`](../dataplane/proxy.py):

1. **Receive & parse** the JSON-RPC body (nanosecond timestamp taken).
2. **Classify** ([`classifier.py`](../dataplane/classifier.py)): header + payload →
   `(tier, cost_class, effect_class, backend_id, dedup_key, tool)`.
3. **Enforce** (only if `qos_enabled`):
   - optional **token bucket** policing per tier ([`token_bucket.py`](../dataplane/token_bucket.py)),
   - **WFQ + per-backend admission** ([`scheduler.py`](../dataplane/scheduler.py)): the
     request waits in a virtual-time fair queue for its backend's admission slot.
4. **Forward** to a stateless MCP server via `httpx`.
5. **Decompose** ([`decomposer.py`](../dataplane/decomposer.py)): record serialize / queue
   / exec / server-exec / parse / overhead / total per request, to a JSONL trace and to a
   rolling in-memory window for the control plane.
6. **Return** the result unchanged.

In **baseline** mode (`qos_enabled=0`) steps 3 is a pass-through: classify + measure +
forward, FIFO. That gives a clean A/B against the same workload. See
[04 — Data Plane](04-data-plane.md).

## Control plane — the brain

The control plane runs as a separate process ([`control/qpc_controller.py`](../control/qpc_controller.py))
that talks to the proxy over two HTTP endpoints:

- `GET /control/state?window_s=…` → aggregated telemetry over the last few seconds.
- `POST /control/config` → set `qos_enabled`, WFQ weights, per-backend admission caps.

Each control interval it runs **observe → estimate → identify capacity → optimize →
actuate**:

- [`estimator.py`](../control/estimator.py) (C-D) turns raw telemetry into model inputs
  (arrival rates, service times, backend capacity, offered population, drift flag).
- [`qnetwork_model.py`](../control/qnetwork_model.py) (C-B) predicts latency and the knee.
- [`optimizer.py`](../control/optimizer.py) (C-A) picks the objective-maximizing placement.
- [`qpc_controller.py`](../control/qpc_controller.py) (C-A) orchestrates it with hysteresis,
  minimum dwell, change-point override, and a safe static fallback.

See [05 — Control Plane](05-control-plane.md).

## The layered enforcement question (why "placement")

QoS can be enforced at more than one layer:

- **MCP layer** — the proxy's WFQ + backend admission (what this repo does).
- **API layer** — an opaque HTTP-level scheduler (the honest comparison arm).
- **Scale-out** — add MCP replicas (K), which does *not* add backend capacity but does add
  server-side concurrency.

The research claim (RQ3 / C-A) is that the *right* place to enforce depends on the regime,
and a controller can pick it online better than any fixed choice. The decision vector is
`x = (e_MCP, e_API, K, w_π, c_b)`: enforce-at-MCP flag, enforce-at-API flag, replica count,
per-tier weights, per-backend admission caps. Locally, `K` is carried but fixed to 1
(scale-out is a Kubernetes concern, modeled with delay); the actuated dimensions are
`e_MCP`, `w_π`, and `c_b`.

## Repository layout

```
README.md                        top-level project overview + quick start
docs/                            technical documentation and research protocols
results/                         measured data, one folder per experiment (see results/README.md)

dataplane/                       the request path
  proxy.py                       FastAPI proxy + /control API (Phase 4)
  classifier.py                  payload-semantic classification (C-C)
  scheduler.py                   virtual-time WFQ + per-backend admission (C-C)
  token_bucket.py                per-tier rate policing (optional)
  decomposer.py                  per-stage latency trace + Sample schema (CN5)

control/                         the brain
  estimator.py                   online estimation + change-point (C-D)
  qnetwork_model.py              closed queueing-network model, load-dependent MVA (C-B)
  optimizer.py                   budgeted placement optimization (C-A)
  qpc_controller.py              receding-horizon control loop (C-A)
  README.md                      module-level notes

mcp_servers/
  reference_server.py            stateless JSON-RPC MCP server routing to real backends

backends/
  postgres/schema.sql            docs (50k rows) + events tables
  api_stub/server.py             bounded-concurrency rate-limited API (M/M/c/K-style)

load_generator/
  profiles.py                    per-tier workload profiles (tool mix, think time)
  runner.py                      async N-agent load generator (E1 driver)
  mp_runner.py                   one-OS-process-per-agent generator (avoids event-loop artifact)

simulator/                       the twin (C-E, Phase 5)
  des_model.py                   SimPy DES: WFQ gate + backend pool + closed-loop agents
  calibrate.py                   engine check (vs MVA) + testbed calibration/validation (G5)
  sweeps.py                      large-scale sweeps: scale, federation, isolation

experiments/
  e4_qos_compare.py              E4 mixed-tier baseline vs QoS
  e6_model_validation.py         E6 queueing-model validation (G3)
  e7_qpc_vs_static.py            E7 controller vs static placement (G4)
  e8_sim_validation.py           E8 simulator validation, engine + testbed (G5)
  e9_shift.py                    E9 adaptation under a mid-run capacity shift (G6)

analysis/
  plot_degradation.py            E1 degradation curve (F1)
  e4_compare.py                  regenerate E4 tables from saved CSVs (F4)

scripts/
  smoke_test.py                  Gate G0 stateless round-trip
  validate_model.sh              Gate G3 one-command model validation
  run_e7.sh                      Gate G4 one-command controller experiment
  validate_sim.sh                Gate G5 one-command simulator validation
  run_e9.sh                      Gate G6 one-command adaptation-under-shift experiment

Makefile                         dev targets (venv, server, proxy, load, e1, e6, e7, pg…)
docker-compose.yml               full-stack topology (redis, postgres, prometheus, grafana)
requirements.txt                 pinned runtime deps
```

## Design principles

- **Stateless, unmodified servers.** QoS is a proxy + control-plane concern. This matches
  the MCP stateless spec and real deployments.
- **Real contention, not sleeps.** Bounded Postgres pool + bounded API concurrency create
  genuine queueing. Simulated latency exists only as a zero-dependency fallback.
- **A/B on the same workload.** `qos_enabled` toggles enforcement so every comparison holds
  the workload fixed.
- **The data plane enforces; the control plane decides.** The proxy never chooses a policy;
  it applies whatever the controller sets.
- **Reproducible numbers.** Results are written to CSV/JSONL and regenerated by the analysis
  scripts, so headline numbers come from saved data, not a terminal.
