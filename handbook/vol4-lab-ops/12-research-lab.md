# Chapter 12 — The Research Lab (Frontend)

> *Observe, design, analyze — three verbs, three surfaces. The lab turns the actuator boundary
> into something a human can drive, and the controller's decisions into something a human can
> read.*

The Research Lab is the interactive face of MCP-QoS: a React app that renders live telemetry,
lets you design and deploy QoS placements by hand, and surfaces the generated paper artifacts.
It exists because the control loop (Chapter 7) is otherwise invisible — the lab makes the
classify → schedule → admit → adapt story *watchable*, and it does so by speaking the exact same
`/control/*` protocol the QPC controller does.

---

## 12.1 Stack and shape

**`lab/web`** — React 18 + TypeScript + Vite + Tailwind + **zustand** (state) + **React Flow**
(topology graphs). **`lab/server.py`** — a FastAPI orchestrator that spawns the whole stack
(server, backends, proxy, controller) as child processes and streams telemetry over
`/ws/telemetry` at ~2 Hz. The routing (`lab/web/src/routes.tsx`) lazy-loads twelve pages under an
`AppShell` whose nav is grouped **Operate / Analyze / Records**:

| Group | Pages (route) |
|---|---|
| **Operate** | Dashboard `/` · Digital Twin `/twin` · Workflow Studio `/workflow` · Sandbox `/sandbox` |
| **Analyze** | Trace Explorer `/traces` · Metrics `/metrics` · Compare `/compare` · Replay `/replay` |
| **Records** | Experiments `/experiments` · Results (Figures) `/figures` · Notebook `/notebook` · Settings `/settings` |

State lives in four zustand stores (`store/`): **`telemetryStore`** (the `/ws/telemetry` feed —
the live source of truth), `experimentStore`, `sessionStore`, `uiStore`. The telemetry store is
what every live surface subscribes to, so the Dashboard KPIs, the Twin's HUD, and the Workflow
Studio's node badges all reflect the *same* 2 Hz truth.

## 12.2 The single monochrome theme

The whole UI is a **true-black monochrome** design (Chapter's-worth of care in `index.css`): a
three-layer semantic token system where each theme defines only space-separated **RGB channel
triples** (`--interactive-rgb: 240 240 243`), a base layer derives the color form once
(`--interactive: rgb(var(--interactive-rgb))`), and a legacy-alias layer keeps older class names
working. Channels (not hex) are used so Tailwind's `<alpha-value>` works — `bg-interactive/20`
resolves to `rgb(var(--interactive-rgb) / 0.2)`. The *only* colored surface is the **data-viz
palette** (`--viz-int` green, `--viz-batch` blue, `--viz-controller` purple, …): chart curves must
be distinguishable, so they get light tints that survive against true black while the UI chrome
stays grayscale.

⚠️ **A committed gotcha to respect** (Chapter 14 of `CLAUDE.md`): `var()` works in SVG attributes
here (`stroke="var(--line2)"`), and ECharts uses the SVG renderer so it *resolves* `var()` — but
ECharts *parses* color strings in JS, so chart **series use literal hex**, not `var()`, to be
safe. Follow that split when adding charts.

## 12.3 Digital Twin — the observe surface

**`components/architecture/DigitalTwin.tsx`** is a React-Flow graph of the real topology:
clients → gateway → QoS layer (classifier → WFQ → admission → controller) → runtime → backends. It
is the "internal SRE tool" surface. Its parts (all grounded in the recent work):

- **A live Telemetry HUD** (top-right) and a **Controller badge** — subscribed to `telemetryStore`,
  so the graph breathes with the real 2 Hz feed. `fitView` reserves the top-right strip
  (`right: '236px'`) so no node ever hides behind the HUD.
- **A Node Inspector** overlay (`overlays/NodeInspector.tsx`) — click any node to open a panel of
  its real state: for the admission controller, its current policy/cap/queue/accepted/rejected and
  the controller's live proposal; for a backend, its per-tool KPIs. This turns a static topology
  into an *interactive research instrument* — the headline of the recent UI push.
- **A collapsible QoS layer** — a `qosCollapsed` toggle (`DigitalTwin.tsx:49`) that filters the
  classifier/WFQ/admission/controller nodes into a single "QoS Pipeline" block and reroutes the
  edges through it, or expands them back out. Collapsed = "QoS Layer · Healthy"; expanded = the
  full internal pipeline. It keeps the graph legible at both altitudes.
- **Edge flow animation** — tier-colored moving dots along the edges (the `FlowEdge` type),
  so you can *see* traffic move client → gateway → admission → backend.

## 12.4 Workflow Studio — the design surface

**`pages/WorkflowStudio`** is deliberately *separate* from the Digital Twin: the Twin is for
**observing** a running system; the Studio is for **designing** one. It is an n8n/Langflow-style
pipeline editor on React Flow where you:

- **Design → Compile & Deploy** — lay out a pipeline and push it to the proxy via
  `api.control.config` (the same `POST /control/config` the QPC uses). You are hand-authoring a
  placement `(qos_enabled, weights, caps)`.
- **Live-sync** — nodes mirror the controller's *real* weights/caps from telemetry and pulse on
  change, so when the QPC re-places, the Studio shows it.
- **Experiment Runner** — configure per-tier agents, a pattern (steady/ramp/burst), duration, and
  seed → a reproducible `ExperimentRecord`; Start/Pause/Stop/Replay. This is `lab/loadgen.py`
  driven from the UI (single-loop, lab-rate — Chapter 9's caveat applies: it's for the canvas, not
  measurement).
- **Controller Inspector** — the explainability panel: it reads `results/scratch/qpc_lab.jsonl` and shows
  *real* decision data — the trigger, the objective + expected gain, predicted-vs-observed p99
  against the SLO book, the probe state, and the applied deltas. **No invented numbers** — every
  field traces to a controller log line (Chapter 7's audit trail).

## 12.5 Results, and the honest stub inventory

**Results** (`/figures`) surfaces the generated **publication figures**, the **evaluation
statistics table**, and the **saved experiment results** from `/api/figures` + `/api/results`. It
is a window onto the paper pipeline (Chapter 10), not a re-implementation — it serves exactly what
`make paper` produced, so the UI can never drift from the paper's numbers.

⚖️ **Honest scope — what's real vs. demo.** Per the "freeze features, finish the paper" decision,
several pages are deliberately stubbed and labelled as such: **Settings** (placeholder),
**Compare** (demo data, not wired to real results), **Notebook** (mock). The real, wired surfaces
are Dashboard, Digital Twin, Workflow Studio, and Results. Do not cite the stubs as capabilities;
they are scaffolding held frozen on purpose.

## 12.6 The backend orchestrator

**`lab/server.py`** (FastAPI) is what makes the lab a one-click environment. Endpoints of note:
`/api/stack/*` (spawn/stop the stack), `/api/load/*` (start/stop load), `/api/controller/*`
(start/stop the QPC), `/api/control/config` (proxy passthrough), `/api/inject/capacity` (E9's
shift knob from the UI), `/api/traces`, `/api/results`, `/api/figures`, the `/ws/telemetry` and
`/ws/experiment/{name}` websockets, and a static `/paper` mount. It spawns the same processes the
Makefile does — the lab is a GUI over the same stack, not a parallel implementation.

---

## Key takeaways

- The lab is **three verbs**: **observe** (Digital Twin), **design** (Workflow Studio), **analyze**
  (Results/Metrics/Traces) — and it drives the system through the *same* `/control/*` protocol as
  the QPC.
- **`telemetryStore`** (zustand + `/ws/telemetry`, 2 Hz) is the single live source of truth every
  surface subscribes to.
- The recent UI push made the Twin an **interactive instrument**: a **Node Inspector**, a
  **collapsible QoS layer**, a live HUD/Controller badge, and tier-colored edge-flow.
- **Workflow Studio ≠ Digital Twin**: design vs. observe; its **Controller Inspector** shows real
  decision data from the QPC log — no invented numbers.
- **Results** serves exactly what `make paper` produced, so UI and paper can't drift.
- Theme is a **monochrome semantic-token** system (RGB channels for Tailwind alpha); charts are the
  only colored surface, and use **literal hex** (ECharts parses colors in JS).
- Stubs (Settings, Compare, Notebook) are frozen on purpose — labelled, not claimed.

## Design decisions

| Decision | Why | Alternative rejected |
|---|---|---|
| Studio separate from Twin | design vs. observe are different tasks | one mega-page (mode-confusion) |
| Drive proxy via `/control/config` | reuse the actuator boundary; UI == controller | a bespoke UI-only control path |
| Controller Inspector reads the real log | explainability with no fabricated numbers | synthesized "plausible" decision text |
| RGB-channel tokens | Tailwind `<alpha-value>` opacity works | hex tokens (no alpha compositing) |
| Freeze stubs, finish the paper | focus; honesty about what's wired | half-build every page |

## References

- Project docs: [`docs/13-research-lab.md`](../../docs/13-research-lab.md); `CLAUDE.md` §9, §14.
- React Flow, zustand, Vite, Tailwind documentation.

## Links to the implementation

- Routing & pages — [`lab/web/src/routes.tsx`](../../lab/web/src/routes.tsx), [`lab/web/src/pages/`](../../lab/web/src/pages/)
- Digital Twin (Node Inspector, collapsible QoS) — [`lab/web/src/components/architecture/DigitalTwin.tsx`](../../lab/web/src/components/architecture/DigitalTwin.tsx)
- Telemetry store — [`lab/web/src/store/telemetryStore.ts`](../../lab/web/src/store/telemetryStore.ts)
- Orchestrator — [`lab/server.py`](../../lab/server.py); lab load generator — [`lab/loadgen.py`](../../lab/loadgen.py)

---

*Next: Chapter 13 — deployment and operations. How to run the stack, the production gaps, and how
the design would map onto a real cluster.*
