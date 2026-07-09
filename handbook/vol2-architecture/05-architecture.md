# Chapter 5 — System Architecture

> *Three planes, one clean actuator boundary. The data plane enforces; the control plane
> decides; the twin predicts. Nothing decides where it enforces except the controller.*

Volume I established the problem and the theory. Volume II is the system as built. This chapter
is the map: the three planes, how they communicate, the single boundary that makes the whole
thing controllable, and the conventions (ports, config surface) you need before the code
walkthroughs in Chapters 6–8.

---

## 5.1 The three planes

```
        CLIENTS (tiers)              DATA PLANE (dataplane/)                    BACKENDS
 interactive ─┐                ┌──────────────────────────────┐        ┌── Postgres (pool=c)
 batch ───────┼─ tools/call ──▶│ proxy.py                     │  ┌────▶├── External API (rate-limited)
 background ──┘  X-Agent-Tier  │  classify (classifier.py)    │  │     └── Filesystem
                               │  → [token_bucket.py]         │  │
                               │  → WFQ/SFQ + admission        │──┘     MCP SERVER(s) — stateless,
                               │     (scheduler.py)            │        route to real backends
                               │  → decompose (decomposer.py)  │        (mcp_servers/reference_server.py)
                               └───────┬───────────────▲───────┘
                        GET /control/state             │ POST /control/config
                        (telemetry, ~2 Hz)             │ {qos_enabled, weights, caps}
                                        ▼              │
        CONTROL PLANE (control/):  estimator.py → optimizer.py → qpc_controller.py
                                   (EWMA, X(cap))   (objective J)   (probe + MPC loop)

        TWIN (simulator/): des_model.py — SimPy model of the SAME topology, calibrated to
                           the testbed (calibrate.py), swept beyond it (sweeps.py).
```

- **Data plane** (`dataplane/`) — a transparent MCP proxy. It classifies, optionally polices
  rate, schedules with WFQ/SFQ, admits per backend, forwards to the unmodified MCP server, and
  records a latency decomposition. It **only enforces**; it never chooses a policy.
- **Control plane** (`control/`) — the QoS Placement Controller and its estimator/optimizer.
  It **observes** the data plane's telemetry, **identifies** each backend's capacity by
  probing, **optimizes** the placement, and **actuates** it. It calls the data plane; the data
  plane never calls it.
- **Twin** (`simulator/`) — a discrete-event SimPy model of the identical topology, calibrated
  to the physical testbed (Gate G5, ≤20% MAPE), used to sweep to scales the rig can't reach.
  It is independent of both other planes.

The dependency direction is strict and one-way: **control → data**, and the twin depends on
neither. That is what keeps the data plane a simple, fast enforcer and the controller a
swappable policy brain.

## 5.2 The actuator boundary: two endpoints

Everything hinges on two HTTP endpoints the proxy exposes. They are the entire contract between
the planes ([`dataplane/proxy.py:89`](../../dataplane/proxy.py), `:137`):

```
GET  /control/state?window_s=2.0   → telemetry: per-tier {rate, p50/p95/p99, ok_frac, queue},
                                     per-backend {rate, service floor, queue}, gate snapshot, mix
POST /control/config               → apply {qos_enabled, weights{tier→w}, caps{backend→c}}
```

`/control/state` aggregates a rolling window of per-call records into exactly the inputs the
estimator needs. `/control/config` applies any subset of the three actuators immediately (each
field independent; in-flight requests unaffected). This boundary is what lets **either** the
QPC controller **or** the lab's Workflow Studio reconfigure QoS live — they speak the same
protocol. Backend ids are canonical: `postgres`, `external_api`, `fs` (the UI's `api_cap` maps
to `external_api`).

⚖️ **Design consequence.** Because policy lives entirely behind `POST /control/config`, the
data plane has *no* policy code — no thresholds, no heuristics. You can replace the QPC with a
different controller, a hand-set static config, or a human clicking in the UI, and the data
plane is unchanged. This clean separation is why the experiments can A/B *the same workload*
across baseline / static / QPC by only changing who writes to that endpoint.

## 5.3 Request lifecycle through the proxy

Follow one `tools/call` through [`dataplane/proxy.py:154`](../../dataplane/proxy.py) (`proxy()`),
which is instrumented at every boundary with `perf_counter_ns` timestamps:

```
 t_received  ─ read body, parse JSON                    → serialize_ms
 (classify)  ─ classifier.classify(headers, body)       → tier / cost / effect / backend / dedup
 (if QoS on) ─ [token_bucket.allow] then                  
               sched.acquire(backend, tier)             → queue_ms  (real WFQ wait)
 t_dispatched─ httpx POST to MCP_SERVER_URL             
 t_forwarded ─ backend responded                        → exec_ms   (forwarded call)
 (parse)     ─ read result, server_exec_ms, ok
 t_completed ─ finally: gate.release()                  
             ─ append to _window (telemetry) + trace    → proxy_overhead = total − exec − queue
```

Two modes share this path so the evaluation can compare like-for-like:

- **`qos_enabled=0` (baseline)** — classify + measure + forward. No scheduling, no admission.
  This is pass-through FIFO — the control condition that exhibits the cliff.
- **`qos_enabled=1` (QoS)** — classify → (optional token bucket) → WFQ + per-backend admission
  → forward → release. The treatment condition.

Because both modes classify and measure identically, the *only* difference between baseline and
QoS is the scheduling+admission block — a clean experimental contrast.

## 5.4 The measured artifact: proxy overhead

The decomposition (Chapter 6) exists to answer a reviewer's first question: *does the proxy add
enough latency to matter?* Line 196 computes `proxy_overhead_ms = total_ms − exec_ms − queue_ms`
— everything that is neither the forwarded call nor legitimate WFQ queueing. Measured **p99 =
0.35 ms** (Gate G2, target < 5 ms). The proxy is effectively free; all the latency the user sees
is real backend work or deliberate queueing, never overhead. This matters because it means the
*results* reflect the *policy*, not proxy artifacts.

## 5.5 Ports, processes, and conventions

The stack is a handful of independent processes (this is what the lab's `lab/server.py`
orchestrates):

| Component | Default port | Notes |
|---|---|---|
| MCP reference server | `:8001` | stateless; routes to real backends or simulates |
| API stub | `:8002` | rate-limited, **runtime-resizable** concurrency (E9's shift knob) |
| **MCP-QoS proxy** | **`:8010`** | E7/E9 use 8010, not 8000 — see the gotcha below |
| Lab server (built UI) | `:8100` | FastAPI serves UI + `/ws/telemetry` |
| Lab preview / Vite dev | `:8150` / `:5175` | static preview / HMR dev |

⚠️ **The port gotcha.** The proxy defaults to **8010** in E7/E9 because 8000 is a common dev
port; in an earlier run a *foreign* server already on 8000 silently absorbed the load and
corrupted the measurement. Health checks now verify the thing on the port is *our* proxy
(`/healthz` returns our identity) before an experiment trusts it.

Two more conventions that recur:

- **Warmup is excluded from every metric.** Each experiment's `.meta.json` carries `warmup_s`;
  reported p99/compliance/objective use only `t_rel_s ≥ warmup_s`. Including warmup inflates
  QPC's p99 by the probing transient (Chapter 10). The figure/report pipeline already filters —
  do not regress this.
- **The multi-process load generator is authoritative.** Measured experiments use
  `load_generator/mp_runner.py` (one OS process per agent); a single asyncio loop bottlenecks
  the *client* and hides real contention. `lab/loadgen.py` (single loop) is only for the
  interactive lab canvas, where rates are far below the client's own knee.

---

## Key takeaways

- Three planes with a strict one-way dependency: **control → data**, twin independent. The data
  plane is a pure, fast enforcer; all policy lives in the controller.
- The entire inter-plane contract is **two endpoints**: `GET /control/state` (telemetry) and
  `POST /control/config` (`qos_enabled`, `weights`, `caps`). Either the QPC or the lab UI can
  drive it.
- Baseline vs QoS differ **only** in the scheduling+admission block on an otherwise identical
  classify-measure-forward path — a clean A/B.
- **Proxy overhead p99 = 0.35 ms** (Gate G2): results reflect policy, not proxy cost.
- Conventions that protect correctness: **exclude warmup**, use the **multi-process** load
  generator, and run the proxy on **:8010** with identity health checks.

## Design decisions

| Decision | Why | Alternative rejected |
|---|---|---|
| Policy only behind `/control/config` | swap controllers freely; clean A/B | policy thresholds in the data plane (couples the two) |
| Two-endpoint actuator boundary | minimal, sufficient for a control loop | a fat RPC/gRPC control API (needless surface) |
| Independent twin | validate + extrapolate without touching prod code | reuse the live proxy for sim (confounds the two) |
| Proxy on :8010 + identity check | avoid the silent-foreign-server failure | trust :8000 (bit us once) |

## Links to the implementation

- Proxy, both modes, telemetry & actuator endpoints — [`dataplane/proxy.py`](../../dataplane/proxy.py)
- Lab orchestrator (spawns the stack, streams telemetry) — [`lab/server.py`](../../lab/server.py)
- Multi-process load generator — [`load_generator/mp_runner.py`](../../load_generator/mp_runner.py)

---

*Next: Chapter 6 — the data plane in detail, with annotated walkthroughs of the classifier, the
SFQ scheduler (the start-tag fix in situ), and per-backend admission.*
