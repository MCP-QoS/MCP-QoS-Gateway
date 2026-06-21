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

## Full stack (Phase 1+)
```bash
docker compose up         # proxy + server + redis + postgres + prometheus + grafana
```

## Layout
```
dataplane/   request path: proxy, classifier, decomposer (+ scheduler stubs)
mcp_servers/ stateless reference MCP server(s)
load_generator/ async load gen + tier profiles
control/     control plane: estimator, queueing model, QPC/MPC, optimizer (Phases 3-4)
simulator/   calibrated discrete-event twin (Phase 5)
analysis/    figure/table generation from traces
deploy/      Dockerfile, compose, k8s/helm (added per phase)
scripts/     smoke_test.py (Gate G0)
```

## Roadmap (gates)
G0 stateless round-trip ✓ target now · G1 reproduce known characterization ·
G2 proxy overhead <5ms · G3 queueing-model error ≤ target · **G4 controller ≥ best
static** · G5 simulator within error · G6 MPC beats static under shift · G7 submission.
See the plan's §11 / §15.
