# MCP-QoS: Experiments

## Introduction
The performance, scalability, and security of MCP-QoS have been evaluated through a series of automated experiments designated **E1 to E15**. These experiments range from baseline degradation sweeps (establishing the latency cliff) to active controller evaluations (comparing QPC to static policies under capacity shifts and blind environments).

---

## Purpose
In systems research, empirical validation is necessary to prove that the theoretical models (e.g. MVA queueing equations) align with real-world infrastructure behaviors. By subjecting MCP-QoS to controlled contention scenarios, dynamic capacity shifts, and off-the-shelf MCP servers, these experiments provide concrete evidence of the framework's capability to protect latency-critical agents.

---

## Explanation

---

### E1 — Latency Degradation Sweep (Gate G1)
* **Goal**: Characterize how tool call latency degrades under rising agent concurrency.
* **Methodology**: Sweep agent count $N$ from $1$ to $64$ using a closed-loop load generator against the reference MCP server.
* **Configuration**: Bounded PostgreSQL connection pool size $c = 8$.
* **Metrics**: Per-call $p50$, $p95$, and $p99$ tail latency.
* **Results**: Below capacity ($N < 8$), latency remains flat at $\approx 12\text{ ms}$. Above capacity, queueing begins: $p99$ climbs to $265\text{ ms}$ ($N=32$) and reaches **$1451\text{ ms}$** ($N=64$), illustrating the latency cliff.
* **Interpretation**: Bounded backend connection pools create severe tail-latency cliffs when agent populations exceed capacity.
* **Related Figures**: Figure F1 (Degradation curve), Figure F2 (Interactive latency CDF).

---

### E2 — Model Selection and Queue Type Comparison (Planned)
* **Goal**: Evaluate the performance differences between open-loop Poisson arrival models and closed-loop think-time models.
* **Methodology**: Compare predicted waiting times under open vs closed queueing network solvers.
* **Configuration**: Swept arrival rates and agent counts.
* **Metrics**: Mean Squared Error (MSE) compared to real testbed traces.
* **Interpretation**: Confirms that closed-loop models (MVA) are mathematically required because agents block awaiting tool returns.

---

### E3 — Proxy Processing Overhead
* **Goal**: Measure the computational overhead introduced by the proxy data plane.
* **Methodology**: Drive requests from a single client agent under an idle queue (no contention) and run high-resolution nanosecond timestamps around stages.
* **Configuration**: QoS enabled, zero network queuing delay.
* **Metrics**: `proxy_overhead_ms` (calculated as $\text{total} - \text{exec} - \text{queue}$).
* **Results**: The $p99$ proxy processing overhead is measured at **$0.35\text{ ms}$** (well below the $5.0\text{ ms}$ Gate G2 budget limit).
* **Interpretation**: The FastAPI-based gateway introduces negligible latency compared to network hops and database execution.
* **Related Tables**: Table T1.

---

### E4 — Interactive-SLO Protection (C-C)
* **Goal**: Verify if payload-semantic WFQ and admission control can isolate and protect the interactive tier.
* **Methodology**: Run a mixed workload of 8 interactive, 28 batch, and 28 background agents concurrently. Compare baseline (FIFO) to QoS enabled.
* **Configuration**: PostgreSQL pool size $c = 8$.
* **Metrics**: $p99$ latency and SLO compliance percentage.
* **Results**:
  * **Baseline (FIFO)**: Interactive $p99$ is $1202\text{ ms}$ (62.5% compliance — FAIL).
  * **QoS Enabled**: Interactive $p99$ drops to **$238\text{ ms}$** (90.6% compliance — lift toward PASS); background agents absorb the queueing delay.
* **Interpretation**: Payload-semantic scheduling successfully shifts queueing delays onto latency-tolerant background tiers.
* **Related Figures**: Figure F4.

---

### E5 — Contention Migration (Planned)
* **Goal**: Validate how the bottleneck shifts when scaling replica counts $K$ over a fixed database pool.
* **Methodology**: Sweep replica counts $K = 1 \dots 8$ and measure where queueing accumulates.
* **Configuration**: PostgreSQL pool size $c = 8$.
* **Metrics**: Waiting times at proxy queues vs backend-internal connection queues.
* **Interpretation**: Validates the contention-migration knee: as replicas scale, the bottleneck shifts to the shared database.

---

### E6 — Queueing-Model Validation (C-B, Gate G3)
* **Goal**: Validate the analytical MVA queueing model against the real testbed.
* **Methodology**: Sweep agent populations from $1$ to $64$ and compare predicted latencies to actual run metrics.
* **Configuration**: PostgreSQL pool size $c = 4$, think time $Z = 0\text{ ms}$.
* **Metrics**: Mean Absolute Percentage Error (MAPE).
* **Results**: Under saturating conditions, the MVA model predicts response times with a **MAPE of 7.4%** (Gate G3 PASS).
* **Interpretation**: The closed queueing model accurately predicts the saturation knee and tail degradation.
* **Related Figures**: Figure F3, Figure F5.

---

### E7 — QPC Controller vs Static Placement (C-A, Gate G4 - Headline)
* **Goal**: Compare QPC against static policies across two different backend pool regimes.
* **Methodology**: Run mixed-tier workloads under: Baseline, Static c=8, Static c=4, and QPC.
* **Configuration**: Regime 1: Pool = 8 (cliff). Regime 2: Pool = 1 (mismatch).
* **Metrics**: Interactive $p99$ tail latency, SLO compliance, objective value $J$.
* **Results**:
  * **Regime 1 (Pool=8)**: Static c=8 (82 ms) and QPC (128 ms) both maintain $\approx 100\%$ SLO compliance ($J = 1.8$).
  * **Regime 2 (Pool=1)**: Static c=8 fails (189 ms, 92.4% compliance — FAIL) because it over-admits. QPC discovers the cap online and holds the SLO (74 ms, 100% compliance — PASS).
* **Interpretation**: QPC matches the best static policy when a policy is correct, and is the only policy that passes when the backend capacity is unconfigured or mismatched.
* **Related Figures**: Figure F6 (Headline Plot).

---

### E8 — Simulator Calibration & Validation (C-E, Gate G5)
* **Goal**: Validate the SimPy-based Digital Twin and run scale sweeps.
* **Methodology**: Calibrate SimPy parameters using uncontended testbed runs, validate against physical sweeps, and execute scaling runs to 2000 agents.
* **Configuration**: Bounded Postgres resource model.
* **Metrics**: MAPE, SLO attainment under scale.
* **Results**: Sim-vs-MVA engine MAPE is 0.6%. Sim-vs-Testbed MAPE is **5.5%** (Gate G5 PASS). Scales to 2000 agents: QoS holds interactive compliance at $\approx 100\%$ while baseline drops to $40\%$.
* **Interpretation**: The simulator is highly accurate and confirms that QoS protection scales to thousands of concurrent agents.
* **Related Figures**: Figure F8, Figure F9.

---

### E9 — Adaptation under capacity shifts (C-D, Gate G6)
* **Goal**: Test if QPC recovers SLOs when backend capacity is dynamically modified mid-run.
* **Methodology**: Start the API Stub at capacity $C = 8$, cut capacity to $C = 2$ at $t = 37\text{ s}$, and measure recovery.
* **Configuration**: API stub, 4 interactive and 24 background agents.
* **Metrics**: Timeline of $p99$ latency and SLO compliance.
* **Results**: Following the shift, the static policy collapses to 5% compliance. QPC detects the throughput drop, re-probes the capacity, settles on cap $2$, and restores compliance to **99%** (Gate G6 PASS).
* **Interpretation**: QPC successfully adapts to dynamic backend capacity shifts where static limits fail.
* **Related Figures**: Figure F7.

---

### E10 — Multi-Tenant Isolation (Deferred)
* **Goal**: Analyze multi-tenant interference on shared MCP nodes.
* **Notes**: Not defined in the current repository implementation; placeholders are maintained in the roadmap.

---

### E11 — Real MCP Server Verification (External Validity)
* **Goal**: Verify if MCP-QoS protects interactive SLOs when fronting official, unmodified MCP servers.
* **Methodology**: Intercept traffic to official `@modelcontextprotocol/server-postgres` and `@modelcontextprotocol/server-filesystem` packages using an stdio bridge.
* **Configuration**: PostgreSQL pool size $c = 8$, 60 concurrent batch/background agents.
* **Metrics**: Interactive $p99$, SLO compliance.
* **Results**: Baseline interactive latency is $573\text{ ms}$ (21% compliance). QoS cuts latency to **$72\text{ ms}$** (100% compliance — PASS). QPC achieves **$123\text{ ms}$** (100% compliance — PASS) without manual tuning.
* **Interpretation**: MCP-QoS works out-of-the-box in front of official MCP servers and real PostgreSQL backends.
* **Related Figures**: Figure F10.

---

### E12 — Blind capacity identification (External Validity, C-A)
* **Goal**: Test if QPC can identify the concurrency limit of a third-party server without manual configuration.
* **Methodology**: Drive saturating traffic to the official Postgres MCP server which uses a default, unconfigured pool max of `10`.
* **Configuration**: Controller is told a `budget_cap` of 32.
* **Metrics**: Probed cap vs ground-truth pool knee.
* **Results**: Throughput sweeps identify the true knee at $c \approx 10$. The QPC blind probe descends the cap and settles at **$c = 8$** (a conservative, SLO-safe undershoot).
* **Interpretation**: QPC discovers backend capacity limits solely from telemetry observations without reading configuration files.
* **Related Figures**: Figure F11.

---

### E13 — Mechanism Ablation & Opaque Limiter (C-A/C-C)
* **Goal**: Attribute performance improvements to specific gateway mechanisms (WFQ vs Admission) and compare to standard L7 opaque limiters.
* **Methodology**: Run 5 repetitions across: No QoS, Opaque limiter (fixed cap, no priorities), WFQ-only, and WFQ + Admission.
* **Metrics**: Interactive $p99$ mean and 95% Confidence Intervals.
* **Results**:
  * **No QoS / WFQ-only**: Both fail ($430\text{ ms}$ and $581\text{ ms}$ respectively), indicating that scheduling alone cannot protect interactive latency when backends are flooded.
  * **Opaque Limiter / WFQ + Admission**: Both pass ($24\text{ ms}$ and $37\text{ ms}$ respectively).
* **Interpretation**: **Admission control is the load-bearing mechanism**. Scheduling is only effective when admission caps force queueing out of the backend. Furthermore, because a payload-agnostic opaque limiter matches WFQ when configured with the correct cap, the core differentiator of MCP-QoS is **discovering the cap online (QPC)** rather than the scheduling algorithm itself.
* **Related Figures**: Figure F12.

---

### E14 — Background Burst Isolation
* **Goal**: Evaluate interactive protection under sudden background traffic surges.
* **Methodology**: Drive stable interactive traffic and inject a massive background burst.
* **Configuration**: Reference server, Postgres pool size $c = 8$.
* **Metrics**: Interactive latency spike.
* **Results**: The SFQ scheduler isolates the surge; interactive latency remains stable and complies with the SLO target throughout the burst.
* **Related Figures**: Figure F14.

---

### E15 — Blind Capacity ID on HTTP API
* **Goal**: Validate QPC blind capacity identification on rate-limited REST backends.
* **Methodology**: Run the API stub with a hidden concurrency cap of $C = 6$ and execute the QPC capacity probe.
* **Configuration**: API stub, saturated external API tools workload.
* **Metrics**: Probed cap vs true capacity ($C=6$).
* **Results**: QPC correctly identifies the throughput collapse, sweeps the cap, and settles on cap $6$ without prior knowledge.

---

## Examples

### Running E7 Benchmark from CLI
To execute the headline comparison benchmark:
```bash
mcpqos benchmark e7
```

### Running a Specific Experiment Script
You can run individual python experiment scripts directly:
```bash
# Run the E9 shift experiment
.venv/bin/python experiments/e9_shift.py
```

---

## Notes
> [!IMPORTANT]
> **Warmup and Fresh Backends**: To ensure statistical rigor and eliminate carry-over effects, every policy execution starts a **fresh** database/server process, seeds the database, and discards the initial `warmup_s` window from reporting (ensuring QPC transients do not pollute steady-state averages).

---

## Related Pages
* [Figures](Figures.md) — Plot visualizations of these results.
* [Theory](Theory.md) — The queueing equations validated by E6.
* [Control Plane](Control-Plane.md) — QPC loop mechanics.

---

## Navigation Footer
[<- Previous Page: Theory](Theory.md) | [Home](Home.md) | [Next Page: Figures](Figures.md)
