# MCP-QoS: Performance

## Introduction
MCP-QoS is designed as a low-latency gateway runtime. The framework enforces Weighted Fair Queueing (WFQ) and per-backend admission caps with minimal CPU and latency overhead, preserving high throughput and protecting tail latencies under heavy congestion. This page documents the performance metrics, latency overhead benchmarks, scaling limits, and capacity identification performance recorded during the evaluation gates.

---

## Purpose
In multi-agent infrastructures, the introduction of a scheduling middleware layer must not become a bottleneck itself. If a gateway proxy introduces significant latency, it defeats the purpose of protecting interactive agent responsiveness. This page provides the empirical evidence proving that MCP-QoS adds sub-millisecond overhead, relocates queueing efficiently, and identifies backend capacities accurately without compromising system performance.

---

## Explanation

### 1. Latency Overhead Benchmark (Gate G2)
To measure the baseline latency added by the proxy, the system evaluates request round-trip times under zero contention (idle queue, single client agent). The latency decomposer breaks down transaction timing:
$$\text{proxy\_overhead} = \text{total\_latency} - \text{exec\_time} - \text{queue\_delay}$$

* **Gate G2 Requirement**: The $p99$ proxy overhead must be less than $5.0\text{ ms}$.
* **Observed Performance**: **$0.35\text{ ms}$** p99 overhead (G2 PASS).
* **Significance**: The FastAPI-based implementation introduces negligible processing delay. The system can handle high-throughput agent JSON-RPC messages without adding human-perceivable lag.

---

### 2. Tail Latency Protection & Queue Relocation
When agent concurrency exceeds backend connection pool capacities, a queue accumulates. MCP-QoS protects tail latencies by relocating this queue:

```
  Naive FIFO (Baseline):
  Agent Requests ──▶ Proxy (No queue) ──▶ MCP Server ──▶ Backend Pool (Opaque FIFO Queue)
                                                              ▲ Latency Explodes (~1450ms)
                                                              
  MCP-QoS (QoS Enabled):
  Agent Requests ──▶ Proxy (Semantic WFQ Queue) ──▶ MCP Server ──▶ Backend Pool (c_b Cap enforced)
                         ▲ Queue Relocated & Prioritized
```

* **Queue Relocation**: By capping in-flight requests to Postgres at $c_{postgres}$ at the gateway, the proxy prevents queueing inside the database's internal connection queue. Instead, requests queue in the gateway, where the SFQ scheduler can prioritize and reorder them.
* **Tail Reduction (E4 Result)**:
  * **Interactive p99 (FIFO)**: $1202\text{ ms}$ (62.5% compliance).
  * **Interactive p99 (QoS)**: **$238\text{ ms}$** (90.6% compliance).
  * **Interactive p99 (QPC)**: **$74\text{--}128\text{ ms}$** ($\ge 99.5\%$ compliance).
* **Blast Radius Isolation**: Per-backend admission gates prevent congestion on one backend (e.g. Postgres) from affecting requests destined for other backends (e.g. the local filesystem).

---

### 3. Throughput and Scaling Performance
Using the calibrated digital twin (`simulator/`), MCP-QoS was evaluated under high concurrency loads:
* **Interactive Throughput**: Holds a stable execution rate and maintains $100\%$ SLO compliance up to 2000 concurrent agents.
* **Load Absorption**: Low-priority background and batch tasks absorb the latency, with background latencies scaling linearly to absorb the queue backlog, keeping the interactive path clear.

---

### 4. Capacity Identification Performance (QPC Probing)
The QPC capacity probe identifies connection limits and rate-limit ceilings through active exploration:
* **Probing Speed**: Convergence is achieved logarithmically. Under a 1 Hz control loop with a step dwell time of 3 intervals, the probe sweeps the cap grid (`32 -> 8 -> 2 -> 1`) and settles on the optimal cap in under $20\text{ s}$ from initial saturation.
* **Warm-Start Efficiency**: If the controller restarts, it restores the capacity table from disk within $5\text{ minutes}$, bypassing the initial step-down exploration transient.
* **Shift Recovery Time (E9 Result)**: When Postgres or API concurrency changes mid-run, the settled-cap anchor monitor detects the shift and re-identifies the new capacity knee within $15\text{--}20\text{ s}$, restoring the interactive SLO.

---

## Examples

### Benchmarking Proxy Latency
Run the decomposer benchmark to log individual stage timings (serialize, queue, exec, parse, overhead):
```bash
mcpqos benchmark smoke
```
This writes a log line to `results/scratch/proxy_trace.jsonl` matching the following schema:
```json
{
  "timestamp": 1784673895.123,
  "tool": "db_query_simple",
  "tier": "interactive",
  "total_ms": 13.5,
  "queue_ms": 0.0,
  "exec_ms": 12.8,
  "server_exec_ms": 11.2,
  "proxy_overhead_ms": 0.31,
  "status_code": 200
}
```

---

## Notes
> [!NOTE]
> During active QPC capacity probing (when the cap is swept down to locate the knee), the system deliberately introduces temporary queueing for batch and background tiers. This exploration transient is required to measure throughput limits and is excluded from steady-state evaluations using the `warmup_s` config value.

---

## Related Pages
* [Experiments](Experiments.md) — Latency and compliance benchmarks.
* [Data Plane](Data-Plane.md) — Timings captured by the latency decomposer.
* [Simulation](Simulation.md) — Extrapolating throughput scaling.

---

## Navigation Footer
[<- Previous Page: Simulation](Simulation.md) | [Home](Home.md) | [Next Page: Troubleshooting](Troubleshooting.md)
