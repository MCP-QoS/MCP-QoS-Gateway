# MCP-QoS: Project Roadmap

## Introduction
The MCP-QoS roadmap outlines our progression from a systems-research prototype into a stable, production-grade open-source runtime. It tracks milestones against two Parallel pathways: **Research Validation Gates (G0–G7)** and **Productization Milestones (v1.0 to Future Milestones)**.

---

## Purpose
A transparent roadmap ensures that developers, contributors, and academic reviewers can trace which system capabilities are fully validated, which are in-progress, and what architectural limitations remain. It details the critical path for the framework's expansion into multi-node container environments and federated agent infrastructures.

---

## Explanation

### 1. Research Gates Ledger
Research progress is validated using eight Go/No-Go gates that tie code functionality directly to the evaluation metrics of the paper:

| Gate | Validation Check | Target Metric | Status |
|---|---|---|:--:|
| **G0** | Stateless round-trip verification | The proxy gateway intercepts, routes, and logs a tool call. | ✅ PASS |
| **G1** | Latency cliff replication | Prove that tail latency degrades under saturating concurrent load. | ✅ PASS |
| **G2** | Proxy overhead benchmark | Proxy processing overhead must be $\le 5.0\text{ ms}$ at p99. | ✅ PASS ($0.35\text{ ms}$) |
| **G3** | Queueing-model accuracy | Mean Value Analysis (MVA) latency prediction error. | ✅ PASS (MAPE $7.4\%$) |
| **G4** | Controller placement dominance | QPC must match or exceed static configurations across regimes. | ✅ PASS |
| **G5** | Simulator twin validation | SimPy simulation prediction error compared to physical testbed. | ✅ PASS (MAPE $5.5\%$) |
| **G6** | Capacity-shift adaptation | QPC holds interactive SLOs across runtime capacity cuts. | ✅ PASS |
| **G7** | Statistical replication | 5-repetition randomized evaluation sweeps + final paper text. | 🟡 In-Progress |

---

### 2. Productization Milestones

#### Phase 1: Usable Runtime (v0.0.1 is the first research preview)
* **CLI Engine**: Completed console client wrapping server, proxy, controller, doctor check, and lab (`mcpqos serve`, `mcpqos doctor`, etc.).
* **Docker Support**: Built container files and docker-compose files with observability profiles (Grafana/Prometheus).
* **CI Validation**: Automated GitHub actions to run lints, Python typing checks, and Gate G0 smoke tests.
* **PyPI Distribution**: [Pending] Package the CLI tool to support installation via `pip install mcp-qos`.
* **Static Documentation**: [Pending] Publish documentation using `mkdocs-material` on GitHub Pages.
* **Citation Registration**: [Pending] Tag a stable release on GitHub and register a Zenodo DOI.

#### Phase 2: v2.0.0 — Distributed Scaling & Multi-Node
* **Multi-Node Cluster Actuation**: Connect the QPC loop to Kubernetes API endpoints to scale MCP server replica counts ($K$) dynamically on multi-node Kubernetes clusters.
* **Shared Admission State**: Transition the local admission gate semaphore to a distributed lock engine (Redis) to support multi-proxy deployments.
* **Live Agent Workload**: Integrate the load generators with live agent execution frameworks (e.g. Claude Code or Cursor) executing non-synthetic tasks.

#### Phase 3: v3.0.0 — Multi-Class Optimizer & Advanced Probing
* **Multi-Class Solver Integration**: Promote the multi-class closed queueing network model to the QPC optimizer. This allows the controller to Water-fill weights and search caps simultaneously, eliminating the single-class model cap search limitations.
* **Finer Capacity Identification**: Implement binary search refinements in the probing state machine to allow fine-grained settled capacities (e.g. settling precisely at 10 on a node-pg database rather than the current division-by-4 cap of 8).

---

### 3. Non-Goals (Scope Boundaries)
To keep the framework focused and efficient, the following features are explicitly designated as non-goals:
* **General Layer 7 Service Mesh**: MCP-QoS will not support general HTTP routing, TLS termination, or byte-level load balancing. It is designed to be payload-semantic and MCP-specific.
* **Model Inference Scheduling**: The framework does not schedule LLM prompt tokens, GPU batches, or model weights. It operates exclusively on the external *tool* execution half of the agentic loop.

---

## Examples

### Checking Gate Progress
To run the validation testbed for the queueing model (G3) or the simulator (G5) locally:
```bash
# Validate queueing model (Gate G3)
make e6

# Validate SimPy simulator (Gate G5)
make e8
```

---

## Notes
> [!NOTE]
> Detailed descriptions of the statistical checks required for Gate G7 (Wilson intervals, Mann–Whitney U test statistics, and Cliff's $\delta$ delta magnitude calculations) are documented under [Experiments](Experiments.md) and [Figures](Figures.md).

---

## Related Pages
* [Experiments](Experiments.md) — Logs of validating gates.
* [Research Paper](Research-Paper.md) — Academic context of gates.
* [Dashboard](Dashboard.md) — Dashboard metrics visualizer.

---

## Navigation Footer
[<- Previous Page: Contributing](Contributing.md) | [Home](Home.md) | [Next Page: FAQ](FAQ.md)
