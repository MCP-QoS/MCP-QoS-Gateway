# MCP-QoS: Data Plane

## Introduction
The data plane of MCP-QoS represents the synchronous request execution path. It acts as a payload-semantic proxy that intercepts JSON-RPC `tools/call` requests from AI agents, classifies them, schedules them via Weighted Fair Queueing (WFQ), manages admission gates to protect backend connection ceilings, and decomposes processing latency.

---

## Purpose
In multi-agent environments, traditional network gateways (operating at layer 4 or layer 7 HTTP levels) cannot inspect the internals of Model Context Protocol calls. They are blind to which backend database pool a tool will query, the read/write nature of a call, or the computational cost class. The MCP-QoS data plane exists to provide a semantic-aware proxy layer that can isolate and schedule traffic at the application layer to enforce QoS policies and prevent backend overload.

---

## Explanation

### 1. The Semantic Classifier
The classifier (`dataplane/classifier.py`) extracts routing and scheduling metadata from incoming HTTP headers and JSON-RPC payloads:
* **Priority Tier**: Determined from the `X-Agent-Tier` header (`interactive`, `batch`, or `background`). If the header is missing, it falls back to a default value of `interactive`.
* **Backend Identification**: Map tools to their designated physical backends (`postgres`, `external_api`, or `fs`).
* **Effect Class**: Classify calls as `READ`, `WRITE`, or `EXTERNAL` (allowing retry budgeting, single-flight coalescing, and caching).
* **Cost Class**: Classify tool execution size as `S`, `M`, or `L` based on execution profiles.
* **Deduplication Key**: A SHA-1 hash of the tool name and normalized arguments, generated exclusively for idempotent `READ` calls to support request coalescing.

#### Static Tool Mappings
The proxy implements a tool-to-backend translation matrix:

| Tool Name | Operation Effect | Cost Class | Target Backend |
|---|---|---|---|
| `file_read` | `READ` | Small (S) | `fs` (Filesystem) |
| `db_query_simple` | `READ` | Medium (M) | `postgres` (Database) |
| `db_query_complex` | `READ` | Large (L) | `postgres` (Database) |
| `write_record` | `WRITE` | Medium (M) | `postgres` (Database) |
| `slow_api` | `EXTERNAL` | Large (L) | `external_api` (HTTP API) |

---

### 2. Weighted Fair Queueing (WFQ)
MCP-QoS schedules tool executions using a variation of Start-time Fair Queueing (SFQ).
* **Virtual Time Allocation**: Each client tier is assigned a scheduling weight $w_\pi$.
* **Tag Assignment**: When a request enters the queue, it receives a virtual start tag $S(t)$ and finish tag $F(t)$ calculated as:
  $$S(t) = \max(V(t), S_{prev})$$
  $$F(t) = S(t) + \frac{L}{w_\pi}$$
  where $V(t)$ is the system's current virtual time, $S_{prev}$ is the tag of the previous request in the same tier, and $L$ is the cost class length.
* **Virtual Time Advancement**: Virtual time $V(t)$ is updated to the *starting* tag of the request currently being released for execution.
* **Wait Release Order**: Requests waiting for an occupied backend are released in increasing virtual start-tag order. Higher-priority tiers (higher weights) accumulate smaller start-tag increments and are released faster.

---

### 3. Per-Backend Admission Gates
The proxy implements individual concurrency gates for each backend, acting as semaphores that limit in-flight forwards:
* **Contention Isolation**: If the `postgres` backend saturates, the proxy caps PostgreSQL-bound requests at capacity $c_{postgres}$, causing them to queue in the gateway. Requests hitting the `fs` or `external_api` backends remain unaffected.
* **Capacity Bounds**:
  * `postgres`: Default limit of `8` (matches default DB pools).
  * `external_api`: Default limit of `8` (matches API rate limits).
  * `fs`: Default limit of `64` (high concurrency filesystem).
  * `unknown`: Default limit of `32`.

---

### 4. Queue Management & Slot Handoff
To avoid synchronization overhead and thundering herd problems, the admission gate implements direct slot handoff:
* **Slot Handoff**: When a request completes execution, the release routine (`release()`) does not simply increment a free counter. Instead, it extracts the next request from the SFQ scheduler queue and hands the execution slot directly to it.
* **Capacity Decreases**: If the control plane reduces a backend's capacity, the proxy does not kill active requests. The release path simply discards the returning execution slot, letting in-flight requests drain naturally until the active count falls below the new limit.

---

### 5. Latency Accounting
For every intercepted call, the proxy decomposer (`dataplane/decomposer.py`) calculates high-precision nanosecond stage timings:

```
  ┌─────────────────────────────────────────────────────────────┐
  │                        TOTAL LATENCY                        │
  └─────────────────────────────────────────────────────────────┘
  │ serialize │   queue_ms   │            exec_ms           │parse│
  └───────────┴──────────────┴──────────────────────────────┴─────┘
                             │  server_exec_ms  │ overhead  │
                             └──────────────────┴───────────┘
```

* `serialize_ms`: Time spent parsing the incoming JSON-RPC payload.
* `queue_ms`: Duration the request waited in the SFQ scheduler queue.
* `exec_ms`: Total forward round-trip measured at the proxy.
* `server_exec_ms`: Execution time reported by the target server (includes internal server-side connection queueing).
* `parse_ms`: Time spent parsing the response before sending it back.
* `proxy_overhead_ms`: System overhead introduced by proxy processing:
  $$\text{overhead} = \text{total} - \text{exec} - \text{queue}$$
  *(For a single-agent idle connection, proxy overhead is measured at just **0.35 ms** p99).*

---

## Examples

### Dynamic Reconfiguration (`POST /control/config`)
The control plane can dynamically actuate scheduler weights and admission caps at runtime.

```bash
# Push new capacity caps and scheduler weights to the proxy
curl -X POST http://127.0.0.1:8010/control/config \
  -H "Content-Type: application/json" \
  -d '{
    "qos_enabled": true,
    "weights": {
      "interactive": 12,
      "batch": 3,
      "background": 1
    },
    "caps": {
      "postgres": 4,
      "external_api": 2
    }
  }'
```

### Response State Telemetry JSON
The `/control/state` endpoint returns rolling-window telemetry aggregates:

```json
{
  "config": {
    "qos_enabled": true,
    "weights": {"interactive": 8, "batch": 5, "background": 1},
    "gates": {
      "postgres": {"capacity": 8, "in_flight": 8, "waiting": 14}
    }
  },
  "per_tier": {
    "interactive": {
      "n": 105,
      "rate_rps": 10.5,
      "p50_ms": 12.0,
      "p99_ms": 84.0,
      "mean_queue_ms": 2.4
    }
  },
  "per_backend": {
    "postgres": {
      "n": 105,
      "rate_rps": 10.5,
      "mean_server_ms": 14.1,
      "mean_queue_ms": 2.4
    }
  }
}
```

---

## Notes
> [!NOTE]
> **Warmup Filtering**: When evaluating experimental results, the proxy's initial startup and JIT-compilation times can introduce measurement outliers. High-accuracy latency verification commands automatically discard the initial `warmup_s` window from calculations.

---

## Related Pages
* [Request Lifecycle](Request-Lifecycle.md) — Steps a request takes through the proxy.
* [Control Plane](Control-Plane.md) — The control loop that decides caps and weights.
* [Configuration](Configuration.md) — Details on setting capacity caps.

---

## Navigation Footer
[<- Previous Page: Request Lifecycle](Request-Lifecycle.md) | [Home](Home.md) | [Next Page: Control Plane](Control-Plane.md)
