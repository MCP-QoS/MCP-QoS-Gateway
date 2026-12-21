# 10 — Project Roadmap & Research Horizons

**Status:** ACTIVE PROJECT ROADMAP
**Parent Documentation:** [01 — Overview](01-overview.md), [07 — Experiments & Gates](07-experiments-and-gates.md), [20 — Study C Protocol](20-study-c-protocol.md)

---

## 1. Project Overview

MCP-QoS is an open-source QoS runtime and adaptive capacity-identification framework for Model Context Protocol (MCP) tool serving. It provides admission control, fair queuing, and calibrated congestion feedback to protect interactive agent tasks from tail latency collapse when shared backends are congested.

This roadmap outlines both the current research experimental program and the engineering milestones towards a production-ready agent serving runtime.

---

## 2. Research Milestones

### Phase 1: Infrastructure QoS & Capacity Probing (Completed)
- [x] **Latency Cliff Characterization (E1–E4):** Quantified tail latency inflation ($12\,\text{ms} \to 1.45\,\text{s}$ at $N=64$ on pool $c=8$) and proved queueing migrates inside opaque backends.
- [x] **Analytical Queueing Network Model (E6):** Closed-network load-dependent MVA predicting $R(N)$ with an overall MAPE of $2.65\%$ across 9 observations ($N \in [1, 32]$) and identifying the saturation knee $N^* = c(1 + Z/S) = 4$.
- [x] **Autonomous Capacity Discovery (E7, E12, E15):** Active probing algorithm identifying effective concurrency knees without prior configuration across PostgreSQL connection pools ($c=8$) and rate-limited API stubs ($C=6$).
- [x] **Dynamic Regime Adaptation (E9):** Autonomous re-probing under mid-run capacity cuts, holding $99.6\%$ interactive compliance where static configurations degrade to $6.5\%$.
- [x] **Digital Twin Simulator (E8):** Calibrated SimPy discrete-event twin ($5.5\%$ MAPE vs testbed) validating scale to $2,000$ concurrent agents.

### Phase 2: Agent Behavioral Response (Study A — Completed)
- [x] **Multi-Model Signal Matrix ($2 \times 3$):** Evaluated `qwen3:8b` and `llama3.1:8b` across Qualitative (P1), Timeout (P2), and Penalty (P3) framings ($4,800$ decisions, $0$ invalid).
- [x] **Semantic Sensitivity:** Validated that natural-language congestion signals produce strong, statistically significant avoidance ($\Delta_{\mathrm{signal}} \in [-64.5, -37.5]$ pp).
- [x] **Physical Latency Insensitivity:** Confirmed near-zero behavioral adaptation under physical latency stress ($\Delta_{\mathrm{latency}} \in [-1.5, 0.0]$ pp) across tested framings.
- [x] **Denominator Reconciliation:** Documented that P1 deferrals represent $83.6\%$ ($92/110$) when the primary tool is flagged busy, and $46.0\%$ ($92/200$) across all cell decisions.

### Phase 3: Closed-Loop Dynamics (Study B — Exploratory Milestone Complete)
- [x] **Protocol & Instrumentation (Amendments 1–5):** Established B1 (baseline), B2 (broadcast), and B3 (calibrated randomized marking) policies with moving-block and run-level estimators.
- [x] **Exploratory Pilot Milestone (4 runs, 4,800 decisions):** Executed 1 × B1 and 3 × B2, then stopped after Rep 3 ([19 — Execution Audit](19-execution-audit.md) §6). GO-2 (synchronization index $H$) was **not evaluated** because the B1 null check failed ($N=1$ B1 run); GO-3 (utility / tail) **failed** (utility ratio $5.77$, but p99 $\approx 3.7$–$4.0$ s and $0.0\%$ SLO compliance in both arms).
- [ ] **Remaining planned 9-run design:** Arm B3 and additional B1 replicates were not executed. Any change to the original design must be recorded as a numbered amendment to the frozen protocol.
- [x] **Run-Level Variance Estimation (B2, $N=3$):** Empirical between-run variance $\hat{\sigma}^2_{\mathrm{run}}(U) = 0.00394$ extracted to parameterize Study C power sizing.

### Phase 4: Coupled Interaction Factorial (Study C — Pre-Registered)
- [x] **Pre-Registration Frozen ([docs/20-study-c-protocol.md](20-study-c-protocol.md)):** $3 \times 2$ factorial crossing controllers (Static $c=4$, Adaptive Limiter, QPC) with feedback (No Signal, Calibrated Marking).
- [x] **Primary Estimand Defined:** Interactive SLO compliance $\beta_{\mathrm{interactive}}$ with hypothesis $\Delta_{\mathrm{interaction}} > 0$.
- [ ] **Confirmatory Campaign Execution:** Running pre-registered sample size ($N_{\mathrm{reps}} \ge 5$ runs per cell) once Study B variance parameters are extracted.

---

## 3. Engineering & Productization Milestones

### v1.0 — Usable Research Runtime (Current Baseline)
- [x] **Console CLI (`mcpqos`):**
  - `mcpqos doctor` — Environment and backend readiness verification.
  - `mcpqos serve` — Integrated runtime (reference server, proxy, and QPC controller).
  - `mcpqos benchmark` — Automated end-to-end evaluation runner.
  - `mcpqos lab` — React-based Research Lab management dashboard.
- [x] **Container Infrastructure:** Standalone Dockerfile and `docker compose up` profile for runtime + PostgreSQL.
- [x] **Reproducible Paper Pipeline:** One-command regeneration of evaluation figures and statistics tables via `make paper`.
- [x] **Unit & Integration Suite:** 296 test cases validating classifiers, schedulers, MVA solver, trust layer, and pilot harnesses.

### v1.1 — Production Gateway & High Availability
- [ ] **Distributed Admission State:** Shared token/concurrency coordination across multi-instance proxy deployments using Redis or Etcd.
- [ ] **Kubernetes Custom Resource & Controller:** Kubernetes Operator (`MCPQoSRuntime`) for automated sidecar injection and cluster-level tool admission.
- [ ] **Streaming JSON-RPC Protocol Support:** First-class support for chunked responses and SSE/WebSocket MCP transports.
- [ ] **Frontier Model Evaluation:** Expanding behavioral pilots beyond local 8B models to hosted frontier models (Claude 3.7 Sonnet, GPT-4.5, Gemini 2.5 Flash).

### Beyond v1.1 — Advanced Systems Research
- [ ] **Multi-Class Co-Optimization:** Simultaneous dynamic optimization of WFQ weights and admission caps across heterogeneous backends.
- [ ] **Non-Intrusive Passive Capacity Identification:** Online capacity estimation leveraging gradient-free Bayesian optimization to eliminate active probing drops.
- [ ] **Adaptive Tool Result Compression:** Dynamic tool payload compression triggered by token budget backpressure.

---

## 4. Scope & Non-Goals

1. **Tool-Layer Focus:** MCP-QoS governs the *tool-call and backend half* of the agent loop. It does not replace LLM model-serving schedulers (e.g., vLLM, SGLang, Orca).
2. **MCP-Semantic Design:** MCP-QoS is intentionally payload-semantic and MCP-specific. It is not intended to serve as a general-purpose L7 HTTP service mesh.
