# 13 — Research Laboratory

The **MCP-QoS Research Laboratory** is a control center for the whole project: one browser
page that boots the stack, drives load, runs the controller, injects failures, launches the
gate experiments, and shows everything live. It turns "open five terminals and read JSONL"
into a single interface — the way Wireshark, Jaeger, or Kubernetes Lens front a complex
system. It lives in [`lab/`](../lab/).

```bash
make lab      # then open http://127.0.0.1:8100
```

It is deliberately **dependency-light**, in keeping with the rest of the repo: a FastAPI
backend and a single self-contained vanilla-JS page. No npm, no build step, no framework —
the page is served straight from `lab/static/`.

## What you see

```
┌ MCP-QoS Research Laboratory ──────── ● stub ● server ● proxy ○ controller ● load ─ live ┐
│ CONTROL          │            LIVE ARCHITECTURE CANVAS            │  TELEMETRY           │
│ ─ QoS toggle     │                                                │  interactive p99     │
│ ─ Start stack    │   Agents ─► Classifier ─► WFQ ─► Admission ─►  │   ▁▂▅▃▂  32 ms       │
│ ─ Load sliders   │                              ▲   Server ─► ▐ pg│  throughput  ▂▅▇▆    │
│ ─ Controller     │                          Controller       ▐ api│  per-tier p99 bars   │
│ ─ Failure inject │   · animated request dots, coloured by tier   ▐ fs│ backend gates      │
│ ─ Experiments    │   · click any node for its live internals      │  notebook (results)  │
│                  ├────────────────────────────────────────────────┤                      │
│                  │  CONSOLE  (streamed experiment output)          │                      │
└──────────────────┴────────────────────────────────────────────────┴──────────────────────┘
```

- **Live architecture canvas** — the request path as a node graph (Agents → Classifier →
  WFQ → Admission → Server → the three backends), with the Controller wired to the WFQ and
  Admission nodes by dashed control edges. Every request becomes a **dot** travelling the
  path, coloured by tier (green interactive / blue batch / grey background); the spawn rate
  tracks each tier's *measured* throughput and the backend a dot heads to is sampled from the
  live tool mix. **Click any node** for a popover of its live internals — WFQ weights,
  admission caps + queue depth, controller probe phase and applied caps, backend service
  time and (for the API stub) its runtime concurrency.
- **Telemetry (right)** — interactive p99 vs its 150 ms SLO line, throughput, per-tier p99
  bars, and per-backend gate occupancy (`in_flight / cap (+waiting)`), all rolling live.
- **Controller badge** — when the QPC controller runs, a floating badge shows what it is
  doing right now: *identifying capacity*, *holding*, *regime change → re-identify*, or
  *⚡ re-identifying* after a capacity shift, plus the caps it has applied.

## What you can do

| Panel | Action |
|---|---|
| **Stack** | Toggle QoS enforcement; start the stub + server + proxy (simulated-latency backends, zero external deps); stop everything. |
| **Load generator** | Set interactive / batch / background agent counts and run continuous closed-loop load. |
| **Controller** | Start / stop the QPC controller against the live proxy. |
| **Failure injection** | Resize the API-stub concurrency `C` live — the capacity-shift injector from E9. Drop it under a static cap and watch the queue migrate into the backend, then (with the controller on) watch QPC re-identify. |
| **Experiments** | One click runs a gate experiment (E6/E7/E8/E9, sim sweeps) with its console output streamed live; results land in the notebook. |

## How it works — [`lab/server.py`](../lab/server.py)

A single FastAPI process:

- **Orchestration** — starts/stops the stub, server, proxy, controller, and load generator
  as tracked child processes (all die with the lab). It talks to the same HTTP surfaces the
  experiments use — `/control/state`, `/control/config`, `/admin/concurrency` — so *what the
  lab shows is what the controller sees*.
- **Telemetry** — a 2 Hz poller reads the proxy's `/control/state`, the stub and server
  health, and the controller's latest decision line, and broadcasts one JSON frame to every
  browser over a WebSocket (`/ws/telemetry`).
- **Experiments** — `/ws/experiment/{name}` runs a gate driver in its own process group and
  streams stdout line-by-line to the console; the lab-started stack is stopped first because
  the experiments own the shared ports. `/api/results` reads the saved `*.meta.json` for the
  notebook.
- **Load** — [`lab/loadgen.py`](../lab/loadgen.py) is a continuous single-process mixed-tier
  generator (moderate lab rates; the multi-process generators stay authoritative for
  *measured* experiments).

The frontend ([`lab/static/index.html`](../lab/static/index.html) +
[`lab.js`](../lab/static/lab.js)) is one page: it renders the SVG canvas, animates the dots
in a `requestAnimationFrame` loop driven by the latest frame, and draws the sparklines on
`<canvas>`. No external assets.

## Scope

The lab is a **research/ops tool**, not part of the scientific contribution — it makes the
work faster to run, easier to debug, and far easier to demonstrate to a supervisor or
reviewer. Measured gate numbers still come from the headless experiment drivers
(`make e6/e7/e8/e9`), which the lab simply launches and streams; the lab's own continuous
load is for the live visualization, not for publication figures.
