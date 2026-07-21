# MCP-QoS: Glossary

## Introduction
This glossary defines the core concepts, abbreviations, and terminology used across the MCP-QoS framework, academic papers, and configuration files.

---

## Purpose
Managing Quality of Service for multi-agent tool execution platforms involves combining concepts from software engineering (Model Context Protocol, JSON-RPC, proxies), queueing theory (Mean Value Analysis, closed queueing networks, utilization laws), and control systems (receding-horizon optimization, active capacity probing). A standardized glossary ensures consistent usage across documents.

---

## Explanation

* **Admission Cap ($c_b$)**: The maximum number of concurrent requests allowed to execute on backend $b$ simultaneously. Enforced at the gateway to relocate queueing out of the backend.
* **Admission Control**: The gateway enforcement gate that holds incoming requests when active execution counts reach the designated cap.
* **API Stub**: A rate-limited, concurrency-bounded HTTP server simulating external service bottlenecks (modeled as an M/M/c/K queueing station).
* **Baseline Mode**: An A/B testing state where QoS enforcement is disabled (`QOS_ENABLED=0`). Incoming requests are forwarded in First-In-First-Out (FIFO) order.
* **Capacity Probing**: The active control sequence where QPC sweeps admission limits downward to locate the throughput knee of undocumented or dynamic backends.
* **Change-Point Detection**: A z-score mean-shift detector running on the estimator's total arrival rate to identify workload shifts.
* **Closed Queueing Network**: A queueing network where the number of jobs is bounded by a fixed population $N$ (the concurrent agent count).
* **Contention-Migration Knee ($N^*$)**: The agent population limit at which queueing migrates from the proxy into the backend connection pool:
  $$N^* = c \cdot \left(1 + \frac{Z}{S}\right)$$
* **Cost Class**: Small (S), Medium (M), or Large (L) classifications representing the predicted execution cost of a tool call.
* **Discrete-Event Simulation (DES)**: A simulation technique where time advances from event to event (e.g. request arrival, release) rather than in fixed ticks.
* **Digital Twin**: The SimPy discrete-event simulator calibrated to duplicate the behaviors of the physical testbed.
* **Dwell Time**: The minimum duration (in control intervals) that QPC must hold a cap or configuration before modifying it, preventing system oscillation.
* **Effect Class**: READ, WRITE, or EXTERNAL categorization of tools, driving retry and request coalescing rules.
* **EWMA (Exponentially Weighted Moving Average)**: Smoothing filter used by the online estimator to track arrival rates, service times, and tail ratios.
* **Hysteresis**: Control safety constraint: new policies are only applied if the predicted objective improvement exceeds $\epsilon = 0.05$.
* **Knee Ratio (KNEE_RATIO)**: The throughput comparison threshold (default: 0.65) used by the probe to identify capacity knee collapses.
* **Little's Law**: Fundamental queueing equation relating queue population ($N$), arrival rate ($\lambda$), and wait time ($W$):
  $$N = \lambda \cdot W$$
* **MAPE (Mean Absolute Percentage Error)**: Metric used to evaluate model accuracy, targeted at $\le 20\%$ for G3 and G5 validation.
* **MCP (Model Context Protocol)**: Stateless JSON-RPC 2.0 protocol standardizing tool call interfaces for AI agents.
* **MVA (Mean Value Analysis)**: Mathematical algorithm (Reiser–Lavenberg) used to solve closed queueing network latencies and throughputs.
* **Objective Function ($J$)**: The weighted SLO compliance score maximized by the optimizer.
* **Opaque Limiter**: A payload-agnostic L7 rate/concurrency limiter representing standard service mesh boundaries.
* **Persistent Warm-Start**: Controller saving its capacity tables to `~/.mcpqos/probe_state.json` to warm-start after process restarts.
* **Proxy Overhead**: Latency added by proxy processing, benchmarked at $0.35\text{ ms}$ p99.
* **QPC (QoS Placement Controller)**: The receding-horizon controller loop coordinating estimation, MVA modeling, and active probing.
* **Queue Relocation**: Capping concurrent requests at the gateway to relocate queueing out of the opaque backend connection pool.
* **Regime**: Operating parameters; in E7, the Cliff regime has pool 8, while the Mismatch regime has pool 1.
* **SFQ (Start-time Fair Queueing)**: Virtual-time scheduling discipline prioritizing requests in increasing start-tag order.
* **Shift Ratio**: The deviation threshold (default: 0.40) used to identify capacity shifts in settled backends.
* **SLO (Service Level Objective)**: Target performance goals (e.g. interactive p99 latency $\le 150\text{ ms}$).
* **Tail Ratio ($\gamma$)**: The estimated scaling factor ($p99 / mean$) used to predict tail latencies from mean queueing outputs.
* **Think Time ($Z$)**: The interval client agents think between executing tool sessions.
* **Tool Poisoning**: Security threat where a compromised server advertises malicious tools to hijack agent execution.
* **WFQ (Weighted Fair Queueing)**: Scheduler releasing queued requests based on virtual tags calculated from tier weights.

---

## Examples

The hierarchy of contribution and claim tags referenced in code and documents:

| Tag | Concept | Reference Document |
|---|---|---|
| **C-A** | QoS Placement Controller | [Queue-Placement-Controller.md](Queue-Placement-Controller.md) |
| **C-B** | Queueing-Network Model | [Theory.md](Theory.md) |
| **C-C** | Payload-Semantic Scheduler | [Data-Plane.md](Data-Plane.md) |
| **C-D** | Estimator & Adaptation Engine | [Control-Plane.md](Control-Plane.md) |
| **C-E** | Calibrated Digital Twin | [Simulation.md](Simulation.md) |

---

## Notes
> [!NOTE]
> Detailed mathematical derivations for terms like **MVA** and the **Contention-Migration Knee** are located under the [Theory](Theory.md) documentation page.

---

## Related Pages
* [Theory](Theory.md) — Equations behind MVA and the knee.
* [Research Paper](Research-Paper.md) — Academic context.
* [FAQ](FAQ.md) — Common questions.

---

## Navigation Footer
[<- Previous Page: FAQ](FAQ.md) | [Home](Home.md) | [Next Page: API Reference](API-Reference.md)
