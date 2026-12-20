# MCP-QoS: Configuration

## Introduction
The runtime configuration of MCP-QoS is managed through environment variables, command-line arguments, and dynamic runtime API endpoints. This page explains the configuration hierarchy, details all parameters across components, and documents the SLO thresholds and scheduler policies.

---

## Purpose
In a research and development framework, the ability to fine-tune network timeouts, concurrency limits, scheduler weights, and control loop variables is essential. Proper configuration ensures that developers can simulate target network scenarios, size connection pools accurately, and evaluate the proxy's behavior across different workloads.

---

## Explanation

### Configuration Hierarchy
Settings are resolved in the following priority order (highest to lowest):
1. **Runtime Override**: Configuration pushed dynamically via REST API endpoints (e.g. `POST /control/config` or `POST /admin/concurrency`), which bypass environment defaults.
2. **Command Line Flags**: Values provided to execution scripts or CLI commands (e.g., `mcpqos serve --api-concurrency 8`).
3. **Environment Variables**: Settings read at process startup (e.g., `QOS_ENABLED=1`).
4. **Hardcoded Defaults**: System fallbacks specified within the Python source code.

---

### Ports Reference
The default ports used by components in the workspace:

| Port | Service | Description / Override |
|---|---|---|
| `8000` | MCP-QoS Proxy (Default) | Standard proxy port; overridable via `PROXY_PORT`. |
| `8010` | MCP-QoS Proxy (E7 / Manual) | Dedicated port to avoid conflict with local dev ports. |
| `8001` | Reference MCP Server | Endpoint for the stateless reference tool runner. |
| `8002` | API Stub Server | Simulated rate-limited external HTTP backend. |
| `5433` | PostgreSQL | Database port (avoids clashing with default system `5432`). |
| `8100` | Lab UI / Server | React Research Lab HTTP interface. |
| `6379` | Redis | Token bucket policing database (Docker-compose only). |
| `9090` | Prometheus | Metrics collection scraper (Docker-compose only). |
| `3000` | Grafana | Metrics visualization dashboard (Docker-compose only). |

---

### Component Configurations

#### 1. Reference MCP Server (`mcp_servers/reference_server.py`)
These variables control the backend behavior and database connectivity of the reference server:

| Environment Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | *(unset)* | PostgreSQL DSN. If unset, database tools fall back to simulated latency. |
| `PG_POOL_MAX` | `10` | **The contention knob**: Bounded connection pool size. |
| `DB_COMPLEX_FACTOR` | `1` | Multiplier for `db_query_complex` (value `8` translates to a ~40 ms service time). |
| `API_STUB_URL` | *(unset)* | API-stub endpoint. If unset, `slow_api` calls are simulated. |
| `MCP_LATENCY_MULTIPLIER` | `1.0` | Scaling factor applied to simulated fallback latencies. |

#### 2. Proxy Gateway (`dataplane/proxy.py`)
These variables configure data plane intercept behaviors:

| Environment Variable | Default | Description |
|---|---|---|
| `QOS_ENABLED` | `0` | Initial execution mode: `0` for baseline FIFO, `1` for active WFQ + admission. |
| `TOKEN_BUCKET_ENABLED` | `0` | Enable token-bucket rate limits per tier in the QoS path. |
| `MCP_SERVER_URL` | `http://127.0.0.1:8001/mcp` | The target server to forward requests to. |
| `MCP_TRACE_PATH` | `results/scratch/proxy_trace.jsonl` | File path where JSONL latency-decomposition logs are written. |

#### 3. Scheduler (`dataplane/scheduler.py`)
Allows hardcoding admission caps before the QPC controller loop starts:

| Environment Variable | Default | Description |
|---|---|---|
| `QOS_CAP_<BACKEND>` | Dynamic | Override default capacities (e.g. `QOS_CAP_POSTGRES=4`). |

* **Default Capacities**: `postgres` = 8, `external_api` = 8, `fs` = 64, `unknown` = 32.
* **Default WFQ Weights**: `interactive` = 8, `batch` = 5, `background` = 1.
*(Both capacities and weights are typically overwritten dynamically by the controller).*

#### 4. API Stub Backend (`backends/api_stub/server.py`)
Parameters for the mock external service:

| Environment Variable | Default | Description |
|---|---|---|
| `API_CONCURRENCY` | `8` | Maximum concurrent execution slots (**C**). |
| `API_QUEUE_MAX` | `64` | Maximum queue size before returning HTTP 429 (**K**). |
| `API_BASE_MS` | `80` | Mean service execution time (milliseconds). |
| `API_JITTER_MS` | `20` | Standard deviation of service times (milliseconds). |

---

### Policy Configuration (SLO Book)
The Optimization engine (`control/optimizer.py`) evaluates candidate schedules against a target Service Level Objective (SLO) Book. The default constraints defined in the SLO Book are:

| Tier | Target Latency | Target Compliance | Value ($v_\pi$) |
|---|---|---|---|
| **Interactive** | $\le 150\text{ ms}$ | $\ge 99\%$ | `1.0` |
| **Batch** | $\le 500\text{ ms}$ | $\ge 95\%$ | `0.6` |
| **Background** | $\le 2000\text{ ms}$ | $\ge 50\%$ | `0.2` |

The objective optimizer calculates the performance objective $J$:
$$J = \sum_{\pi} v_{\pi} \cdot \beta_{\pi}$$
where $\beta_{\pi}$ is the sigmoid-smoothed target SLO compliance probability predicted by the queueing model.

---

## Examples

### Running the Proxy in Standalone QoS Mode
You can disable the control loop and set a static policy by combining variables:
```bash
# Enable QoS, set database admission cap to 4, and log traces to results
QOS_ENABLED=1 QOS_CAP_POSTGRES=4 MCP_TRACE_PATH=results/test_trace.jsonl make proxy
```

### Simulating a Bounded Postgres pool
To run the reference server in front of a Postgres database with a strict connection pool of size 2:
```bash
make server DATABASE_URL=postgresql://postgres:mcpqos@127.0.0.1:5433/mcpqos PG_POOL_MAX=2
```

---

## Notes
> [!IMPORTANT]
> When `QOS_ENABLED=0` (default), the proxy behaves as a standard stateless HTTP proxy. Telemetry is collected, but no scheduling (WFQ) or admission capping occurs. The control plane can dynamically switch this to `1` by writing to the `/control/config` endpoint.

---

## Related Pages
* [CLI Reference](CLI-Reference.md) — How to pass configuration overrides in CLI commands.
* [Control Plane](Control-Plane.md) — How the QPC loop reads and writes configuration dynamically.
* [Data Plane](Data-Plane.md) — The components that enforce these variables.

---

## Navigation Footer
[<- Previous Page: CLI Reference](CLI-Reference.md) | [Home](Home.md) | [Next Page: Request Lifecycle](Request-Lifecycle.md)
