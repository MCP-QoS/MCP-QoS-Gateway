# MCP-QoS: API Reference

## Introduction
The MCP-QoS proxy gateway and Research Lab expose REST and WebSocket APIs to support runtime configuration, telemetry gathering, process orchestration, and trust scanning. This page documents all key endpoints, request/response JSON schemas, and operational examples.

---

## Purpose
Establishing a clear, documented API boundary between the data plane proxy, the control plane QPC loop, and visual dashboards ensures component decoupling. Developers can write custom controllers, ingest metrics into enterprise observability platforms, or write custom load scripts by hitting these standard JSON over HTTP interfaces.

---

## Explanation

---

### 1. Data Plane / Proxy Control API (Port `8010`)

#### `GET /healthz`
Returns gateway status and active execution flags.
* **Response**: `200 OK`
  ```json
  {
    "status": "ok",
    "target": "http://127.0.0.1:8001/mcp",
    "qos_enabled": true,
    "token_bucket": false,
    "trust_enabled": false
  }
  ```

#### `GET /control/state`
Returns rolling-window telemetry aggregates compiled from the proxy trace memory.
* **Query Parameters**:
  * `window_s` (float, default: `5.0`): The length of the rolling window in seconds.
* **Response**: `200 OK`
  ```json
  {
    "config": {
      "qos_enabled": true,
      "weights": {"interactive": 8, "batch": 5, "background": 1},
      "gates": {
        "postgres": {"capacity": 8, "in_flight": 4, "waiting": 1}
      }
    },
    "window_s": 5.0,
    "per_tier": {
      "interactive": {
        "n": 105,
        "rate_rps": 21.0,
        "ok_frac": 1.0,
        "mean_ms": 12.4,
        "p50_ms": 11.8,
        "p95_ms": 14.1,
        "p99_ms": 18.2,
        "mean_queue_ms": 0.15
      }
    },
    "per_backend": {
      "postgres": {
        "n": 105,
        "rate_rps": 21.0,
        "mean_server_ms": 12.1,
        "p10_server_ms": 9.5,
        "min_server_ms": 8.1,
        "mean_exec_ms": 12.2,
        "mean_queue_ms": 0.15
      }
    },
    "mix": {
      "interactive": {
        "postgres": 105
      }
    }
  }
  ```

#### `POST /control/config`
Updates proxy execution modes, priority scheduler weights, and backend admission caps immediately.
* **Request Body**:
  ```json
  {
    "qos_enabled": true,
    "weights": {
      "interactive": 10,
      "batch": 4,
      "background": 1
    },
    "caps": {
      "postgres": 4
    }
  }
  ```
* **Response**: `200 OK`
  ```json
  {
    "applied": true,
    "qos_enabled": true,
    "weights": {"interactive": 10, "batch": 4, "background": 1},
    "gates": {
      "postgres": {"capacity": 4, "in_flight": 4, "waiting": 3}
    }
  }
  ```

---

### 2. Multi-Server & Gateway Management APIs (Port `8010`)

#### `GET /control/upstreams`
Lists all physical MCP servers currently registered with the gateway.
* **Response**: `200 OK`
  ```json
  {
    "upstreams": [
      {
        "id": "upstream_postgres",
        "name": "Local Postgres Server",
        "transport": "stdio",
        "target": "npx -y @modelcontextprotocol/server-postgres",
        "status": "ready",
        "scorecard": {
          "grade": "A",
          "score": 95,
          "findings": []
        },
        "tools": ["db_query_simple", "db_query_complex"]
      }
    ],
    "legacy_target": null
  }
  ```

#### `POST /control/upstreams`
Registers and scans a new target MCP server.
* **Request Body**:
  ```json
  {
    "name": "Filesystem Tool Svr",
    "transport": "stdio",
    "target": "npx -y @modelcontextprotocol/server-filesystem /tmp"
  }
  ```
* **Response**: `200 OK` (or `502 Bad Gateway` if connect handshakes fail)

---

### 3. Research Lab Orchestration API (Port `8100`)

#### `POST /api/stack/start`
Spawns core proxy, server, and API stub subprocesses.
* **Response**: `200 OK`
  ```json
  {
    "status": "started",
    "pids": {
      "proxy": 34105,
      "server": 34106
    }
  }
  ```

#### `POST /api/stack/stop`
Terminates all running child subprocesses.
* **Response**: `200 OK`

#### `POST /api/inject/capacity`
Injects capacity adjustments into the resizable API stub backend to test dynamic shifts (E9 timeline).
* **Request Body**:
  ```json
  {
    "concurrency": 2
  }
  ```
* **Response**: `200 OK`

#### `GET /api/figures`
Lists compiled Matplotlib PNG files under `results/figures/` and returns the evaluation markdown text.
* **Response**: `200 OK`

#### `WS /ws/telemetry`
Establishes a WebSocket connection. Telemetry JSON frames are broadcasted at 2 Hz containing CPU, active queues, packet coordinates, and QPC probe states.

---

## Examples

### Polling Telemetry via cURL
To fetch the latest 2-second telemetry window:
```bash
curl http://127.0.0.1:8010/control/state?window_s=2.0
```

### Deploying New Policy via HTTPie
```bash
http POST http://127.0.0.1:8010/control/config \
  qos_enabled:=true \
  weights:='{"interactive":12,"batch":3,"background":1}' \
  caps:='{"postgres":2}'
```

---

## Notes
> [!IMPORTANT]
> Gateway REST endpoints (`/control/*`) do not enforce authentication by default in the research package. They bind to the local loopback interface (`127.0.0.1`) for execution safety. Do not expose port `8010` directly to public networks without configuring L7 proxy authentication.

---

## Related Pages
* [Data Plane](Data-Plane.md) — How the proxy processes API calls.
* [Control Plane](Control-Plane.md) — Controller execution triggers.
* [Dashboard](Dashboard.md) — Telemetry visualizer.

---

## Navigation Footer
[<- Previous Page: Glossary](Glossary.md) | [Home](Home.md) | [Next Page: License](License.md)
