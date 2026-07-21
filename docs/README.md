# MCP-QoS Documentation

Full technical documentation for **MCP-QoS** — a cross-layer QoS placement framework for
Model Context Protocol (MCP) tool serving under multi-agent load. This is the research
codebase behind the MSc thesis *"Where Should Agent QoS Live? A Cross-Layer QoS Placement
Controller for Model Context Protocol Tool Serving under Multi-Agent Load."*

If you only read one page, read [01 — Overview](01-overview.md). If you want to run
something in five minutes, jump to [03 — Getting Started](03-getting-started.md).

## Table of contents

| # | Document | What's inside |
|---|---|---|
| 01 | [Overview](01-overview.md) | The problem, research questions, contributions (C-A…C-E), honest novelty position |
| 02 | [Architecture](02-architecture.md) | System topology, data plane vs control plane, the request path, repo layout |
| 03 | [Getting Started](03-getting-started.md) | Install, quick start, every `make` target, troubleshooting |
| 04 | [Data Plane](04-data-plane.md) | Proxy, classifier, latency decomposer, WFQ scheduler, token bucket, `/control` API |
| 05 | [Control Plane](05-control-plane.md) | Online estimator, queueing model, placement optimizer, the QPC controller |
| 06 | [Backends & Workload](06-backends-and-workload.md) | Reference MCP server, Postgres, API stub, load generators, tier profiles |
| 07 | [Experiments & Gates](07-experiments-and-gates.md) | E1/E4/E6/E7, Go/No-Go gates G0–G7, how to run each, current results |
| 08 | [Theory & Models](08-theory-and-models.md) | Queueing model (MVA), the contention-migration knee, water-fill placement, SLO math |
| 09 | [Configuration](09-configuration.md) | Every environment variable, port, and tunable, in reference tables |
| 10 | [Roadmap](10-roadmap.md) | Phase plan, gate status, risks, future work |
| 11 | [Simulator](11-simulator.md) | The SimPy twin (C-E): model, validation (Gate G5), large-scale sweeps |
| 12 | [Learning Under Shift](12-learning-under-shift.md) | Adaptation to a mid-run capacity shift (C-D, Gate G6) |
| 13 | [Research Laboratory](13-research-lab.md) | The React control center: Dashboard, Digital Twin, Workflow Studio, Results |
| 14 | [Related Work](14-related-work.md) | Scoop-check (HiveMind, AgentRM, …), the defensible novelty delta, elision deferred |
| 15 | [Trust & Security](15-trust-and-security.md) | The trust layer: poisoning scan, per-call risk, rug-pull pinning, A–F scorecard, `mcpqos scan`, how agents connect |
| — | [Glossary](glossary.md) | WFQ, MVA, tiers, effect class, the knee, and other terms |

> Also at the repo root: [`../CLAUDE.md`](../CLAUDE.md) — a single from-scratch-to-deep reference,
> and [`../MCP-QoS_Implementation_Plan.md`](../MCP-QoS_Implementation_Plan.md) — the full plan.

## Project status at a glance

Phases 0–6 are complete. Gates **G0, G2, G3, G4, G5, G6 PASS**. The runnable stack today is:

```
load generator → runtime-controllable proxy (classify + decompose + WFQ/admission)
              → stateless reference MCP server → shared backend (Postgres / API stub)
                                     ↑
                    control plane: estimator → queueing model → placement optimizer
                                   → QoS Placement Controller (RH-opt loop)

        plus a calibrated SimPy twin (simulator/) validated to the rig (Gate G5) for
        large-scale sweeps the single node can't reach.
```

Also built: the **React Research Lab** (`lab/web/`, see [13](13-research-lab.md)) and the
**paper pipeline** — `make paper` regenerates all figures + the statistics table from saved
`results/` (`analysis/`, `experiments/repeat.py`). A first **scoop-check** is done ([14](14-related-work.md)).

**Remaining (P8 / G7):** across-run statistics reps + the paper write-up. See
[10 — Roadmap](10-roadmap.md) for the gate ledger and next steps.

## Source of truth

These docs describe the code as it stands. The design rationale, formal models, and the
full phase/gate plan live in
[`../MCP-QoS_Implementation_Plan.md`](../MCP-QoS_Implementation_Plan.md) (the thesis plan)
and are summarized here. Where a doc and the code disagree, the code wins — please open an
issue or fix the doc.
