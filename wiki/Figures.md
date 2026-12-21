# MCP-QoS: Figures

## Introduction
The performance evaluations and validation gates of MCP-QoS are illustrated using a set of publication-grade figures. These figures are generated directly from saved experimental measurements in the `results/` directory using the Python paper pipeline (`make figures` or `python -m analysis.figures`). This page documents each figure, explaining why it exists, what it proves, and how it should be interpreted.

---

## Purpose
Visualizing high-resolution latency timelines, cumulative distribution functions (CDFs), and capacity-probing state sequences helps to verify system claims. These figures prove that the QPC successfully isolates interactive agents, locates throughput knees, and recovers SLOs across dynamic infrastructure shifts.

---

## Explanation

---

### Figure F1 — Latency Degradation Curve (E1)
* **Why it exists**: To illustrate how tool execution times behave as agent concurrency increases over a shared connection pool.
* **What it proves**: The existence of the **latency cliff** when concurrency ($N$) crosses the backend's connection pool limits ($c$).
* **How to interpret**: The x-axis sweeps agent concurrency from $1$ to $64$. The y-axis shows latency in milliseconds. Latency is flat below the pool size (8), and explodes above it (reaching $\approx 1.4\text{ s}$ at $64$ agents) due to queuing inside the database pool.

---

### Figure F2 — Interactive Latency CDF (E1)
* **Why it exists**: To visualize the complete probability distribution of interactive tool call latencies under baseline conditions.
* **What it proves**: That tail latency degradation is a whole-distribution shift, not just an increase in the mean value.
* **How to interpret**: Shows the Cumulative Distribution Function (CDF) of interactive request latencies. A steep vertical line at $12\text{ ms}$ shows uncontended runs, while a wide horizontal stretch shows how the distribution tail violates the $150\text{ ms}$ SLO target line under load.

---

### Figure F3 — Queueing Model Validation (E6)
* **Why it exists**: To compare the analytical predictions of the Mean Value Analysis (MVA) model against physical measurements.
* **What it proves**: That a closed-loop queueing-network model can predict response times ($R(N)$) and saturation thresholds within a tight target error (MAPE $\le 7.4\%$).
* **How to interpret**: Plotted as response time vs agent population. The theoretical MVA curve is drawn as a line, and measured testbed averages are plotted as points. They align closely, especially in the saturating bottleneck regime.

---

### Figure F4 — Interactive-SLO Protection (E4)
* **Why it exists**: To demonstrate the isolation capabilities of the Start-time Fair Queueing (SFQ) scheduler.
* **What it proves**: That separating traffic by tier allows the gateway to protect interactive agents while pushing queueing delays onto background tasks.
* **How to interpret**: Compares baseline (FIFO) and QoS (WFQ + Admission) configurations side-by-side. The interactive tier's latency profile drops below the $150\text{ ms}$ SLO line in QoS mode, while background latency increases.

---

### Figure F5 — Contention Migration (E6)
* **Why it exists**: To trace where requests spend time as the number of MCP server replicas ($K$) scales over a fixed backend pool.
* **What it proves**: That scaling replica counts without adjusting admission control simply migrates queueing from the gateway into the backend, rendering scheduling ineffective.
* **How to interpret**: Shows queueing time divided by stage (proxy queue vs database pool queue) against replica count $K$. As $K$ increases, the database pool queue dominates, proving the need for proxy-level admission limits.

---

### Figure F6 — QPC vs Static Placement (E7 - Headline)
* **Why it exists**: The primary evaluation plot of the research paper.
* **What it proves**: That QPC matches the best static policy in normal conditions (Cliff) and is the only policy that passes SLOs when capacity is mismatched (Mismatch).
* **How to interpret**:
  * **Left Plot (Pool=8)**: Baseline fails; Static c=8, Static c=4, and QPC all cluster below the $150\text{ ms}$ SLO target.
  * **Right Plot (Pool=1)**: The obvious static config (Static c=8) over-admits, queueing migrates inside the database, and the SLO fails ($189\text{ ms}$ p99). QPC automatically probes and pulls the cap to $1$, keeping interactive latencies compliant ($74\text{ ms}$ p99).

---

### Figure F7 — Adaptation Timeline under Capacity Shift (E9)
* **Why it exists**: To trace the real-time adaptation of QPC when capacity drops mid-run.
* **What it proves**: That QPC dynamically re-identifies capacity limits and restores SLOs, whereas static policies remain degraded.
* **How to interpret**: Plotted as a timeline with a vertical dashed line indicating the capacity cut ($C = 8 \to 2$). Following the cut, both policies spike. The static policy line remains elevated, while the QPC line recovers to compliance after a brief active-probing transient.

---

### Figure F8 — Simulated Scale to 2000 Agents (E8)
* **Why it exists**: To evaluate the scalability of the framework beyond physical hardware limits using the calibrated digital twin.
* **What it proves**: That the QoS scheduler's protection holds at high concurrency levels.
* **How to interpret**: Sweeps agent count from $50$ to $2000$. The y-axis shows SLO compliance. In QoS mode, interactive compliance holds at $\approx 100\%$, while baseline FIFO compliance collapses to $40\%$.

---

### Figure F9 — Per-Backend Utilization (E8)
* **Why it exists**: To verify that per-backend admission caps prevent bottleneck propagation.
* **What it proves**: That the proxy isolates backends, preventing a saturated database from affecting filesystem or API operations.
* **How to interpret**: Shows utilization of the database vs filesystem over time under multi-tenant workloads. The database pool saturates at its capacity limit, while the filesystem utilization remains stable.

---

### Figure F10 — Verification on Real MCP Servers (E11)
* **Why it exists**: To validate the system when running in front of official, third-party MCP servers.
* **What it proves**: That the performance results are not an artifact of simulated reference servers.
* **How to interpret**: Shows interactive $p99$ latencies when fronting official `@modelcontextprotocol` servers. Baseline FIFO averages $573\text{ ms}$, while QoS cuts latency to $72\text{ ms}$, and QPC achieves $123\text{ ms}$ without configuration.

---

### Figure F11 — Blind Capacity Identification (E12)
* **Why it exists**: To verify the QPC probing state machine on an undocumented backend connection pool.
* **What it proves**: That the controller identifies the capacity knee solely from telemetric observations.
* **How to interpret**: The x-axis sweeps the proxy admission cap. The solid line shows measured throughput ($X$). Throughput rises linearly and then flattens at $c \approx 10$ (the true unconfigured pool size). The QPC probe's settled cap is shown at $c = 8$, representing a safe, conservative undershoot.

---

### Figure F12 — Mechanism Ablation & Opaque Limiter (E13)
* **Why it exists**: To isolate which components of the gateway contribute to interactive protection.
* **What it proves**: That **admission control is the load-bearing mechanism**. Without admission capping to pull queueing out of the backend, scheduling (WFQ-only) is ineffective.
* **How to interpret**: Shows $p99$ interactive latencies for: No QoS ($430\text{ ms}$), WFQ-only ($581\text{ ms}$), Opaque Limiter ($24\text{ ms}$), and WFQ + Admission ($37\text{ ms}$). The two runs with admission pass; the two without fail.

---

### Figure F14 — Background Burst Protection Timeline (E14)
* **Why it exists**: To demonstrate interactive tier isolation under transient workload spikes.
* **What it proves**: That the SFQ virtual-time scheduler insulates the interactive tier from sudden background load floods.
* **How to interpret**: Shows interactive and background request latencies over time. When a massive background workload burst is injected, background queueing delay spikes, while the interactive latency line remains unaffected below the SLO threshold.

---

## Examples

### Regenerating Publication Figures
To parse saved experimental results and rebuild all figures under `results/figures/`:
```bash
make figures
```

### Running the Figures Pipeline Directly
You can run the analysis script and filter by figure name:
```bash
# Regenerate only the F6 headline comparison figure
.venv/bin/python -m analysis.figures --only f6_qpc_vs_static
```

---

## Notes
> [!IMPORTANT]
> **Serif fonts and Styling**: The figures pipeline is configured to produce IEEE/ACM-compliant Matplotlib styles. It uses Serif typography, greyscale-compatible colorblind-safe color schemes, and bootstrap 95% confidence intervals as error bars.

---

## Related Pages
* [Experiments](Experiments.md) — The workloads that generated the data for these figures.
* [Theory](Theory.md) — The equations behind the model validation plots.
* [Research Paper](Research-Paper.md) — Where these figures are embedded.

---

## Navigation Footer
[<- Previous Page: Experiments](Experiments.md) | [Home](Home.md) | [Next Page: Research Paper](Research-Paper.md)
