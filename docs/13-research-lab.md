# 13 — Research Laboratory

The **MCP-QoS Research Laboratory** is the control center for the whole project: a browser
app that boots the stack, drives load, runs the controller, injects failures, launches the
gate experiments, designs QoS pipelines, and shows everything live. It turns "open five
terminals and read JSONL" into one interface — the way Jaeger or Kubernetes Lens front a
complex system. It lives in [`lab/`](../lab/).

```bash
make lab-build && make lab      # build once, then serve UI + telemetry at http://127.0.0.1:8100
# or, for hot-reload development:
make lab-web                    # Vite dev server on :5175, proxies /api /ws /paper → backend
```

## Stack

- **Frontend** — `lab/web/`: **React 18 + TypeScript + Vite + Tailwind + zustand + React Flow**
  (this replaced the earlier single-file vanilla-JS page). Theme: a single monochrome
  true-black theme built on a **semantic CSS-token system** (`--bg / --surface / --text /
  --border / --interactive / …` as RGB channels so Tailwind opacity like `bg-interactive/20`
  works); adding a theme is one `[data-theme]` block. Chart series use a separate light
  data-viz palette so curves stay distinguishable against the black chrome.
- **Backend** — [`lab/server.py`](../lab/server.py): one FastAPI process that spawns the
  stub/server/proxy/controller/load as tracked child processes, polls the proxy's
  `/control/state` at 2 Hz, and broadcasts one telemetry frame to every browser over
  `/ws/telemetry`. Because it talks the same HTTP surfaces the experiments use
  (`/control/state`, `/control/config`, `/admin/concurrency`), **what the lab shows is what
  the controller sees.**

## Pages

Grouped in the nav as **Operate / Analyze / Records**.

- **Dashboard** — live KPIs (interactive p99 vs the 150 ms SLO, throughput, resources), the
  event feed, and **Harness Actuations**: Start/Stop the stack, load generator, and QPC
  controller.
- **Digital Twin** — the request path as a **React Flow** graph (clients → gateway → QoS layer
  {classifier → WFQ → admission → controller} → MCP runtime → backends), with animated
  per-tier packets, a live **Telemetry HUD**, a **Controller badge** (identifying / holding /
  regime-change), and a click-through **Node Inspector**. The fit reserves the top-right so no
  node hides behind the HUD.
- **Workflow Studio** — an **n8n-style pipeline editor** (drag nodes, drag ports to connect):
  - **Compile & Deploy** actuates the running proxy via `POST /api/control/config`
    (`{qos_enabled, weights, caps}`).
  - **Live-sync** — nodes mirror the controller's *real* weights/caps from telemetry and pulse
    when it changes; a drift banner + "Adopt live" reconcile design vs live.
  - **Experiment Runner** — per-tier agent counts, load pattern (steady/ramp/burst), duration,
    seed → a reproducible `ExperimentRecord`; Start / Pause / Stop / Replay.
  - **Controller Inspector** — the QPC's latest decision from real telemetry only (trigger,
    objective + expected gain, predicted-vs-observed p99 against the SLO book, probe state,
    applied deltas — no invented numbers).
  - **Reset** restores the default pipeline.
- **Results** (`/figures`) — the generated **publication figures**, the **evaluation
  statistics table**, and the **saved experiment results** (see below).
- **Traces / Metrics / Compare / Notebook / Sandbox / Experiments / Replay / Settings** —
  supporting views. (Compare/Notebook/Settings are demo/stub — see [10 — Roadmap](10-roadmap.md).)

## The Results page (paper artifacts in the UI)

The Results page surfaces the reproducible paper outputs, served by the backend:

- `GET /api/figures` lists the figures in `results/figures/*.png` and returns the
  `results/tables/evaluation.md` markdown; `results/figures/` is mounted at `/paper/figures`.
- It renders the figure grid (with PDF links), the statistics table, and a live table of
  saved `results/*.meta.json` (regime, policy, interactive p99, compliance, objective J).

Generate/refresh those artifacts with `make paper` (see [07 — Experiments & Gates](07-experiments-and-gates.md#paper-artifacts)).

## Backend endpoints

`/api/stack/{start,stop}` · `/api/load/{start,stop}` (accepts `{interactive,batch,background,
duration,seed,pattern}`) · `/api/controller/{start,stop}` · `/api/control/config` ·
`/api/inject/capacity` (the E9 capacity-shift injector) · `/api/traces` · `/api/results` ·
`/api/figures` · `/ws/telemetry` · `/ws/experiment/{name}` · static `/paper`.

[`lab/loadgen.py`](../lab/loadgen.py) is the lab's closed-loop generator; it gained
`--seed / --duration / --pattern {steady,ramp,burst}` for the Experiment Runner. Note the
multi-process generators stay authoritative for **measured** gate experiments (`make e6/e7/
e8/e9`); the lab's continuous load is for the live visualization, not for publication figures.

## Scope

The lab is a **research/ops + demonstration tool**, not part of the scientific contribution.
Measured gate numbers come from the headless experiment drivers; the lab launches and streams
them. Its value is making the work faster to run, easier to debug, and far easier to
demonstrate to a supervisor or reviewer.
