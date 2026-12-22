# Deployment

MCP-QoS runs as one process tree: the gateway (`/mcp`, `/control/*`, `/ui/`), the QoS Placement Controller, and, with `--demo`, the bundled reference MCP server. Everything except the gateway listens on loopback only.

## From PyPI or a checkout

```bash
pip install mcp-qos                # or: pip install -e ".[dev]" in a checkout
mcp-qos doctor
mcp-qos serve --upstream http://127.0.0.1:9000/mcp
```

See the [CLI reference](cli-reference.md) for every option.

## Docker

The root `Dockerfile` builds a gateway image with only the runtime dependencies (FastAPI, Uvicorn, HTTPX, and asyncpg for the demo tools). It runs as the unprivileged user `mcpqos` and has a health check on `/healthz`.

```bash
docker build -t mcp-qos .

# Gateway with the demo server behind it
docker run --rm -p 127.0.0.1:8010:8010 mcp-qos

# Gateway in front of your own server
docker run --rm -p 127.0.0.1:8010:8010 mcp-qos \
  mcp-qos serve --host 0.0.0.0 --upstream http://host.docker.internal:9000/mcp
```

Inside the container the gateway listens on `0.0.0.0` so Docker can publish it. Requests from your host then come from the Docker network, not loopback, so the management API refuses them unless you set `MCPQOS_ADMIN_TOKEN` (`docker run -e MCPQOS_ADMIN_TOKEN=…`). Enter the same token in the console under **Settings → Management token**.

`.dockerignore` keeps research data, manuscripts and local environments out of the build context.

## Docker Compose

`docker-compose.yml` runs the gateway, the controller and the demo server with a PostgreSQL backend:

```bash
cp .env.example .env          # set POSTGRES_PASSWORD, and optionally MCPQOS_ADMIN_TOKEN
docker compose up
docker compose --profile observability up   # adds Prometheus, Grafana and Redis
```

Every port is published on `127.0.0.1` only. To serve agents on other machines, change the gateway's port mapping deliberately, set `MCPQOS_MCP_TOKEN`, and put TLS in front.

## Environment variables

`mcp-qos config` prints the values in effect.

### Ports and console

| Variable | Default | Meaning |
|---|---|---|
| `MCPQOS_PROXY_PORT` | `8010` | Gateway port (or `serve --port`) |
| `MCPQOS_ADMIN_PORT` | unset | Separate loopback-only port for `/control/*` and `/ui/` |
| `MCPQOS_SERVER_PORT` | `8001` | Demo MCP server port |
| `MCPQOS_UI` | `1` | `0` turns the console off |

### Security

| Variable | Default | Meaning |
|---|---|---|
| `MCPQOS_MCP_TOKEN` | unset | Bearer token required on `/mcp` |
| `MCPQOS_ADMIN_TOKEN` | unset | Token for the management API from other hosts |
| `MCPQOS_ADMIN_LOOPBACK` | `1` | `0` requires the admin token on this machine too |
| `MCPQOS_AGENT_TOKENS` | unset | Per-agent identity tokens, `agent=token,…` or JSON |
| `MCPQOS_AGENT_SIGNING_KEY` | unset | HMAC key for signed agent tokens (`mcp-qos token`) |
| `MCPQOS_ALLOWED_ORIGINS` | unset | Extra browser origins allowed on `/mcp` |
| `MCPQOS_STDIO_ALLOWLIST` | unset | Programs a stdio upstream may run |
| `MCPQOS_UPSTREAM_ALLOW_PRIVATE` | `0` | `1` allows upstreams on private networks |
| `MCPQOS_UPSTREAM_ALLOW_HOSTS` | unset | Hosts exempt from the upstream address check |
| `MCPQOS_UPSTREAM_DNS_RECHECK` | `1` | Re-check upstream DNS before each HTTP call |
| `MCPQOS_MAX_RESPONSE_BYTES` | `10485760` | Largest upstream reply accepted (`0` = no limit) |
| `TRUST_ENABLED` | `0` | `1` scans tools and scores calls |
| `TRUST_MODE` | `monitor` | `monitor`, `guard` or `strict` |

### State and observability

| Variable | Default | Meaning |
|---|---|---|
| `MCPQOS_STATE_DIR` | `~/.mcpqos` | Controller probe state |
| `MCPQOS_GATEWAY_STATE` | `~/.mcpqos/gateway.json` | Registered upstreams |
| `MCPQOS_ASSIGNMENTS_PATH` | `~/.mcpqos/assignments.json` | Agent and tool tier assignments |
| `MCPQOS_SESSIONS_PATH` | `~/.mcpqos/sessions.json` | Agents seen |
| `MCPQOS_PERSIST` | `0` | `1` records calls to the SQLite history store |
| `MCPQOS_HISTORY_DB` | `~/.mcpqos/history.db` | Path of the history database |
| `MCPQOS_RETENTION_HOURS` | `168` | How long history is kept, in hours (minimum 1) |
| `MCPQOS_OTLP_ENDPOINT` | unset | OTLP/HTTP endpoint for span export |
| `MCPQOS_OTLP_HEADERS` | unset | Extra headers for the OTLP exporter |
| `MCPQOS_OTLP_SERVICE` | `mcp-qos-gateway` | Service name on exported spans |

The persistence and OTLP settings can also be changed at runtime under **Settings** in the console.
