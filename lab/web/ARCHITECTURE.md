# MCP-QoS Research Laboratory — Frontend Architecture

Status: **design doc, written before implementation** (per the "architecture first" discipline).
This document defines the pages, navigation, component hierarchy, state management, WebSocket
data flow, data model, API contracts, visualization strategy, design system, and folder
structure for the Lab frontend. Implementation follows the roadmap in §13, module by module.

---

## 1. Positioning — what this is, and what it is not

The Lab is a **desktop-grade research platform** for MCP-QoS, in the spirit of Kubernetes Lens,
Jaeger, Grafana, and Wireshark — a single application to design experiments, drive load,
observe the running system as a live digital twin, explore per-request traces, inject
failures, compare baseline vs QoS, replay past runs, and export publication figures.

It is deliberately **separate from the scientific artifact**:

- The **headless experiment pipeline is untouched.** `make e6/e7/e8/e9`, the drivers in
  `scripts/`, and the reproducibility story (`docker compose up`, pinned deps, seeded
  workloads) do not depend on the Lab. A reviewer can reproduce every gate without ever
  running `npm`.
- The Lab is the one place we accept an **npm/Vite toolchain.** It lives in its own
  sub-project (`lab/web/`) and is a pure client of the existing FastAPI backend
  (`lab/server.py`) — which we keep as the orchestration + telemetry + experiment-streaming
  seam.
- A **zero-build fallback** remains: `lab/static/` (vanilla JS) is kept as a lightweight UI
  for environments without Node. The React app is the primary, full-featured platform.

```
                        headless science (unchanged)                Lab (this doc)
  make e6/e7/e8/e9 ──► drivers ──► results/*.jsonl,*.csv        ┌───────────────────────────┐
                                        ▲                        │  lab/web  (React + TS)     │
  lab/server.py (FastAPI) ─────────────┘  reads results,        │  ── talks only to ──►      │
     orchestrates stub/server/proxy/controller/load,            │  lab/server.py over HTTP   │
     streams telemetry + experiment stdout over WebSocket  ◄────┤  + WebSocket               │
                                                                 └───────────────────────────┘
```

---

## 2. Principles

1. **The Digital Twin is the product.** Every other view supports the central visualization.
   It should occupy the full workspace and feel alive (Wireshark/Packet Tracer, not a CRUD app).
2. **One source of truth per concern.** Telemetry, session/control, experiments, and UI state
   each live in a dedicated store; components subscribe to slices, never poll.
3. **The backend is the seam.** All process control and data go through `lab/server.py`. The
   frontend never shells out and never assumes co-location beyond `localhost`.
4. **Typed end to end.** Every WebSocket frame and API payload has a TypeScript type mirroring
   the Python producers; no `any` on the wire.
5. **Composable visualization.** React Flow for the node graph, ECharts for time series,
   purpose-built SVG/Canvas for the trace waterfall and queue animations. No single mega-canvas.
6. **Reproducible-ish UI.** Pin deps, commit a lockfile, no network calls except to the backend.

---

## 3. Tech stack + rationale

| Concern | Choice | Why |
|---|---|---|
| Build/dev | **Vite** | fast HMR, simple `server.proxy` to the FastAPI backend (no CORS) |
| Framework | **React 18 + TypeScript** | component model fits a 40+ node twin; types across the wire |
| Routing | **react-router 6** | page-based navigation (Lens/Grafana-style) |
| Node graph | **React Flow** | the correct tool for the twin: nodes, edges, pan/zoom, custom renderers |
| Charts | **Apache ECharts** (`echarts` + a thin wrapper) | dense, fast time-series + heatmaps |
| Animation | **Framer Motion** + rAF | edge packets, queue fills, transitions |
| State | **Zustand** | minimal, selector-based, no boilerplate; good for high-frequency telemetry |
| Styling | **Tailwind CSS** + CSS variables for theme tokens | fast, consistent; tokens drive light/dark |
| UI primitives | hand-rolled in a **shadcn/ui**-compatible style | self-contained scaffold; shadcn CLI can layer in later |
| Data fetching | native `fetch` + a small typed client; **TanStack Query** for `results`/`traces` polling | cache + refetch for notebook/traces |

**The one honest trade-off:** this adds a Node toolchain the rest of the repo avoids. We
contain it by (a) isolating it in `lab/web/`, (b) keeping the science headless, and (c) keeping
the vanilla fallback. `make lab` still launches the backend; `make lab-web` runs the Vite dev
server (or serves the built bundle).

---

## 4. Information architecture (pages & navigation)

Left nav rail (icon + label), like Lens. Persistent top bar shows stack status pills + global
run controls. Each page:

| # | Page | Route | Purpose |
|---|---|---|---|
| 1 | **Dashboard** | `/` | Overall health: stack status, live KPIs (interactive p99 vs SLO, throughput, gate load), quick-start (start stack / load / controller), recent results. The "cockpit". |
| 2 | **Digital Twin** | `/twin` | **The main attraction.** Full-screen live architecture: clients → MCP-QoS pipeline → stateless MCP servers → shared backends, with animated per-tier packets, node heatmaps, animated admission queues, click-through node internals, and a floating telemetry HUD + controller badge. |
| 3 | **Experiment Studio** | `/experiments` | Visual experiment builder (agents / backend / scheduler / failure → run) + one-click gate experiments (E6–E9) with streamed console; launches the headless drivers via the backend. |
| 4 | **Simulation Sandbox** | `/sandbox` | Drive the SimPy twin / model at scales the rig can't reach (100s–1000s of agents) without real LLMs; sliders for population, pool size, service time; live curves. |
| 5 | **Trace Explorer** | `/traces` | Jaeger-style per-request latency decomposition (CN5): waterfall of serialize / WFQ-queue / server-exec / parse / overhead, filterable by tier/tool/backend; click a request → span timeline. |
| 6 | **Telemetry / Analytics** | `/metrics` | Dense ECharts dashboards: per-tier percentiles over time, backend utilization, queue depths, controller decisions overlaid on the timeline. |
| 7 | **Compare** | `/compare` | Baseline vs QoS side by side (or two saved runs), synchronized time axis — the debugging killer feature. |
| 8 | **Notebook** | `/notebook` | Every experiment auto-captured: config, CSV/JSONL, figures, git commit, observations. Reads `results/*.meta.json`. |
| 9 | **Figure Generator** | `/figures` | Render publication figures (F1–F9) from saved results; export SVG/PNG/PDF with ACM styling. |
| 10 | **Replay** | `/replay` | Re-run a past experiment's telemetry timeline; scrub, watch packets/queues/failures/recovery like a recording. |
| 11 | **Settings** | `/settings` | Backend URL, theme, ports, refresh rates, feature flags. |

Not every page ships at once — see the roadmap (§13). Twin, Dashboard, Experiments, Traces,
Notebook are the first wave.

---

## 5. Folder structure

```
lab/web/
  ARCHITECTURE.md            ← this document
  index.html                 Vite entry
  package.json  package-lock.json
  vite.config.ts             + dev proxy: /api,/ws → http://127.0.0.1:8100
  tsconfig.json  tsconfig.node.json
  tailwind.config.ts  postcss.config.js
  public/
  src/
    main.tsx                 React root
    App.tsx                  Router + AppShell
    routes.tsx               route table (lazy-loaded pages)

    app/
      shell/                 AppShell, NavRail, TopBar, StatusPills, GlobalControls
      providers/             QueryClientProvider, ThemeProvider, ToastProvider

    pages/
      Dashboard/             index.tsx + local widgets
      DigitalTwin/           index.tsx (the flagship)
      Experiments/           index.tsx, ExperimentBuilder, ExperimentRunner
      Sandbox/               index.tsx
      TraceExplorer/         index.tsx, TraceWaterfall, SpanTimeline
      Metrics/               index.tsx
      Compare/               index.tsx
      Notebook/              index.tsx, RunCard
      Figures/               index.tsx
      Replay/                index.tsx
      Settings/              index.tsx

    components/
      architecture/          ← the Digital Twin (see §11)
        DigitalTwin.tsx      React Flow canvas host
        nodes/               ClientClusterNode, PipelineStageNode, ControllerNode,
                             ServerNode, BackendNode, ModeledNode
        edges/               FlowEdge (animated packets), ControlEdge, TapEdge
        overlays/            TelemetryHUD, ControllerBadge, Legend, NodeInspector
        viz/                 HeatRing, QueueStack, PacketLayer, useHeat()
        topology.ts          node/edge graph definition (positions, kinds, live flags)
      charts/                EChart (wrapper), Sparkline, PercentileChart, HeatmapChart,
                             UtilizationBars
      timeline/              Waterfall, Span, Ruler
      console/               StreamConsole (experiment stdout)
      common/                Button, Panel, Card, Slider, Toggle, Tabs, Pill, Kbd, StatDot

    store/                   Zustand stores (see §8)
      telemetryStore.ts
      sessionStore.ts
      experimentStore.ts
      uiStore.ts
      selectors.ts

    services/
      api.ts                 typed REST client (control, stack, results, traces)
      ws.ts                  telemetry WebSocket (reconnect, backpressure)
      experimentSocket.ts    per-experiment stdout stream
      backend.ts             base URL resolution + health

    types/                   the wire data model (see §6)
      telemetry.ts  control.ts  trace.ts  results.ts  topology.ts  index.ts

    theme/
      tokens.ts              design tokens (colors, spacing, radii, type scale)
      tiers.ts               tier → color map (single source)
      heat.ts                utilization → color ramp

    hooks/
      useTelemetry.ts  useStackStatus.ts  useTraces.ts  useResults.ts
      useAnimationFrame.ts  useElementSize.ts

    utils/
      format.ts  percentile.ts  color.ts  math.ts
```

---

## 6. Data model (TypeScript types on the wire)

Mirror the Python producers exactly. Key shapes (`src/types/`):

```ts
// telemetry.ts — one /ws/telemetry frame (produced by lab/server.py _poll_telemetry)
export interface Frame {
  ts: number;
  stack: Record<'stub'|'server'|'proxy'|'controller'|'load', boolean>;
  state: ControlState | null;          // proxy /control/state
  stub: StubHealth | null;             // api stub /healthz
  server: ServerHealth | null;         // reference server /healthz
  controller: ControllerDecision | null; // latest qpc log line
}
export interface ControlState {
  config: { qos_enabled: boolean; weights: Record<Tier, number>;
            gates: Record<BackendId, Gate>; };
  per_tier: Record<Tier, TierStat>;
  per_backend: Record<BackendId, BackendStat>;
  mix: Record<Tier, Record<BackendId, number>>;
  window_s: number;
}
export interface Gate { capacity: number; in_flight: number; waiting: number; }
export interface TierStat { n:number; rate_rps:number; ok_frac:number;
  mean_ms:number; p50_ms:number; p95_ms:number; p99_ms:number; mean_queue_ms:number; }
export interface BackendStat { n:number; rate_rps:number; mean_server_ms:number;
  p10_server_ms:number; min_server_ms:number; mean_exec_ms:number; mean_queue_ms:number; }

// trace.ts — one /api/traces row (proxy decomposer Sample, CN5)
export interface TraceSample { ts_ns:number; tier:Tier; tool:string; cost_class:string;
  effect_class:string; backend_id:BackendId; serialize_ms:number; queue_ms:number;
  exec_ms:number; server_exec_ms:number; parse_ms:number; proxy_overhead_ms:number;
  total_ms:number; ok:boolean; }

// control.ts
export type Tier = 'interactive'|'batch'|'background';
export type BackendId = 'postgres'|'external_api'|'fs'|string;
export interface ControllerDecision { ts:number; applied?:{qos_enabled:boolean;
  weights:Record<Tier,number>; caps:Record<BackendId,number>};
  probe?:Record<BackendId,{phase:string;cap:number}>;
  capacity_shift?:BackendId[]; regime_change?:boolean; identifying?:boolean;
  placement_changed?:boolean; estimates?:unknown; proposal?:unknown; }
```

Types are generated-by-hand and kept in lockstep with the Python side; a future task can emit
them from the FastAPI OpenAPI schema.

---

## 7. API & WebSocket contracts (backend: `lab/server.py`)

REST (all under the dev proxy so the app calls same-origin `/api/...`):

| Method | Path | Body | Returns |
|---|---|---|---|
| POST | `/api/stack/start` | `{qos, api_concurrency}` | `{started}` |
| POST | `/api/stack/stop` | — | `{stopped}` |
| POST | `/api/load/start` | `{interactive,batch,background}` | `{started}` |
| POST | `/api/load/stop` | — | `{stopped}` |
| POST | `/api/controller/start` \| `/stop` | — | `{started}`/`{stopped}` |
| POST | `/api/control/config` | `{qos_enabled?,weights?,caps?}` | proxy config |
| POST | `/api/inject/capacity` | `{value}` | `{concurrency}` |
| GET | `/api/traces?n=` | — | `{traces: TraceSample[]}` |
| GET | `/api/results` | — | `{results:[{file,mtime,meta}]}` |

WebSocket:

| Path | Direction | Payload |
|---|---|---|
| `/ws/telemetry` | server→client @2 Hz | `Frame` |
| `/ws/experiment/{name}` | server→client | stdout lines (text), ends with `[… finished, exit N]` |

New endpoints the roadmap adds to the backend (documented here so the contract is stable):
`/api/replay/{run}` (frame timeline for a saved run), `/api/figures/{id}` (render a figure),
`/api/sandbox/run` (drive the simulator).

---

## 8. State management (Zustand)

Four stores, selector-subscribed; high-frequency telemetry never causes app-wide re-render.

- **`telemetryStore`** — the latest `Frame`, plus rolling ring buffers (p99, throughput,
  per-backend util, controller decisions) capped at N samples. Fed by `ws.ts`. Exposes
  selectors: `useInteractiveP99()`, `useTierStat(tier)`, `useGate(backend)`, `useSeries(key)`.
  Components subscribe to the *slice* they render, so a node re-renders only when its datum
  changes.
- **`sessionStore`** — stack/process status, current control config (qos, weights, caps),
  desired-vs-actual, and the action creators that call `api.ts` (`startStack`, `runLoad`,
  `startController`, `setConfig`, `injectCapacity`). Optimistic UI + reconcile from frames.
- **`experimentStore`** — which gate/experiment is running, its streamed log lines, exit
  status; drives the console and the "experiment owns the ports" lock.
- **`uiStore`** — active page, theme, inspector target (selected node), drawer open/closed,
  Twin view options (show queues/heat/labels), Compare selection.

Data flow: `ws.ts` → `telemetryStore.setFrame()` → selectors → components. Actions:
component → `sessionStore` action → `api.ts` → backend → next frame reconciles state.

---

## 9. WebSocket data flow

```
lab/server.py _poll_telemetry (2 Hz)
        │  Frame (JSON)
        ▼
   ws.ts  ──(reconnect, drop-if-behind)──►  telemetryStore.setFrame(frame)
        │
        ├─ ring buffers updated (p99, tput, util, decisions)
        ▼
   selectors (memoised)
        ├─► DigitalTwin nodes  (heat, sublabels, queues)   — subscribe per node id
        ├─► TelemetryHUD       (p99 vs SLO, throughput)
        ├─► ControllerBadge    (probe phase, caps, shift)
        └─► Dashboard KPIs / Metrics charts
   requestAnimationFrame loop (PacketLayer) reads latest per-tier rate → spawns packets
```

Backpressure: the store keeps only the newest frame for render; the rAF packet layer is
decoupled from the 2 Hz frame cadence so motion stays smooth. Experiment stdout uses a
separate socket so a long run never blocks telemetry.

---

## 10. Visualization strategy

- **Digital Twin** → React Flow. Custom node types (client cluster, pipeline stage,
  controller, server, backend, modeled) as React components; custom edges render the animated
  packet flow. Node heat is a `HeatRing` (outer stroke colored by `useHeat(util)`); admission
  queues are a `QueueStack` of small rects (count = waiting). Pan/zoom/fit built in.
- **Packets** → a dedicated `PacketLayer` on an SVG/Canvas overlay above edges, driven by a
  single rAF loop; spawn rate ∝ measured per-tier `rate_rps`, colored by tier, routed
  clients→pipeline→server→backend(by live `mix`). Decoupled from React re-render.
- **Time series** (Dashboard, Metrics, Compare) → ECharts via a thin `<EChart>` wrapper
  (dispose-safe, theme-aware): per-tier percentile lines, backend utilization stacked areas,
  queue-depth, controller-decision markers on a shared time axis.
- **Trace waterfall** (Trace Explorer) → purpose-built SVG rows (grid: meta | stacked segment
  bar | total), segments = the 5 decomposition stages, tier-colored left rule; click → a
  `SpanTimeline` (Jaeger-style spans for that one request).
- **Heatmap** → shared `theme/heat.ts` ramp (idle→green→yellow→orange→red) used by nodes,
  utilization bars, and the ECharts heatmap, so "hot" means the same everywhere.
- **Animation** → Framer Motion for enter/exit and state transitions (e.g., a node flashing on
  capacity injection); rAF for continuous flow.

---

## 11. Digital Twin — component hierarchy (the 40+ components)

```
<DigitalTwin>                         React Flow host; loads topology.ts, wires store
 ├─ <ReactFlow>
 │   ├─ nodes (custom types)
 │   │   ├─ <ClientClusterNode>       tier group (Claude/Cursor/… ; rate, p99)  ×3
 │   │   │    └─ <HeatRing> <NodeSub> <MemberList>
 │   │   ├─ <PipelineStageNode>       Classifier / WFQ / Admission / SLO Monitor ×4
 │   │   │    └─ <HeatRing> <QueueStack> <NodeSub>
 │   │   ├─ <ControllerNode>          QPC; probe phase, caps, shift indicator
 │   │   ├─ <ServerNode>              Python MCP (live) / Node / Go (modeled)   ×3
 │   │   └─ <BackendNode>             Postgres / external_api / fs (live)       ×N
 │   │        └─ <HeatRing> <QueueStack> <PoolMeter>
 │   │   └─ <ModeledNode>             Redis / Vector DB / GitHub / Slack (dimmed)
 │   ├─ edges (custom types)
 │   │   ├─ <FlowEdge>                solid; hosts packet motion
 │   │   ├─ <ControlEdge>             dashed accent (controller → WFQ/Admission)
 │   │   └─ <TapEdge>                 dotted (Admission → Monitor → Controller)
 │   ├─ <PacketLayer>                 rAF packet spawner/animator (overlay)
 │   ├─ <Background> <Controls> <MiniMap>   (React Flow built-ins, themed)
 ├─ overlays
 │   ├─ <TelemetryHUD>                floating: interactive p99 + spark, throughput, tier bars
 │   ├─ <ControllerBadge>             floating: QPC state + applied caps
 │   ├─ <Legend>
 │   └─ <NodeInspector>               popover/side panel on node click (rich internals + queue viz)
 └─ hooks: useTopology(), useHeat(), usePackets(), useNodeDatum(id)
```

`topology.ts` is the single declarative graph (node id → kind/position/live/label/backendId;
edges with style). Adding a backend or server is a one-line change there.

---

## 12. Design system

- **Tokens** (`theme/tokens.ts` → CSS variables): background layers (`--bg`, `--panel`,
  `--panel2`, `--glass`), lines, ink/muted/dim text, radii (8/10/11), spacing scale, the mono
  + sans stacks. Dark-first; a light theme swaps token values.
- **Tier colors** (single source, `theme/tiers.ts`): interactive `#4ee39b`, batch `#54a6ff`,
  background `#98a2b3`. Accent (proxy/control) `#b98cff`.
- **Heat ramp** (`theme/heat.ts`): idle `#33475a` → green `#4ee39b` → yellow `#ffc24b` →
  orange `#ff8a3d` → red `#ff5d5d`.
- **Surfaces**: glassmorphism for floating HUD/badges (`backdrop-filter: blur`); solid panels
  for rails/drawers; 46px-grid faint backdrop on the Twin stage.
- **Type**: SF/system sans for UI, SF Mono/JetBrains for numbers and code.
- Tailwind maps these tokens to utilities; primitives in `components/common` enforce them.

---

## 13. Implementation roadmap (module by module)

**M0 — Scaffold & infra** (this milestone): Vite+TS project, Tailwind + tokens, router +
`AppShell`/`NavRail`/`TopBar`, the four stores, `services/ws.ts` + `api.ts`, the type model,
`theme/`. Everything below plugs into this.

**M1 — Digital Twin** (flagship): `topology.ts`, React Flow host, node/edge components,
`HeatRing`, `QueueStack`, `PacketLayer`, `TelemetryHUD`, `ControllerBadge`, `NodeInspector`.

**M2 — Dashboard + Experiments + Trace Explorer**: KPI cockpit + quick start; gate-experiment
runner with streamed console; the CN5 waterfall + span timeline.

**M3 — Notebook + Metrics + Compare**: results notebook; ECharts analytics; baseline-vs-QoS
synchronized compare.

**M4 — Sandbox + Replay + Figures + Settings**: simulator-driven sweeps UI; telemetry replay
(needs `/api/replay`); figure export (needs `/api/figures`); settings.

Each milestone is independently useful and shippable.

---

## 14. Build & run

```bash
# backend (existing) — orchestration + telemetry + experiment streaming
make lab                       # uvicorn lab.server:app on :8100

# frontend (this project)
cd lab/web
npm install
npm run dev                    # Vite on :5173, proxies /api and /ws → :8100
# production:
npm run build && npm run preview
```

`vite.config.ts` proxies `/api` and `/ws` to `http://127.0.0.1:8100`, so the app calls
same-origin and there is no CORS. `make lab-web` (added to the Makefile) wraps the dev server.
The vanilla `lab/static/` fallback remains available at `http://127.0.0.1:8100/` for no-Node
environments.
