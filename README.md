# MCP-QoS — Cross-Layer QoS Placement for MCP Tool Serving

Research code for the MSc thesis *"Where Should Agent QoS Live? A Cross-Layer QoS
Placement Controller for Model Context Protocol Tool Serving under Multi-Agent Load."*

> **Design & rationale:** see [`MCP-QoS_Implementation_Plan.md`](MCP-QoS_Implementation_Plan.md)
> (contributions, honest novelty position, formal models, experiments, gates).
> **Status:** Phase 0 / early Phase 1 — runnable vertical slice (reference server →
> proxy with latency decomposition → load generator). Scheduler, control plane,
> queueing model, and simulator are scaffolded per phase.

## What runs today
- **Stateless reference MCP server** (`mcp_servers/reference_server.py`) — JSON-RPC
  `tools/call` with configurable-latency tools and effect classes.
- **MCP-QoS proxy** (`dataplane/proxy.py`) — classifier + per-component latency
  decomposer + forwarder. Token bucket / WFQ / backend admission are explicit
  PASS-THROUGH stubs (Phases 2–3).
- **Load generator** (`load_generator/runner.py`) — N concurrent agents, tier
  profiles, CSV + p50/p95/p99 summary (E1 driver).

## Quick start (single machine, no Docker)
```bash
make venv                 # create .venv and install deps
make smoke                # Gate G0: stateless round-trip + trace verification
```
Then, in two shells:
```bash
make server               # terminal 1  (port 8001)
make proxy                # terminal 2  (port 8000)
make load N=20 TIER=interactive   # terminal 3
```
Run the E1 degradation sweep (server + proxy running):
```bash
make e1                   # N = 1,5,10,25,50 -> results/e1_n*.csv + table (F1)
```

## Phase 1: real contended backends (the degradation cliff)
The reference server routes `db_query_*`/`write_record` to a **bounded Postgres pool**
and `slow_api` to a **rate-limited API stub**. Bounded pool/concurrency is what creates
real queueing under load (the asyncio.sleep slice could not).
```bash
make pg                    # start + seed Postgres on :5433 (Docker)
make api                   # terminal A: rate-limited API stub (:8002)
make server                # terminal B: reference server (uses Postgres + stub)
make proxy                 # terminal C: proxy (:8000)
# db-heavy sweep -> real P99 cliff once N exceeds the pool size:
for n in 1 4 8 16 32 64; do make load N=$$n TIER=batch CALLS=10; done
make pg-down               # stop Postgres when done
```
Observed locally (pool=8): p99 climbs 12 ms (N=1) → 265 ms (N=32) → **1451 ms (N=64)** —
the queue-dominated cliff once concurrency crosses pool capacity (RQ1/CN5).

## Phase 2: scheduling protects interactive SLO under the cliff
The proxy now has a real scheduler (true virtual-time **WFQ** + **per-backend admission**,
CN2), toggled by `QOS_ENABLED`. The backend can be Docker (`make pg`) or **Docker-free**
(`make pg-local`, a throwaway local cluster on :5433). Reproduce the mixed-tier baseline (FIFO)
vs QoS comparison with the **multi-process load generator** (`--multiprocess`, one OS process per
agent — see the measurement note below):
```bash
make pg-local && make api &                                          # backends (no Docker)
make server DATABASE_URL=postgresql://$USER@127.0.0.1:5433/mcpqos    # server -> local cluster
QOS_ENABLED=0 MCP_TRACE_PATH=results/trace_baseline.jsonl make proxy # baseline, then:
python -m experiments.e4_qos_compare --interactive 8 --batch 28 --background 28 --calls 12 --multiprocess --label baseline
QOS_ENABLED=1 MCP_TRACE_PATH=results/trace_qos.jsonl make proxy      # qos, then re-run with --label qos
python -m analysis.e4_compare                                        # regenerates both tables from saved CSVs
make pg-local-down                                                   # stop the throwaway cluster
```
Each run writes `results/e4_<label>.csv` (+ `.meta.json`); `analysis.e4_compare` regenerates the
tables below from those files, so the numbers are reproducible, not hand-typed.

**Result — client-side end-to-end latency (the agent-visible metric; pool=8, 64 agents):**

| tier | base p99 | qos p99 | base SLO | qos SLO |
|---|--:|--:|---|---|
| interactive | 295 ms | **32 ms** | 90.6% FAIL | **100.0% PASS** |
| batch | 458 ms | 106 ms | 99.1% PASS | 100.0% PASS |
| background | 507 ms | 289 ms | best-effort | best-effort |

WFQ + backend-aware admission cut interactive **p99 295→32 ms (≈9×)** and lift compliance
**90.6% FAIL → 100% PASS**; batch stays within SLO; background absorbs the delay. The proxy-side
decomposition confirms the source (interactive queue ≈ 0, total p99 **285→26 ms**), and the
client-side p99 (32 ms) now tracks the proxy-side total (26 ms) — the load generator is no longer
the bottleneck. Proxy overhead p99 **0.35 ms** (Gate G2 ✓, single-agent idle).

| tier | base total p99 (proxy) | qos total p99 (proxy) | qos queue p99 |
|---|--:|--:|--:|
| interactive | 285 ms | **26 ms** | 9 ms |
| batch | 453 ms | 102 ms | 63 ms |
| background | 480 ms | 288 ms | 190 ms |

> **Measurement note (why one process per agent).** An earlier harness ran all 64 agents in a
> single asyncio event loop. Under load the *client* became event-loop-bound before the proxy did,
> so client-side latency was dominated by load-generator contention common to both modes and the
> QoS gain vanished end-to-end (single-loop: interactive p99 ~770→~875 ms, no improvement) even
> though the proxy-side gain was real. The multi-process generator (one OS process per agent, each
> with its own event loop + sockets) removes that artifact and matches real deployments where each
> client (IDE, desktop app, worker, CI) is a separate process. Drop `--multiprocess` to see the
> masked single-loop result. Harder regimes (higher contention) are where cost-weighted WFQ +
> adaptive throttle (Phase 3/4) matter next.

## Phase 3: queueing model predicts the cliff (Gate G3)
A closed queueing-network model (`control/qnetwork_model.py`, load-dependent MVA) predicts
per-call latency R(N) and locates the **contention-migration knee** N*=c·(1+Z/S) (CN3).
Validate it against the real backend in one command:
```bash
make e6        # local Postgres + server + E6 saturating-regime sweep, then teardown
```
Observed (pool c=4, think=0): predicted vs measured R(N) within **MAPE 7.4%**, knee at
N*=4 — **Gate G3 PASS**. Honest limitation: in the *under-saturated + cache-warming*
regime (large think time, fast query) real service time S drops under load, so the
constant-S model overpredicts — i.e. the model holds when the backend is the bottleneck.

## Full stack (alternative)
```bash
docker compose up         # proxy + server + redis + postgres + prometheus + grafana
```

## Layout
```
dataplane/   request path: proxy, classifier, decomposer (+ scheduler stubs)
mcp_servers/ stateless reference MCP server(s)
load_generator/ tier profiles + async runner (E1) + multi-process runner (mp_runner.py)
control/     control plane: estimator, queueing model, QPC/MPC, optimizer (Phases 3-4)
simulator/   calibrated discrete-event twin (Phase 5)
analysis/    figure/table generation from traces (plot_degradation, e4_compare)
deploy/      Dockerfile, compose, k8s/helm (added per phase)
scripts/     smoke_test.py (Gate G0)
```

## Roadmap (gates)
G0 stateless round-trip ✓ · G1 reproduce known characterization (real cliff shown;
multi-impl pending) · G2 proxy overhead <5ms ✓ (0.35ms) · G3 queueing-model error ≤ target ✓ (MAPE 7.4%) ·
**G4 controller ≥ best static** (next) · G5 simulator within error · G6 MPC beats static under
shift · G7 submission. See the plan's §11 / §15.
