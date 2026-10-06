# MCP-QoS — Project Reference (CLAUDE.md)

> **TL;DR.** MCP-QoS is a systems-research artifact: a **QoS control system for the Model
> Context Protocol (MCP) tool-serving layer**. When many AI agents share bounded backends
> (a Postgres connection pool, a rate-limited API), naive FIFO forwarding produces a
> **latency cliff** that destroys interactive SLOs. MCP-QoS inserts a **payload-semantic
> proxy** (classify → weighted-fair-queue → per-backend admission) and a **QoS Placement
> Controller (QPC)** that observes telemetry and **re-places the QoS configuration online**
> — discovering each backend's real concurrency by probing, then setting WFQ weights and
> admission caps to protect the latency-critical tier. It ships with a calibrated
> **discrete-event digital twin** for scale sweeps and a **React "Research Lab"** UI.
> Research core is complete and validated through **Gates G0–G6 (PASS)**; the remaining work
> is the statistical-reps + **paper write-up (P8/G7)**.

This file is the single deep reference for the whole project. Read it before making changes.

---

## Table of contents
1. [The problem](#1-the-problem)
2. [The core idea & novelty](#2-the-core-idea--novelty)
3. [System architecture](#3-system-architecture)
4. [Data plane — deep dive](#4-data-plane--deep-dive)
5. [Control plane — deep dive](#5-control-plane--deep-dive)
6. [Simulator (digital twin)](#6-simulator-digital-twin)
7. [Experiments & validation gates](#7-experiments--validation-gates)
8. [Key results (the evidence)](#8-key-results-the-evidence)
9. [The Research Lab (frontend)](#9-the-research-lab-frontend)
10. [Paper pipeline (figures + statistics)](#10-paper-pipeline-figures--statistics)
11. [Repository layout](#11-repository-layout)
12. [Build & run](#12-build--run)
13. [Project status: done vs remaining](#13-project-status-done-vs-remaining)
14. [Conventions, gotchas & design decisions](#14-conventions-gotchas--design-decisions)
15. [Glossary](#15-glossary)

---

## 1. The problem

**MCP (Model Context Protocol)** is the JSON-RPC protocol agents use to call *tools*
(`tools/call`) on MCP servers — file reads, DB queries, web fetches, API calls, etc. In a
multi-agent deployment, **many agents share the same MCP servers and the same bounded
backends** behind them: a Postgres connection pool of size *c*, a rate-limited external API,
a filesystem. Those backends are the real scarce resource.

**The failure mode — a latency cliff.** As concurrency `N` rises, offered load exceeds the
backend's concurrency `c`. Requests queue *inside the backend* (or inside the MCP server's
pool), where the proxy can no longer see or reorder them. Tail latency explodes:

- Measured (E1, Postgres pool = 8): interactive p99 goes **~12 ms (N=1) → ~1451 ms (N=64)**.

A latency-critical "interactive" agent (a human waiting in Cursor/Claude Desktop) is now
stuck behind a "background" batch/cron agent's flood. **FIFO gives every request equal
priority, so the important tier starves.** This is a classic QoS problem — but at a new
layer (the MCP tool layer) with new structure (payload semantics, multiple heterogeneous
backends, unknown/variable backend capacity).

**Why existing solutions don't fit.**
- *Byte-level / L4-L7 proxies* (Envoy, nginx) are **opaque** — they can't tell an
  interactive `file_read` from a background `slow_api`, so they can't classify or prioritize
  by tier/cost/effect. MCP is payload-semantic; the proxy must read the JSON-RPC method.
- *Fixed QoS/scheduling* (static WFQ weights, a static admission cap) assumes you already
  **know where to enforce and how much capacity exists**. In practice the bottleneck
  *migrates* (proxy queue vs backend-internal queue) and backend capacity **changes at
  runtime** (a DBA drops the pool size; an API tightens its rate limit). A cap tuned for one
  regime silently fails in another.

---

## 2. The core idea & novelty

**Headline contribution — the QoS Placement Controller (QPC), labelled C-A.** The novel
claim is not "add WFQ to MCP"; it is a controller that decides **where to enforce QoS and
adapts it online** without prior knowledge of backend capacity. It runs a receding-horizon
loop — **observe → estimate → identify capacity → optimize placement → actuate** — and, most
distinctively, **identifies each backend's true concurrency by actively probing** (sweeping
the admission cap down and watching throughput X(cap) for the knee), then places the WFQ
weights + admission caps that maximize a weighted SLO-attainment objective.

Supporting contributions:
- **C-B — closed queueing-network model.** Exact load-dependent MVA (Reiser–Lavenberg)
  predicts R(N)/X(N) and the *contention-migration knee* `N* = c·(1 + Z/S)`. Used to reason
  about and validate where/when the cliff appears. Multi-class extension (Tier 2.1):
  Reiser-Lavenberg MVA for K tiers sharing a backend with per-tier populations, think times,
  and service demands. Uniform-demand fast path collapses to single-class; non-uniform demands
  use iterative fixed-point MVA.
- **C-C — payload-semantic classification.** The proxy reads the MCP method + a tier header
  to classify each call by **tier** (interactive/batch/background), **cost** (backend
  service class), and **effect** (read/write; reads are dedup-keyed). Opaque proxies cannot.
- **C-D — online estimator + adaptation under shift.** EWMA per-tier/per-backend telemetry,
  saturation detection, and **capacity-shift / regime-change detection** that triggers
  re-identification when the backend's behaviour changes mid-run.
- **C-E — calibrated discrete-event digital twin.** A SimPy model of the exact topology,
  calibrated to the physical testbed (MAPE ≤ 20%), used for scale/federation sweeps beyond
  the physical rig.

**What the novelty is *not* (honesty for the paper).** In the two E7 regimes, a
*conservative* fixed cap (static c=4) also meets the interactive SLO. The defensible claim
is therefore about **adaptation without foreknowledge**: the *natural* fixed choice (cap =
pool size = 8) **fails** when the true bottleneck differs (mismatch regime, 92.4% < 99%),
whereas QPC **discovers** the right cap online. Do not claim "QPC beats all static configs
everywhere" — it does not (static c=4 can edge it on objective in one regime). See §8.

---

## 3. System architecture

Three layers. The data plane is standalone; the control plane calls data-plane APIs (never
the reverse); the simulator is independent.

```
                CLIENTS (tiers)            DATA PLANE                         BACKENDS
  interactive ─┐                    ┌───────────────────────┐        ┌── Postgres (pool=c)
  batch ───────┼── MCP JSON-RPC ──▶ │  MCP-QoS PROXY         │  ┌───▶ ├── External API (rate-limited)
  background ──┘   (X-Agent-Tier)   │  classify (tier/cost/  │  │     └── Filesystem
                                    │   effect/backend)      │  │
                                    │  → token bucket (opt)  │  │     MCP SERVER(s) (stateless,
                                    │  → WFQ / SFQ scheduler  │──┘     route to real backends or
                                    │  → per-backend admission│        simulate latency)
                                    │  → latency decomposer   │
                                    └──────────┬──────────────┘
                                               │ /control/state (telemetry, 2 Hz)
                                               ▼
                          CONTROL PLANE:  estimator → queueing model → QPC optimizer
                                               │ POST /control/config {qos_enabled, weights, caps}
                                               └──────────── actuates the proxy ─────────────┘

  SIMULATOR (digital twin): SimPy model of the same topology, calibrated to the testbed.
```

- The proxy exposes `GET /control/state` (telemetry) and `POST /control/config`
  (runtime-mutable `{qos_enabled, weights, caps}`). This clean actuator boundary is what lets
  the controller — and the lab UI — reconfigure QoS live.
- Default ports: MCP server `:8001`, API stub `:8002`, **proxy `:8010`** (E7/E9 use 8010 to
  avoid a foreign server on the popular 8000), lab server `:8100` (or `:8150` when serving a
  built preview).

---

## 4. Data plane — deep dive
Directory: `dataplane/`

- **`proxy.py`** — the MCP-QoS proxy. Accepts JSON-RPC `tools/call` at `/mcp`; classifies,
  optionally token-buckets, WFQ-schedules, admits per backend, forwards to the MCP server,
  decomposes latency, and records a trace. Runtime-controllable via `POST /control/config`
  (`qos_enabled`, WFQ `weights`, per-backend `caps`) and reports `GET /control/state`
  (per-tier rate/p50/p95/p99, per-backend rate/service/queue, gate occupancy, mix). Baseline
  = `qos_enabled=0` (pass-through FIFO); QoS = `qos_enabled=1` (classify → WFQ → admission).
- **`mcp_protocol.py`** — MCP **2026-07-28** wire protocol: per-request `MCPRequestContext` +
  Streamable-HTTP server validation. The proxy is **dual-era**: a request declaring the modern
  revision (`_meta["io.modelcontextprotocol/protocolVersion"]` / `MCP-Protocol-Version`) is
  served **statelessly** (no `initialize`, no `Mcp-Session-Id` read/minted/echoed); it must carry
  `MCP-Protocol-Version` == `_meta` version, `Mcp-Method` == `method`, `Mcp-Name` ==
  `params.name|uri` (base64 sentinel decoded) and `_meta` `clientCapabilities` — else **400** with
  `-32020` HeaderMismatch / `-32602` / `-32022` (lists supported versions). Implements
  `server/discover`; adds `resultType` + result `_meta.serverInfo`; `tools/list` gets
  `ttlMs`/`cacheScope`. `_meta.clientInfo` is **self-reported** (`reported_client`, never an
  authenticated id); W3C `traceparent` is recorded (trace id + caller span) and forwarded
  unchanged — a trace is **not** a task. `initialize` and header-less calls (every experiment's
  load generator) take the **legacy path, unchanged**. Foreign browser `Origin` → 403
  (`MCPQOS_ALLOWED_ORIGINS`). Not yet: `Mcp-Param-*` validation, SSE responses.
- **`tasks.py`** — MCP **Tasks extension** (`io.modelcontextprotocol/tasks`, SEP-2663),
  **policy-neutral**: `MCPQOS_TASKS=off` (default — never materialize; identical to core) or
  `always` (every opted-in modern `tools/call` → `resultType:"task"` handle; conformance mode).
  A task is returned **only** if that request's `clientCapabilities.extensions` opts in. Its
  execution runs the **same** `tools/call` hot path (WFQ + admission), so tasking changes result
  delivery, never scheduling. `tasks/get` (inline result/error when terminal), `tasks/cancel`
  (cooperative; releases the admission slot), `tasks/update` (rejected — the gateway never asks
  for input); `Mcp-Name` must equal `taskId`. Task ids are 128-bit **bearer tokens** — there is no
  authenticated identity to authorize against. In-memory, single-process, TTL
  (`MCPQOS_TASK_TTL_MS`), bounded (`MCPQOS_MAX_TASKS`; full → synchronous). **No congestion-aware
  tasking policy yet** — that is research, not plumbing.
- **`scheduler.py`** — WFQ + per-backend admission. `_BackendGate` implements **start-time
  fair queuing (SFQ)**: virtual-time tags order requests by tier weight. **Critical fix
  (see the code comment ~line 84):** advance virtual time to the *starting* tag of the
  serviced request, not its finish tag — otherwise a low-weight flood erases interactive
  priority. Weights and per-backend capacity are runtime-mutable (`set_weights`,
  `set_capacity`) and snapshotted for `/control/state`.
- **`classifier.py`** — payload-semantic classification from the `X-Agent-Tier` header + the
  JSON-RPC method. Static tables map tool → cost class + backend (`file_read`→fs,
  `db_query_simple/complex`→postgres, `slow_api`→external_api, `write_record`→postgres).
  Reads get a dedup key (SHA1 of tool+args) for idempotency.
- **`token_bucket.py`** — optional per-tier rate policing (disabled by default in the QoS
  path). Prod note in-code: a Redis-Lua version would be needed for multi-proxy.
- **`decomposer.py`** — per-call latency breakdown (serialize/queue/exec/server_exec/parse/
  proxy_overhead/total) written to `results/*trace*.jsonl`. This is how **proxy overhead
  p99 = 0.35 ms** is measured.

---

## 5. Control plane — deep dive
Directory: `control/`

- **`qpc_controller.py`** — the QPC control loop (receding horizon, ~1 Hz). Each interval:
  read `/control/state` → update estimator → run the **capacity probe** per backend → run the
  optimizer → actuate via `/control/config`. Key mechanisms:
  - **Capacity identification (`_Probe`)**: a state machine (idle → down → settled) that
    sweeps the admission cap *downward*, records throughput `X(cap)`, and locates the knee
    (throughput drop). While probing, the probe **owns** the cap (the sweep *is* the
    exploration); the optimizer's placement is frozen so it doesn't act on transient
    congested estimates.
  - **Hysteresis + min-dwell**: placement only changes when the predicted objective beats the
    incumbent by ε, and holds for `dwell` intervals — prevents oscillation. Convergence is
    guaranteed in O(D·log(C_budget/c*)) steps (Proposition 1, paper §4.5).
  - **Regime-change & capacity-shift detection**: clears the stale `X(cap)` table and
    re-identifies when arrival rate change-points (z-score) or a settled-cap throughput drop
    (deviation > `QOS_SHIFT_RATIO`=40% from the settled anchor for `QOS_SHIFT_STREAK`=5
    consecutive intervals) are seen. This is what makes E9 (shift) work.
  - **Persistent warm start**: saves probe state + `X(cap)` table to `~/.mcpqos/probe_state.json`
    every 5 intervals. On restart, loads saved state if <5 min old, so the probe warm-starts
    from the last identified cap rather than descending from the full budget (paper limitation #7).
    State file is deleted on regime change to prevent loading stale data. Configurable via
    `QOS_PROBE_SAVE_EVERY`, `QOS_PROBE_MAX_STATE_AGE`, `MCPQOS_STATE_DIR` env vars.
    **Every experiment harness passes `--no-warm-start`** (no load, no save) so reps stay
    independent and the probe never inherits foreknowledge; only the lab uses warm start.
  - **Safe fallback**: re-applies the last-known-good config after 5 missed telemetry windows.
  - Writes one JSON line per interval to `results/qpc_lab.jsonl` (the lab reads its tail).
- **`estimator.py`** — online EWMA: per-tier rate/demand/p99/tail-ratio/ok-frac; per-backend
  rate `X`, floor-tracked service time (avoids internal-queue inflation), population `N_b`,
  **sticky saturation detection**, the `X(cap)` identification table, `capacity_est`, and the
  regime-change flag.
- **`optimizer.py`** — placement optimization. Objective **`J = Σ_π v_π · β_π`** (weighted
  SLO attainment; `β` is a smooth sigmoid of the p99 margin vs the tier's SLO target). SLO
  book: **interactive p99 ≤ 150 ms @ 99% (v=1.0)**, **batch ≤ 500 ms @ 95% (v=0.6)**,
  **background ≤ 2000 ms @ 50% (v=0.2)**. Searches `qos_on/off × weight presets` via WFQ
  water-filling. `search_caps=True` (model-driven cap search) uses the multi-class closed-network
  model to predict per-backend optimal caps — **these are logged as the `proposal`, not
  actuated**: the probe owns the caps in every published result. `--apply-model-caps` opts in
  to actuating them once the probe settles (unevaluated).
- **`qnetwork_model.py`** — exact load-dependent MVA; predicts R(N)/X(N)/U(N) and the knee
  `N* = c·(1+Z/S)`. Validated in G3/G5. **Multi-class extension** (Tier 2.1): approximate
  (iterative fixed-point, not exact) Reiser-Lavenberg-style MVA for K tiers sharing a backend with per-tier populations, think times, and service demands.
  Uniform-demand fast path collapses to single-class; non-uniform demands use iterative
  fixed-point MVA (converges <10 iterations for K=3).

---

## 6. Simulator (digital twin)
Directory: `simulator/`

- **`des_model.py`** — SimPy model of the exact topology: closed-loop agents → proxy gate
  (WFQ PriorityResource using the *same* virtual-finish tag as the real scheduler) →
  backend pool (FIFO Resource). Configurable backends (pool_size, service_ms, CV, dist) and
  tiers (n_agents, think_ms, WFQ weight, tool mix, SLO).
- **`calibrate.py`** — `engine_check()` (sim vs analytical MVA — a pure sanity check),
  `fit_service()` (extract S, CV from uncontended N=1 samples), `validate()` (sweep N,
  MAPE vs measured). Gate G5 criterion: MAPE ≤ 20%. Honest limitation in-code: constant-S
  holds when the backend is the bottleneck; under-saturated + cache-warming breaks it.
- **`sweeps.py`** — large-scale/federation/isolation sweeps → `results/sim_*.csv`.

---

## 7. Experiments & validation gates
Experiments: `experiments/`. Gate scripts: `scripts/`. Run via `make e1|e6|e7|e8|e9`.

| Gate | Experiment | Criterion | Result |
|---|---|---|---|
| **G0** | `scripts/smoke_test.py` | stateless round-trip + trace row written | **PASS** |
| **G1** | E1 (`load_generator`) | reproduce the degradation/cliff | **partial** (real cliff shown; multi-impl pending) |
| **G2** | E3 (decomposer) | proxy overhead < 5 ms p99 | **PASS (0.35 ms)** |
| **G3** | E6 `e6_model_validation.py` | queueing-model error ≤ 20% | **PASS (MAPE 7.4%)** |
| **G4** | E7 `e7_qpc_vs_static.py` | QPC ≥ best static in ≥1 regime | **PASS** |
| **G5** | E8 `e8_sim_validation.py` | simulator error ≤ 20% | **PASS (MAPE 5.5%, engine 0.6%)** |
| **G6** | E9 `e9_shift.py` | QPC holds SLO under capacity shift where static fails | **PASS** |
| **G7** | — | stats (3–5 reps, MWU, bootstrap CIs, Cliff's δ) + "first" scoped + artifact reproduces | **PENDING (P8)** |
| — | E-adversarial `e_adversarial.py` | trust layer detects adversarial payloads without degrading interactive SLO | **framework created, awaiting full-stack run** |

**E7 (headline).** Two regimes differing *only* in backend concurrency: **cliff** (pool=8,
the static config matches) and **mismatch** (pool=1, the static config over-admits so
queueing migrates *inside* the backend where WFQ can't protect interactive). Policies:
baseline / static c=8 / static c=4 / QPC. **Warmup is excluded** for every policy alike (the
`.meta.json` `warmup_s` window). E9 injects a real capacity shift by resizing the API stub's
concurrency at `shift_at_s` and measures phase-1 vs phase-2.

---

## 8. Key results (the evidence)
All numbers are regenerated from `results/*.csv` by the paper pipeline (§10). Measured
(post-warmup) windows, matching the gates.

**E1 cliff.** interactive p99 ~12 ms (N=1) → ~1451 ms (N=64) on Postgres pool=8.
**Proxy overhead.** p99 0.35 ms (< 5 ms target). **Model.** MAPE 7.4%. **Simulator.** MAPE
5.5% (engine sanity 0.6%). **Scale (sim, to 2000 agents):** baseline interactive compliance
collapses to ~40%; QoS stays ~100%.

**E7 — interactive p99 / compliance / objective J (max 1.8), post-warmup, mean ± Student-t 95% CI
over 5 randomized-order reps** (`paper/tables/reps_e7.md`; F6 plots the same data):

| Regime | Baseline | Static c=4 | Static c=8 | QPC |
|---|---|---|---|---|
| **Cliff** (pool=8) | 1170±225 ms, 41% ✗, J=1.14 | 88±11 ms, 100% ✓, J=1.80 | 99±24 ms, 99.9% ✓, J=1.80 | 86±12 ms, 100% ✓, J=1.77 |
| **Mismatch** (pool=1) | 1790±390 ms, 28% ✗, J=0.92 | 129±10 ms, 99.8% ✓, J=1.74 | **194±20 ms, 92.3% ✗**, J=1.68 | 73±3 ms, 100% ✓, J=1.74 |

(An earlier single run — 124/189 ms, 92.4% — is what `main.tex` still quotes; the
top-level `results/e7_*` files are a *later* single run and match neither. Cite the reps.)

Reading it honestly: baseline fails catastrophically in both regimes. The *natural* fixed
cap (c=8, matching the pool) meets the SLO in cliff but **fails in mismatch (92.3%)**. QPC
identifies concurrency online and holds the SLO in **both** without regime-specific tuning.
(A conservative fixed c=4 also passes here — the point is QPC *discovers* the cap rather than
relying on a lucky fixed guess.)

**E9 — adaptation under shift.** At t=37 s the backend's effective concurrency is cut. Both
policies spike; **static stays elevated (~450 ms p99, ~11% compliance — FAIL)** while **QPC
re-identifies capacity and recovers (~221 ms p99, ~100% compliance — PASS)**. The transient
QPC spike (re-probing) is real and shown honestly in the figure.

**E11 — real MCP servers (external validity).** MCP-QoS fronts the *official* filesystem +
postgres MCP servers (via `backends/mcp_bridge`, a stdio↔HTTP multiplexer) hitting a real
Postgres. Interactive p99: **baseline 573 ms (21% SLO) → QoS 72 ms (100%) → QPC 123 ms (100%,
no hand-tuning)** — ~8× cut on real MCP infrastructure. Workload is the closed-loop generator
issuing real tool calls (not a live agent framework — no keys; not reproducible for a p99 table).
`make e11` (needs Node/npx + local Postgres).

**E12 — blind capacity identification on a real server (external validity, C-A).** Extends E11 by
removing the last piece of foreknowledge: the ground-truth limit is the off-the-shelf
`@modelcontextprotocol/server-postgres`'s *own* pool (node-pg default **c=10**, `max` unconfigured),
never disclosed to the controller. Told only `budget_cap=32`, the QPC probe settles at the smallest
lossless cap it enforces — **identifies c=8 blind (20% conservative, SLO-safe undershoot)** — while
an independent fine-grained throughput sweep `X(cap)` recovers the real knee at **c≈10**. Honest
scope: the headline is the probe's *actuated settled cap* (stable across runs), **not**
`estimator.capacity_est` (a noisy 0.80-threshold diagnostic that reads 32 here — recorded, not
claimed). Figure **F11**. `make e12` (needs Node/npx + local Postgres); `python -m
experiments.e12_blind_id --rebuild` recomputes F11's meta from saved results with no stack.

---

## 9. The Research Lab (frontend)
Directory: `lab/web` — **React 18 + TypeScript + Vite + Tailwind + zustand + React Flow**
(rebuilt from an older vanilla-JS UI). Backend: `lab/server.py` (FastAPI) spawns the stack as
child processes and streams telemetry over `/ws/telemetry` (2 Hz).

Pages (nav grouped Operate / Analyze / Records):
- **Dashboard** — live telemetry, KPIs, harness actuations (Start/Stop stack, load, controller).
- **Digital Twin** — React-Flow topology (clients → gateway → QoS layer → runtime → backends)
  with a live Telemetry HUD, Controller badge, and a per-node inspector. Fit reserves the
  top-right strip so no node hides behind the HUD.
- **Workflow Studio** — n8n-style pipeline editor on React Flow: **design → Compile & Deploy**
  (`api.control.config` → proxy), **live-sync** from telemetry (nodes mirror the controller's
  real weights/caps, pulse on change), **Experiment Runner** (per-tier agents, pattern
  steady/ramp/burst, duration, seed → reproducible `ExperimentRecord`; Start/Pause/Stop/Replay),
  a **Controller Inspector** (real decision data: trigger, objective+expected-gain,
  predicted-vs-observed p99 vs the SLO book, probe state, applied deltas — no invented
  numbers), drag-to-connect, and Reset.
- **Results** (route `/figures`) — surfaces the generated **publication figures**, the
  **evaluation statistics table**, and the **saved experiment results** (from `/api/figures`
  + `/api/results`). See §10.
- Traces, Metrics, Compare, Notebook, Sandbox, Experiments, Replay, Settings (some are
  demo/stub — see §13).

**Theme.** Single monochrome true-black theme (`#000` bg, white/grey ramp) via a semantic CSS
token system (`--bg/--surface/--text/--border/--interactive/...` as RGB channels so Tailwind
`bg-interactive/20` opacity works). **Exception:** charts use a light data-viz palette
(`--viz-*` / literal hex) so curves are distinguishable.

Backend endpoints of note: `/api/stack/*`, `/api/load/*`, `/api/controller/*`,
`/api/control/config`, `/api/inject/capacity`, `/api/traces`, `/api/results`, `/api/figures`,
`/ws/telemetry`, `/ws/experiment/{name}`, static `/paper` mount.

---

## 10. Paper pipeline (figures + statistics)
Everything the paper cites is **generated from saved data** — no screenshots, no hand-typed
numbers. `make paper` rebuilds it all. The full LaTeX paper is at `paper/tex/main.tex`
(~2340 lines, 13 sections + 3 appendices, 8 RQs, 87+ refs); `make latex` compiles it with tectonic.

- **`analysis/stats.py`** — non-parametric rigor: bootstrap percentile/mean CIs, Wilson
  proportion CIs, Student-t CI (for N-reps), **Mann–Whitney U**, **Cliff's δ** (+ magnitude),
  MAPE. Latencies are heavy-tailed/non-normal, so everything is rank-based.
- **`analysis/figures.py`** → `paper/figures/*.{pdf,png}` — F1 cliff, F2 interactive CDF,
  **F6 QPC-vs-static (headline)**, F7 shift timeline, F8 sim scale, F9 utilization, F10 real
  MCP servers (E11), F11 blind capacity identification (E12). Serif paper style, colourblind-safe
  palette, bootstrap-CI error bars. **Uses post-warmup windows matching the gates** (do not
  regress this — including warmup inflates QPC's p99 by the probing transient). F11 is data-only
  (regenerated from saved E12 results; `--only f11_blind_id` needs no stack).
- **`analysis/report.py`** → `paper/tables/evaluation.md` — per-policy/tier p99 (bootstrap
  CI), SLO compliance (Wilson CI), objective J, MWU significance + Cliff's δ. Framing is the
  honest one from §2/§8.
- **`experiments/repeat.py`** — the multi-rep runner (P8/G7): wraps the full-stack gate
  scripts, **randomizes policy order per rep**, snapshots each rep under `results/reps/…`,
  and aggregates to **mean ± Student-t 95% CI** over reps. Supports E7, E9, E12, E15.
  E13 (ablation) has its own `--reps 5` built-in. The *run* phase needs the testbed
  (Postgres + free ports); the *aggregate* phase runs anywhere.

`make figures` / `make stats` / `make paper` / `make latex` / `make test` / `make stats-all`
are the entry points. Deps: numpy, scipy, matplotlib (in `requirements.txt`). The novelty trail
lives in **`docs/16-novelty-audit.md`** (full 10-level audit, stress-tests, rejected claims,
defended statement) + **`scripts/arxiv_sweep.py`** (reproducible arXiv sweep → `results/arxiv_sweep.csv`);
re-run both right before submission — the agent-QoS space moves monthly.

---

## 11. Repository layout
```
dataplane/        proxy, scheduler (WFQ/SFQ), classifier, token bucket, decomposer
control/          qpc_controller, estimator, optimizer, qnetwork_model
simulator/        des_model (SimPy twin), calibrate, sweeps
experiments/      e1/e4/e6/e7/e8/e9 gate harnesses + e11 (real MCP) + e12 (blind capacity id) + e13 (ablation) + e15 (blind API) + e_adversarial (trust eval) + repeat.py (multi-rep runner)
backends/         api_stub (rate-limited, runtime-resizable); postgres; mcp_bridge (stdio↔HTTP, E11)
mcp_servers/      reference_server (stateless MCP; real backends or simulated)
load_generator/   runner (single-loop), mp_runner (one OS proc/agent), profiles
lab/              server.py (FastAPI orchestrator + telemetry), loadgen.py, web/ (React lab)
analysis/         stats.py, figures.py, report.py (+ legacy plot_degradation, e4_compare)
tests/            173 unit tests: classifier, scheduler, estimator, qnetwork, trust, optimizer, probe (run: make test)
scripts/          smoke_test.py, validate_model.sh (G3), validate_sim.sh (G5), run_e7.sh, run_e9.sh, run_e11.sh, run_e12.sh, run_e15.sh
trust/            trust engine, registry, policies, scanners, attestation, upstreams, assignments, guard
results/          measured CSVs + .meta.json + JSONL traces + qpc decision logs + reps/ (multi-rep)
paper/            tex/ (main.tex + refs.bib + figs/), figures/ (generated PDF+PNG), tables/ (generated evaluation.md)
docs/             01-overview … 15-trust-and-security, 16-novelty-audit, glossary (the written design docs)
deploy/           Dockerfile
MCP-QoS_Implementation_Plan.md   the full P0–P8 / G0–G7 plan + figure manifest F1–F13
Makefile          all dev/experiment/paper targets
```

---

## 12. Build & run
```bash
# Python env
make venv                         # or: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

# The Research Lab (UI)
make lab-build                    # build lab/web → dist
make lab                          # FastAPI serves UI + telemetry at http://127.0.0.1:8100
make lab-web                      # OR: Vite dev server on :5175 (HMR), proxies /api /ws /paper → backend
# lab/web dev loop:  cd lab/web && npx tsc --noEmit && npm run build

# Gates / experiments (need local Postgres on :5433 via `make pg-local`)
make smoke                        # G0
make e6                           # G3  (queueing model)
make e7                           # G4  (QPC vs static, headline)
make e8                           # G5  (simulator)
make e9                           # G6  (capacity shift)

# Paper artifacts (from saved results/, no stack needed)
make paper                        # → paper/figures/*.{pdf,png} + paper/tables/evaluation.md
make latex                        # → paper/tex/main.pdf (tectonic, 2 passes)
make test                         # → 173 unit tests (classifier, scheduler, estimator, qnetwork, trust, optimizer, probe)
make stats-all                    # → across-rep tables for E7/E9/E12/E15
make novelty                      # → re-runs the arXiv related-work sweep (scripts/arxiv_sweep.py)
python -m experiments.repeat --exp e7 --reps 5     # multi-rep stats (needs testbed)
python -m experiments.repeat --exp e9 --reps 5
python -m experiments.repeat --exp e12 --reps 3
python -m experiments.repeat --exp e15 --reps 5
```

---

## 13. Project status: done vs remaining
**Done & validated:** P0–P6, Gates **G0–G6 PASS**. Data plane, control plane (QPC),
simulator, E1/E4/E6/E7/E8/E9/E11/E12/E13/E15 with saved results. React lab (Dashboard, Digital
Twin, Workflow Studio, Results). Paper pipeline (stats + figures + tables + `make paper` + multi-rep
runner). Full LaTeX paper at `paper/tex/main.tex` (~2340 lines, 13 sections + 3 appendices, 8 RQs, 87+ refs,
compiled PDF). 173 unit tests across 7 modules.

**Remaining:**
- **P8 / G7 — statistical reps + final write-up (critical path).** 5 reps exist for E7/E9/E12/E15
  under `results/reps/`; E13 has built-in 5-rep aggregation. Need to run any additional reps,
  finalize the Discussion/Conclusion, and target-venue formatting.
- **E-adversarial full-stack run.** Framework exists (`experiments/e_adversarial.py`); needs
  proxy with `TRUST_ENABLED=1` + MCP server to generate detection-rate/overhead numbers.
- **P7 — physical cluster (partial).** Sim sweeps to 2000 agents exist; no real k8s multi-node.
- **Frontend stubs:** Settings (placeholder), Compare (demo data — not wired to real results),
  Notebook (mock). Deliberately frozen per the "freeze features, finish the paper" decision.
- **Deferred, documented, non-blocking:** constant-S model over-predicts in under-saturated
  regimes; multi-class model improves this for well-saturated operating points.

Rough completion: **research implementation ~95%**, **publication ~75–80%**.

---

## 14. Conventions, gotchas & design decisions
Read these before touching the code.

1. **Metrics exclude warmup.** Every experiment's `.meta.json` has `warmup_s`; the reported
   p99/compliance/objective use only `t_rel_s ≥ warmup_s`. **Including warmup inflates QPC's
   p99 by the controller's probing transient** (e.g. cliff QPC looks like 333 ms with warmup
   vs the real 124 ms). `analysis/figures.py` and `report.py` already filter — keep it that way.
2. **Don't overclaim.** The honest E7 story is "QPC adapts without foreknowledge; the natural
   fixed cap fails in mismatch" — *not* "QPC beats every static config." Static c=4 also
   passes both regimes here. The repo's stated principle: **surface only real data; never
   fabricate metrics, and don't overstate results.**
3. **Multi-process load generator** (`load_generator/mp_runner.py`, one OS process per agent)
   is used for all measured experiments — a single asyncio loop bottlenecks the *client* and
   hides real contention. `lab/loadgen.py` (single loop) is only for the interactive lab canvas.
4. **Ports.** Proxy defaults to **:8010** in E7/E9 (8000 is a common dev port; a foreign
   server there silently absorbed load in an earlier run — health checks now verify it's
   *our* proxy). Lab: 8100 (served build) / 8150 (preview) / 5175 (Vite dev).
5. **`/control/config` is the actuator boundary.** Both the QPC controller and the lab
   Workflow Studio reconfigure QoS through it (`{qos_enabled, weights, caps}`). Backend ids
   are `postgres`, `external_api`, `fs` (the UI's `api_cap` maps to `external_api`).
6. **CSS `var()` works in SVG attributes** in this app (committed code relies on
   `stroke="var(--line2)"`), and **ECharts uses the SVG renderer** so chart colours resolve
   `var()` too — but ECharts *parses* colour strings in JS, so the chart series use **literal
   hex** (`analysis`/frontend), not `var()`, to be safe.
7. **Frontend verify loop:** `cd lab/web && npx tsc --noEmit && npm run build`. Serve a fresh
   build with `.venv/bin/uvicorn lab.server:app --host 127.0.0.1 --port 8150` (static build —
   reload after changes; Vite `:5175` has HMR).
8. **Reference server & backends degrade gracefully** — `mcp_servers/reference_server.py`
   simulates backend latency if Postgres / the API stub aren't up, so the stack boots without
   them (but measured experiments need the real Postgres for genuine contention).
9. **Everything paper-facing is generated.** If you change a result, run `make paper`; never
   hand-edit `paper/figures` or `paper/tables`.

---

## 15. Glossary
- **MCP** — Model Context Protocol; JSON-RPC `tools/call` interface agents use to invoke tools.
- **Tier** — interactive / batch / background priority class (from `X-Agent-Tier`).
- **WFQ / SFQ** — (Start-time) Weighted Fair Queuing; the proxy scheduler.
- **Admission cap** — per-backend concurrency limit the controller sets.
- **QPC** — QoS Placement Controller (the headline contribution, C-A).
- **Placement** — the choice of `(qos_enabled, WFQ weights, admission caps)` the controller
  actuates each interval.
- **Objective `J = Σ v_π·β_π`** — weighted SLO attainment (max 1.8); `β` is predicted
  compliance (sigmoid of p99 margin vs the tier SLO).
- **Cliff regime / mismatch regime** — E7's two settings; same load, different backend
  concurrency (pool=8 vs pool=1).
- **Capacity shift** — E9's runtime cut in backend concurrency; QPC must re-identify.
- **Digital twin** — the calibrated SimPy simulator (C-E).
- **Gate (G0–G7)** — a pass/fail validation milestone.
- **MAPE** — mean absolute percentage error (model/sim validation metric; target ≤ 20%).
