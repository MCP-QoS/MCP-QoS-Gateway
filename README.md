<p align="center">
  <img src="lab/web/public/logo.png" alt="MCP-QoS" width="120" />
</p>

# MCP-QoS — Cross-Layer QoS Placement for MCP Tool Serving

Research code for the MSc thesis *"Where Should Agent QoS Live? A Cross-Layer QoS
Placement Controller for Model Context Protocol Tool Serving under Multi-Agent Load."*

> **Full documentation:** see [`docs/`](docs/README.md) — overview, architecture, data plane,
> control plane, backends/workload, experiments & gates, theory, configuration, roadmap, glossary.
> **Design & rationale:** see [`MCP-QoS_Implementation_Plan.md`](MCP-QoS_Implementation_Plan.md)
> (contributions, honest novelty position, formal models, experiments, gates).
> **Status:** Phases 0–6 complete (Gates G0/G2/G3/G4/G5/G6 PASS). Runnable stack: reference
> server → runtime-controllable proxy (classifier + latency decomposition + WFQ/admission) →
> load generator, plus the control plane (online estimator + queueing model + placement
> optimizer + MPC controller) and a calibrated SimPy twin. The controller adapts online to
> mid-run capacity shifts. Remaining: the write-up + statistics pass (P8, G7).

## What runs today
- **Stateless reference MCP server** (`mcp_servers/reference_server.py`) — JSON-RPC
  `tools/call` with real backends (Postgres, API stub) or configurable-latency fallbacks.
- **MCP-QoS proxy** (`dataplane/proxy.py`) — payload-semantic classifier + per-component
  latency decomposer + **virtual-time WFQ/SFQ scheduler + per-backend admission** +
  runtime `/control` API (all implemented; `qos_enabled` toggles enforcement).
- **Control plane** — online estimator + queueing model + placement optimizer + the
  **QoS Placement Controller** (`control/`), which identifies backend capacity by probing
  and re-places QoS online.
- **Simulator** — calibrated SimPy digital twin (`simulator/`), validated to the rig (G5).
- **Research Lab** — React app (`lab/web/`) + FastAPI backend (`lab/server.py`).
- **Paper pipeline** — `analysis/` + `make paper` regenerates all figures + stats from
  saved `results/`.
- **Load generators** — `load_generator/` (async + one-process-per-agent for measured runs).

## Quick start (single machine, no Docker)
```bash
make venv                 # create .venv and install deps
make smoke                # Gate G0: stateless round-trip + trace verification
# if port 8000 is busy: SMOKE_PROXY_PORT=8010 SMOKE_SERVER_PORT=8011 .venv/bin/python scripts/smoke_test.py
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

## Phase 4: the QoS Placement Controller adapts to the regime (Gate G4)
The control plane closes the loop. A runtime-controllable proxy exposes `GET /control/state`
(rolling per-tier / per-backend telemetry) and `POST /control/config` (set `qos_enabled`,
WFQ weights, per-backend admission caps). The **QoS Placement Controller** (`control/qpc_controller.py`)
runs a receding-horizon loop — observe → estimate (`control/estimator.py`) → identify backend
capacity → optimize placement (`control/optimizer.py`) → actuate — with hysteresis, min-dwell,
change-point override, and a safe static fallback. It sets the admission cap with **no
hand-tuning** by probing: it sweeps the cap down and reads throughput `X(cap)` to locate the
backend's real concurrency (the smallest cap that doesn't cost throughput).
```bash
make e7        # local PG + api stub; runs baseline/static8/static4/qpc across 2 regimes, then G4 report
```
Two regimes that differ **only** in the backend's real concurrency (`PG_POOL_MAX`):

| regime | pool | best static J | **QPC J** | interactive p99 (best static → QPC) | interactive SLO |
|---|--:|--:|--:|--|--|
| **cliff** | 8 | 1.797 | **1.795** | 95 ms → 124 ms | all pass (QPC 99.5%) |
| **mismatch** | 1 | 1.591 | 1.413 | 231 ms → **109 ms** | **QPC only** (static 88–96% FAIL) |

QPC identifies the pool online (**cap→8** in cliff, **cap→1** in mismatch) with no static
tuning. In the **cliff** regime it **ties the best static** (J 1.795 vs 1.797) → **Gate G4 PASS**
(the plan's expected "placement is easy here" branch). In the **mismatch** regime QPC is the
**only** policy that keeps the latency-critical interactive tier within SLO (p99 **109 ms @ 99.7%**
vs every static config at 181–231 ms and 88–96% — all FAIL), by pulling the cap to the real
pool size so the contended queue moves out to the WFQ-ordered proxy where interactive is
protected.

Honest limitation: on the throughput-weighted aggregate `J = Σ vπ·complianceπ`, a *balanced*
static cap wins the mismatch regime — at pool=1, protecting interactive necessarily starves
the volume tiers (a genuine capacity-limited tradeoff), and the controller's single-class
water-fill model can score the interactive protection but not the volume tiers' gain from a
larger gate, so it does not chase the balanced cap. Model-driven cap search is implemented
(`optimizer.solve(search_caps=True)`) and switches on once the multi-class closed-network
model lands (P6). This is the plan's designed-in R8 outcome: *when placement is capacity-bound,
the online capacity identification + interactive protection are the finding.*

## Phase 5: the simulator reproduces the rig, then scales past it (Gate G5)
A SimPy discrete-event twin (`simulator/`) models the exact topology — closed-loop agents →
proxy WFQ + per-backend admission → backend pool — with the WFQ gate implemented as correct
virtual-time SFQ. It is validated at two levels:
```bash
make e8        # engine sanity (sim vs analytical MVA) + Gate G5 (sim vs real backend), self-contained
python -m simulator.sweeps all   # large-scale sweeps the single node can't reach → results/sim_*.csv
```
- **Engine sanity:** in the single-station regime the sim reproduces analytical load-dependent
  MVA at **MAPE 0.6%** — the DES engine is correct.
- **Gate G5:** calibrating service time + spread from the uncontended point, the sim matches the
  real backend at **MAPE 5.5%** (≤20%) — **PASS**, tight through the saturating tail. (Under the
  heavy analytics query it still passes at ~18% but underpredicts the tail: the real backend's
  super-linear degradation, the same constant-S limitation as G3.)
- **Mixed-tier fidelity:** the twin reproduces the E4 result — QoS-on cuts interactive p99
  ~6× while batch absorbs the delay.

With the twin validated, the sweeps reach where the rig can't: with QoS, interactive holds
**~43 ms @ 100%** from 50 to **2000 agents** (baseline collapses to 40%); the bottleneck
**migrates** Postgres→external-API as the API workload grows while Postgres stays isolated; and
a **1000-agent noisy neighbour** can't break a victim tier's SLO (per-backend admission contains
the blast radius).

## Phase 6: the controller adapts to a mid-run shift (Gate G6, stretch)
A capacity shift changes the *optimal* config, so a static choice that was right becomes wrong.
The API stub is made runtime-resizable (`POST /admin/concurrency`); E9 injects a shift mid-run
(external-API concurrency **8 → 2**) and compares a **static** config (frozen at the pre-shift
optimum) against the **QPC** controller:
```bash
make e9        # static then qpc, each across the shift; then the G6 report
```

| policy | phase 1 (C=8) interactive SLO | phase 2 (C=2) interactive SLO |
|---|--:|--:|
| static | 98% PASS | **11% FAIL** (p99 452 ms) |
| **qpc** | 98% PASS | **100% PASS** (p99 221 ms) |

Both protect interactive before the shift; after it the static config keeps admitting 8 into a
backend serving 2 and interactive collapses, while QPC **re-identifies** the new capacity
(cap 8 → 2) and holds the SLO — **Gate G6 PASS**. This phase also fixed a latent Start-time
Fair-Queuing virtual-time bug in the real WFQ scheduler that the heavier single-backend workload
exposed (interactive protection is now correct under high-rate floods, not just low-rate ones),
which also sharpened the E7 result (QPC now delivers the best interactive p99 of any policy in
the hard mismatch regime).

## Paper artifacts (figures + statistics)
Everything the paper cites is **generated from saved data** — no screenshots, no hand-typed
numbers:
```bash
make paper       # → paper/figures/*.{pdf,png} + paper/tables/evaluation.md
make figures     # figures only     make stats   # stats table only
python -m experiments.repeat --exp e7 --reps 5   # multi-rep across-run CIs (needs testbed)
```
`analysis/stats.py` (bootstrap CIs, Mann–Whitney U, Cliff's δ), `analysis/figures.py` (6
publication figures, warmup-honest), `analysis/report.py` (evaluation table),
`experiments/repeat.py` (multi-rep runner). See [`docs/07-experiments-and-gates.md`](docs/07-experiments-and-gates.md).

## Research Laboratory
A control center for the whole project — boot the stack, drive load, run the controller,
inject failures, launch experiments, **design QoS pipelines**, and watch everything live.
It's a **React app** (`lab/web/`: React + TypeScript + Vite + Tailwind + React Flow) served by
a FastAPI backend:
```bash
make lab-build && make lab     # serve UI + telemetry at http://127.0.0.1:8100
make lab-web                   # or: Vite dev server on :5175 (hot reload)
```
Pages: **Dashboard** (live KPIs + harness actuations), **Digital Twin** (React-Flow topology +
telemetry HUD + controller inspector), **Workflow Studio** (n8n-style drag-connect editor →
Compile & Deploy → live-sync → experiment runner → controller inspector), **Results** (the
generated figures + stats + saved results). Single monochrome theme. See
[`docs/13-research-lab.md`](docs/13-research-lab.md).

## Full stack (alternative)
```bash
docker compose up         # proxy + server + redis + postgres + prometheus + grafana
```

## Layout
```
dataplane/   request path: proxy (+ /control API), classifier, decomposer, WFQ scheduler
mcp_servers/ stateless reference MCP server(s)
load_generator/ tier profiles + async runner (E1) + multi-process runner (mp_runner.py)
control/     control plane: estimator + queueing model + optimizer + QPC/MPC controller
simulator/   calibrated discrete-event twin: des_model + calibrate + sweeps (Phase 5, C-E)
lab/         Research Lab: FastAPI backend (server.py) + React app (web/)
analysis/    paper pipeline: stats.py, figures.py, report.py (+ legacy plot_degradation, e4_compare)
experiments/ e1/e4/e6/e7/e8/e9 gate harnesses + repeat.py (multi-rep statistics runner)
paper/       generated figures/ (PDF+PNG) + tables/ (evaluation.md) — rebuilt by `make paper`
deploy/      Dockerfile, compose, k8s/helm (added per phase)
scripts/     smoke_test.py (G0), validate_model.sh (G3), run_e7.sh (G4), validate_sim.sh (G5), run_e9.sh (G6)
```

See [`CLAUDE.md`](CLAUDE.md) for the full from-scratch-to-deep project reference, and
[`docs/14-related-work.md`](docs/14-related-work.md) for the scoop-check + novelty positioning.

## Roadmap (gates)
G0 stateless round-trip ✓ · G1 reproduce known characterization (real cliff shown;
multi-impl pending) · G2 proxy overhead <5ms ✓ (0.35ms) · G3 queueing-model error ≤ target ✓ (MAPE 7.4%) ·
**G4 controller ≥ best static ✓** (ties best static in the cliff regime; uniquely protects the
interactive SLO in the mismatch regime) · **G5 simulator within error ✓** (MAPE 5.5%) · **G6 MPC
holds SLO under shift ✓** (static drops to 5%, QPC holds 99%) · G7 submission (next). See the
plan's §11 / §15.

## Open source

MCP-QoS is open source under the [MIT License](LICENSE). Contributions are welcome —
see [CONTRIBUTING.md](CONTRIBUTING.md) for the dev setup, repository map, ground rules
(never fabricate data; warm-up stays excluded; verify with the gates), and the PR
checklist. Community standards: [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).

The **Research Handbook** — a ~70-page, four-volume deep reference (foundations,
architecture, evaluation, lab operations) — lives in [`handbook/`](handbook/README.md),
with the built PDF included.
