# MCP-QoS: Request Lifecycle

## Introduction
The request lifecycle in MCP-QoS spans both synchronous data-plane enforcement and asynchronous control-plane adaptation. This page traces the exact path a tool call takes from the client agent through classification, scheduling, admission, and backend execution, ending with telemetry generation and closed-loop policy updating.

---

## Purpose
Understanding the request lifecycle is crucial for debugging performance anomalies, analyzing scheduling latency, and understanding the causal relationship between control decisions and queueing behaviors. Tracing the step-by-step request progression reveals where delay is spent and how the controller acts to protect SLO compliance.

---

## Explanation

The system operates two parallel, intersecting lifecycles: the **Synchronous Request Path** (Data Plane) and the **Asynchronous Feedback Loop** (Control Plane).

### 1. Synchronous Request Path (Data Plane)

```mermaid
sequenceDiagram
    autonumber
    actor Agent as Agent Client
    participant Proxy as MCP-QoS Proxy
    participant Classifier as Classifier
    participant Scheduler as SFQ Scheduler
    participant Gate as Admission Gate
    participant MCPServer as MCP Server
    participant Backend as Bounded Backend

    Agent->>Proxy: POST /mcp (JSON-RPC tools/call + X-Agent-Tier)
    Note over Proxy: Record arrival timestamp (t0)
    Proxy->>Classifier: Extract method and arguments
    Classifier-->>Proxy: Return (tier, backend, cost_class, effect_class, dedup_key)
    
    Proxy->>Scheduler: Queue request by target backend
    Note over Scheduler: Compute virtual start-time tag based on tier weight
    
    rect rgb(240, 240, 240)
        Note over Scheduler, Gate: Queueing Phase (If active >= cap)
        Gate->>Gate: Check concurrency vs cap (c_b)
    end
    
    Gate->>MCPServer: Release and forward tools/call
    Note over MCPServer: Translate to backend queries
    MCPServer->>Backend: Execute (e.g. SQL query or API call)
    Backend-->>MCPServer: Return raw data
    MCPServer-->>Gate: Return JSON-RPC response
    
    Gate-->>Proxy: Pass response back
    Note over Proxy: Record execution complete (t1)<br/>Calculate stage latency metrics
    Proxy->>Agent: Return final JSON-RPC response
```

#### Detailed Stage Breakdown:
1. **Agent Request**: The AI agent constructs a standard JSON-RPC request for `tools/call`. It attaches an `X-Agent-Tier` header (value: `interactive`, `batch`, or `background`) and posts to the proxy's `/mcp` endpoint.
2. **Gateway Reception**: The proxy intercepts the request, assigns a unique transaction ID, and takes a high-precision nanosecond timestamp ($t_0$).
3. **Semantic Classification**: The classifier (`dataplane/classifier.py`) decodes the JSON body. It maps the tool to a specific **backend ID**, identifies its **cost class** (Small, Medium, Large based on query parameters), determines the **effect class** (READ/WRITE), and hashes the inputs into a deduplication key.
4. **Weighted Fair Queueing**: If QoS is enabled, the scheduler (`dataplane/scheduler.py`) maps the request to a Start-time Fair Queueing (SFQ) virtual-time scheduler. It assigns virtual start and finish tags using the priority tier's dynamic weights.
5. **Admission Gate**: The request is placed in the backend's admission gate. If the number of requests currently executing on that specific backend is less than its concurrency cap ($c_b$), the request passes. Otherwise, it blocks in the proxy queue.
6. **Tool Execution**: The proxy forwards the request to the unmodified reference MCP server, which issues the actual query to the backend (e.g., PostgreSQL or the external API).
7. **Telemetry and Latency Decomposition**: Once the response is received, the decomposer (`dataplane/decomposer.py`) takes timestamp ($t_1$) and calculates:
   * `queue_ms`: Time spent waiting in the proxy queue.
   * `exec_ms`: Time spent executing in the backend.
   * `overhead_ms`: Internal proxy processing overhead.
   The decomposer writes a trace row to `results/scratch/proxy_trace.jsonl` and adds metrics to a rolling in-memory window.
8. **Client Response**: The gateway returns the result payload to the calling agent.

---

### 2. Asynchronous Feedback Loop (Control Plane)

While requests flow through the data plane, the QPC control plane operates a 1 Hz polling and actuation loop to update scheduling weights and admission limits:

```mermaid
graph TD
    subgraph DataPlane [Proxy Runtime]
        TR[Latency Traces]
        ST[Telemetry State]
    end

    subgraph ControlLoop [QPC Control Plane]
        Poll[1. Poll Telemetry]
        Est[2. Estimator Update]
        Prb[3. Capacity Probing]
        MVA[4. Queueing Network prediction]
        Opt[5. Optimizer Placement]
        Act[6. Actuate config]
    end

    TR --> ST
    ST -- GET /control/state --> Poll
    Poll --> Est
    Est --> Prb
    Est --> MVA
    MVA --> Opt
    Prb --> Opt
    Opt --> Act
    Act -- POST /control/config --> DataPlane
```

#### Detailed Control Loop Breakdown:
1. **Poll Telemetry**: Every second, the controller requests aggregated sliding-window metrics from the proxy (`GET /control/state`).
2. **Estimator Update**: The estimator (`control/estimator.py`) updates exponentially weighted moving averages (EWMA) of arrival rates ($\lambda_\pi$), service time distributions ($S_b$), and checks for regime changes or distribution shifts.
3. **Capacity Probing**: If a backend's capacity is unconfirmed, the QPC probe state machine sweeps the backend's concurrency cap down, measuring throughput ($X$) at each point to identify the knee.
4. **Queueing Model Prediction**: The controller runs Mean Value Analysis (MVA) on its closed queueing-network model (`control/qnetwork_model.py`) to predict SLO compliance under different cap configurations.
5. **Optimizer Placement**: The optimizer (`control/optimizer.py`) searches possible configurations to select the weights and caps that maximize the weighted SLO attainment objective $J$.
6. **Actuation**: The controller pushes the new policy configuration via `POST /control/config` to the proxy, updating the scheduler's capacities and weights immediately without restarting services.

---

## Examples

### Telemetry State Output (`GET /control/state`)
The controller consumes JSON structures detailing current queue metrics:

```json
{
  "qos_enabled": true,
  "backends": {
    "postgres": {
      "active_count": 3,
      "capacity": 8,
      "queue_size": 2,
      "service_time_p50": 12.4,
      "throughput": 42.1
    }
  },
  "tiers": {
    "interactive": {
      "arrival_rate": 10.5,
      "latency_p99": 92.0,
      "slo_compliance": 1.0
    }
  }
}
```

---

## Notes
> [!NOTE]
> If a capacity shift is detected (e.g. database pool resized from 8 to 2), the estimator marks the capacity estimation as stale, triggers a change-point event, and forces the probe to re-verify backend limits. This transient re-verification may temporarily increase tail latency before stabilizing.

---

## Related Pages
* [Data Plane](Data-Plane.md) — The proxy and scheduler code.
* [Control Plane](Control-Plane.md) — Telemetry polling and optimization.
* [Queue Placement Controller](Queue-Placement-Controller.md) — Probing mechanics.

---

## Navigation Footer
[<- Previous Page: Configuration](Configuration.md) | [Home](Home.md) | [Next Page: Data Plane](Data-Plane.md)
