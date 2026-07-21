# MCP-QoS: Frequently Asked Questions (FAQ)

## Introduction
This page provides answers to frequently asked questions about the design, implementation, evaluation, and operations of the MCP-QoS framework.

---

## Purpose
Operating and research validation of closed-loop QoS frameworks involves intersecting concepts from software engineering, control theory, and queueing mathematics. This FAQ exists to provide clear, grounded answers to common questions raised by developers, operators, and academic reviewers.

---

## Explanation

### 1. General Architecture & Design

#### Q1: What is MCP-QoS in simple terms?
MCP-QoS is an adaptive traffic gateway proxy and capacity identification framework designed to manage and protect Model Context Protocol (MCP) tool execution pipelines from resource exhaustion.

#### Q2: What problem does this framework solve?
When multiple autonomous AI agents (e.g. coding assistants, data pipelines) execute tool calls concurrently, they contend for bounded backend resources (PostgreSQL connection pools, filesystem locks, rate-limited APIs). This causes tail latency to explode (the "latency cliff"), starving interactive developer workflows. MCP-QoS intercepts and prioritizes these requests at the gateway.

#### Q3: How is MCP-QoS different from a standard API Gateway?
Standard L4/L7 API gateways (like nginx or Envoy) are payload-opaque. They see only HTTP bytes and cannot inspect JSON-RPC 2.0 payloads. They cannot identify which tool is called, which database it will target, whether it is a read or write operation, or what its cost class is. MCP-QoS decodes the payload to classify and schedule traffic semantically.

#### Q4: Why is this framework referred to as "payload-semantic"?
Because it reads and interprets the JSON-RPC `method` and `params` of the MCP `tools/call` message. This allows it to classify calls by priority tier, backend targets, execution cost classes, and safe read/write characteristics before routing.

#### Q5: Does MCP-QoS require modifying existing MCP servers?
No. The gateway proxy fronts standard, unmodified MCP servers. It intercepts standard JSON-RPC 2.0 transport requests, schedules them, and proxies them to the servers.

#### Q6: Where does the contention occur in the system?
Contention occurs in the bounded connection pool limits of database backends (controlled by `PG_POOL_MAX` in Postgres) or concurrent query semaphores in API servers (controlled by `API_CONCURRENCY` in the stub server).

#### Q7: What is the "Latency Cliff"?
The latency cliff is the sharp rise in tail latency ($p99$) that occurs when agent request concurrency crosses the physical capacity of the backend. Below capacity, latency is low and flat; above it, requests accumulate inside the backend, causing response times to degrade.

#### Q8: What is the "Contention-Migration Knee"?
The knee $N^* = c \cdot (1 + Z/S)$ represents the agent population threshold at which the backend database connection pool becomes the dominant bottleneck.

#### Q9: What does "Queue Relocation" mean?
Queue relocation is the process of forcing requests to queue inside the proxy gateway (where they can be prioritized using Weighted Fair Queueing) rather than letting them flow unchecked into the backend connection pool (where they queue in an opaque, un-prioritized FIFO order).

#### Q10: Does this replace LLM serving schedulers?
No. MCP-QoS operates at the tool execution half of the agentic loop. It does not schedule GPU prompts, weights, or tokens.

---

### 2. Data Plane & Enforcement

#### Q11: What scheduling algorithm is used in the data plane?
The data plane implements virtual-time Start-time Fair Queueing (SFQ).

#### Q12: How are client priorities categorized?
Requests are classified into three priority tiers:
1. **Interactive**: Human-in-the-loop developer tools (SLO: $p99 \le 150\text{ ms}$, priority value 1.0).
2. **Batch**: Automated workspace script loops (SLO: $p99 \le 500\text{ ms}$, priority value 0.6).
3. **Background**: Low-priority crawler daemons (SLO: $p99 \le 2000\text{ ms}$, priority value 0.2).

#### Q13: How does the gateway know the priority tier of a request?
Clients inject the tier metadata into the request HTTP headers using the key `X-Agent-Tier` (values: `interactive`, `batch`, `background`).

#### Q14: What happens if the `X-Agent-Tier` header is missing?
The classifier falls back to designating the request as `interactive` to prevent accidental starvation, or uses a call-rate fallback when configured (CN4).

#### Q15: How are tool calls mapped to cost classes?
Tools are mapped statically to cost classes Small (S), Medium (M), and Large (L) (e.g. `db_query_simple` maps to M, while `db_query_complex` maps to L).

#### Q16: What is the difference between simple and complex database queries in the testbed?
Simple queries perform point-lookup topic counts. Complex queries perform full-table group-by aggregations over a seeded table containing 50,000 rows.

#### Q17: What is the purpose of `DB_COMPLEX_FACTOR`?
Postgres compiles aggregates extremely fast ($\le 5\text{ ms}$). To simulate realistic analytical workloads without faking delays, `DB_COMPLEX_FACTOR=8` forces Postgres to perform cross-joins, scaling service execution times to $\approx 40\text{ ms}$.

#### Q18: What is the proxy overhead?
The proxy overhead represents the time added by proxy processing, calculated as $\text{total} - \text{exec} - \text{queue}$. In uncontended states, the $p99$ overhead is benchmarked at **$0.35\text{ ms}$** (PASS, Gate G2).

#### Q19: Is token-bucket policing required?
No. Token-bucket rate limiting is optional and off by default. The primary enforcement is managed by the SFQ scheduler and backend admission gates.

#### Q20: What is single-flight request coalescing?
For idempotent `READ` calls (like reading a file), the classifier hashes the tool name and arguments into a deduplication key. If an identical request is already in-flight, the proxy groups the second request to wait for the returning result, reducing backend load.

---

### 3. Control Plane & Capacity Probing

#### Q21: What is the primary role of the QPC controller?
The QPC loop acts as a closed-loop controller that polls gateway telemetry, estimates service parameters, runs queueing models, and dynamically adjusts proxy weights and caps.

#### Q22: What is the QPC capacity probe?
The capacity probe is an active state machine (`idle -> down -> settled`) that sweeps the proxy's admission cap down, measures throughput, and identifies the bottleneck knee of a backend without prior configuration.

#### Q23: Why do we need active probing?
Because a backend's effective concurrency cannot be identified from a single saturated operating point. A saturated database pool satisfies the utilization law degenerately, because service times inflate to absorb queueing delays. Probing is required to find the exact boundary where throughput drops.

#### Q24: What does the `down` state do?
In the `down` state, the probe sweeps the cap downward using a logarithmic grid: `32 -> 8 -> 2 -> 1`, dwelling at each step for a set number of intervals.

#### Q25: How does the controller determine the knee?
It compares the throughput at the current cap against the nearest step above. If throughput drops below the `KNEE_RATIO` threshold (default: 0.65), it knows it has crossed the capacity threshold.

#### Q26: What does the `settled` state do?
Once the capacity threshold is identified, the cap is locked at the lossless limit. The optimizer is then unblocked to configure weights and policies, while the probe monitors for shifts.

#### Q27: How does QPC handle capacity shifts (e.g. database pool resized)?
If throughput deviates from the settled anchor by more than 40% for 5 consecutive ticks, the probe flags a shift, clears the history, and initiates a warm-start re-probe starting at 2x the old cap.

#### Q28: What is a warm-start re-probe?
Instead of starting the re-probe at the budget cap of 32 (which would re-flood the backend and inflate tail latencies), the probe warm-starts at 2x the old cap.

#### Q29: What is the persistent warm-start?
Every 5 intervals, the controller writes its active probe state and throughput tables to `~/.mcpqos/probe_state.json`. If the controller restarts within 5 minutes, it restores these tables, preventing a cold re-probe.

#### Q30: What is the hysteresis threshold?
To prevent policy oscillation, the controller only applies configuration changes if the predicted SLO-attainment objective improves by more than $\epsilon = 0.05$.

---

### 4. Mathematical Modeling & Simulation

#### Q31: What queueing model is used in the control plane?
The control plane uses a closed queueing-network model solved with exact Mean Value Analysis (MVA).

#### Q32: Why is the model closed rather than open?
Because agents are closed-loop; they block awaiting tool returns, meaning the total population of requests is bounded by the agent count.

#### Q33: How accurate is the MVA model?
It is validated against physical testbed measurements with a Mean Absolute Percentage Error (MAPE) of **7.4%** (PASS, Gate G3).

#### Q34: What is the SimPy Digital Twin?
The Digital Twin is a discrete-event simulator that models agents, WFQ gates, and connection pool resources. It is validated against testbed sweeps with a **5.5% MAPE** (PASS, Gate G5).

#### Q35: What scale was evaluated using the simulator?
The simulator swept workloads up to 2000 concurrent agents, showing that QoS holds interactive compliance at 100% while baseline FIFO collapses.

---

### 5. Troubleshooting & Operations

#### Q36: How do I run the smoke test?
Execute:
```bash
make smoke
```

#### Q37: What is the purpose of the doctor subcommand?
It runs a system diagnostics check:
```bash
mcpqos doctor
```

#### Q38: How do I run Postgres for experiments?
You can spin up a local PostgreSQL cluster on port 5433 using:
```bash
make pg-local
```
Tear down using:
```bash
make pg-local-down
```

#### Q39: Why does E13 conclude that admission control is the load-bearing mechanism?
Because in ablation tests, runs with admission capping passed SLOs, while scheduling-only (WFQ-only) failed. If the backend is flooded, the queue queues inside the database pool where the proxy cannot prioritize them.

#### Q40: If an opaque limiter matches WFQ given the same cap, why is QPC needed?
Because an opaque limiter requires you to configure the correct cap in advance. In mismatched or shifting environments, static caps fail. QPC is required because it discovers the cap online without manual tuning.

---

## Examples

### Accessing the FAQ
This FAQ page is indexed in the main wiki pages. To query specific error resolutions described here, consult [Troubleshooting](Troubleshooting.md).

---

## Notes
> [!NOTE]
> All latency evaluations, figures, and FAQ thresholds are grounded in measurements compiled from physical database pools and API stubs, and exclude initial warmup times.

---

## Related Pages
* [Troubleshooting](Troubleshooting.md) — Steps to resolve issues.
* [Theory](Theory.md) — Queueing network equations.
* [Experiments](Experiments.md) — Verification logs.

---

## Navigation Footer
[<- Previous Page: Roadmap](Roadmap.md) | [Home](Home.md) | [Next Page: Glossary](Glossary.md)
