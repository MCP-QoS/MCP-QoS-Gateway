# MCP-QoS: Research Paper

## Introduction
The MCP-QoS framework was originally developed as a systems-research project for a German MSc Thesis (TUM/RWTH/KIT grade). The accompanying research paper is titled **"Where Should Agent QoS Live? A Cross-Layer QoS Placement Controller for Model Context Protocol Tool Serving under Multi-Agent Load."** This page details the academic context, contributions, research questions, design principles, evaluations, and limitations presented in the paper.

---

## Purpose
Documenting the academic foundations of the project ensures that future contributors and researchers understand the precise scientific claims being made. It grounds the codebase in the literature, defines what is claimed as novel versus what is composed as building blocks, and explains the research questions that motivated the system's design and evaluation.

---

## Explanation

### 1. Overview & Thesis Framing
The paper addresses resource contention in multi-agent systems where multiple concurrent AI agents share bounded backends (such as database connection pools, local file handles, and rate-limited web APIs). Grounded in closed queueing network theory and receding-horizon optimization, it poses the cross-layer QoS placement problem: *where in the stack should QoS be enforced, and how do we adaptively locate the capacity boundary of opaque backends online?*

---

### 2. Key Contributions
The academic contributions are classified into five core claims:

| ID | Contribution | Description | Code Location |
|---|---|---|---|
| **C-A** | **QoS Placement Controller (QPC)** | Decides enforcement layers, scheduler weights, and per-backend admission caps online via receding-horizon optimization. | `control/qpc_controller.py` |
| **C-B** | **Queueing-Network Model** | Analytically models the tool-serving stack using exact load-dependent Mean Value Analysis (MVA). | `control/qnetwork_model.py` |
| **C-C** | **Payload-Semantic Scheduler** | Decodes JSON-RPC tool calls to extract tier, cost, and effect metrics for WFQ scheduling. | `dataplane/scheduler.py` |
| **C-D** | **Estimator & Adaptation Engine** | Smooths metrics via EWMA and uses z-score change-points to handle capacity shifts. | `control/estimator.py` |
| **C-E** | **Calibrated Digital Twin** | SimPy discrete-event simulator calibrated to the physical testbed within $\le 5.5\%$ MAPE. | `simulator/` |

---

### 3. Research Questions (RQs)
The evaluation section of the paper validates the system by answering seven research questions:
* **RQ1**: How does tool-serving latency degrade under multi-agent concurrency over a shared backend? (Addressed by **E1**)
* **RQ2**: Can a queueing-network model predict that degradation and locate the bottleneck? (Addressed by **E6**)
* **RQ3**: *Where should QoS be enforced* (MCP layer vs API layer vs scale-out) and can a controller place it better than any static choice? (Addressed by **E7**)
* **RQ4**: Does payload-semantic scheduling beat opaque (HTTP-only) scheduling on session-SLO? (Addressed by **E4**)
* **RQ5**: How does the bottleneck *migrate* as you scale MCP replicas over a fixed backend? (Addressed by **E6**)
* **RQ6**: Can the controller hold SLOs under workload/distribution shift? (Addressed by **E9**)
* **RQ7**: Do the testbed findings extrapolate (via a calibrated simulator) to thousands of agents and multiple backends? (Addressed by **E8**)

---

### 4. Design Principles
To maintain scientific validity, the system was designed around five constraints:
1. **Stateless, Unmodified Servers**: All QoS mechanisms are implemented in the proxy and control plane, maintaining compatibility with standard MCP specifications.
2. **Real Contention, Not Sleeps**: Physical connection pool limits (Postgres) and API concurrency caps generate genuine queueing delay.
3. **A/B Testing on Fixed Workloads**: Toggling `QOS_ENABLED` allows direct comparison of baseline vs QoS on identical workloads.
4. **Decoupled Decision Boundaries**: The data plane enforces policies; the control plane decides them. The proxy does not contain optimization logic.
5. **Reproducible Pipelines**: All plots, tables, and statistics are generated directly from raw telemetry CSV files via `make paper`.

---

### 5. Evaluation Summary
* **Degradation Cliff**: Confirmed that tail latency climbs from $12\text{ ms}$ (uncontended) to $1451\text{ ms}$ (64 agents) over a pool of 8.
* **Control Performance**: QPC matches the best static policy in normal settings and is the only policy that passes SLOs (100% compliance) under mismatched pool regimes where static limits fail.
* **Scale Extrapolation**: The SimPy twin (validated to 5.5% error) shows interactive compliance holding near 100% up to 2000 concurrent agents.
* **Dynamic Shifts**: Under mid-run capacity cuts ($C=8 \to 2$), QPC re-probes and recovers compliance to 99%, while static policies remain degraded at 5%.

---

### 6. Limitations
The paper honestly documents several limitations:
1. **Constant Service-Time Assumption**: Under-saturated workloads with high think times may exhibit lower service times due to database connection warming, causing the model to over-predict latency.
2. **Grid-Search Granularity**: The division-by-4 cap grid (`32 -> 8 -> 2 -> 1`) may undershoot the exact capacity knee by a small margin (e.g. settling at 8 on a pool of 10).
3. **Continuous Saturation Requirement**: The capacity probe requires the backend to remain saturated to gather exploration data.
4. **5-Minute Age Restriction**: Persisted warm-start states are discarded if they are older than 5 minutes to prevent loading stale capacity boundaries.

---

### 7. Future Work
1. **Semantic Elision**: Integrating request coalescing, query caching, and write shaping directly into the controller's optimizer (slated as Paper 2: "Semantic QoS for MCP Tool Serving").
2. **Kubernetes Cluster Actuation**: Implementing the replica count ($K$) scale-out actuator on Kubernetes multi-node clusters.
3. **Multi-Class Model Integration**: Promoting the multi-class queueing model to allow model-driven cap searching across all tiers.

---

## Examples

### BibTeX Citation
To cite the research paper or software, use the following BibTeX entry:

```bibtex
@software{mcpqos2026,
  title  = {MCP-QoS: A QoS Runtime and Adaptive Capacity-Identification Framework 
            for Model Context Protocol Tool Serving},
  author = {Sudharsanselvaraj},
  year   = {2026},
  url    = {https://github.com/MCP-QoS/MCPQoS-A-SLO-Framework-for-Multi-Agent-MCP-Infrastructures}
}
```

---

## Notes
> [!IMPORTANT]
> **Novelty Positioning**: To prevent desk-rejects, the paper is positioned as a precise delta rather than "the first QoS for MCP". It is positioned relative to concurrent work (like **HiveMind**, arXiv:2604.17111) by highlighting that QPC *identifies* capacity online via active probing and supports multiple heterogeneous backends.

---

## Related Pages
* [Theory](Theory.md) — Mathematical proofs and models.
* [Experiments](Experiments.md) — The empirical sweeps backing the paper.
* [Research Handbook](Research-Handbook.md) — The companion design manual.

---

## Navigation Footer
[<- Previous Page: Figures](Figures.md) | [Home](Home.md) | [Next Page: Research Handbook](Research-Handbook.md)
