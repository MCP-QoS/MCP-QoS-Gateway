# HTTP API

The gateway listens on port 8010 by default. It serves three groups of routes:

| Path | For | Auth |
|---|---|---|
| `POST /mcp` | MCP clients and agents | Open, or a bearer token if `MCPQOS_MCP_TOKEN` is set |
| `GET /healthz` | Health checks | Open |
| `/control/*`, `/trust/state`, `/ui/` | The console, `mcp-qos status`, the controller, your scripts | Management rules below |

The full schema of every route is at `/docs` (OpenAPI) on a running gateway.

## Authentication

### MCP endpoint

With `MCPQOS_MCP_TOKEN` set, `POST /mcp` needs `Authorization: Bearer <token>` or `X-MCPQoS-Token: <token>`.

Agents can also prove who they are. With `MCPQOS_AGENT_TOKENS` or `MCPQOS_AGENT_SIGNING_KEY` set, or with agents registered under **Agents & Tiers** in the console, send `X-Agent-Token: <token>`. A request that claims a registered agent name (`X-Agent-Name` or `clientInfo.name`) without a valid token is refused with 401.

### Management routes

A management request is allowed when either:

- it comes from this machine (loopback client and a local `Host` header), unless `MCPQOS_ADMIN_LOOPBACK=0`; or
- it carries the admin token, `Authorization: Bearer <token>` or `X-MCPQoS-Admin-Token: <token>`, matching `MCPQOS_ADMIN_TOKEN`.

Browser requests from another site are always refused. Without `MCPQOS_ADMIN_TOKEN`, requests from other machines get 403. `--admin-port` moves all management routes to a separate loopback-only port.

## MCP request headers

| Header | Meaning |
|---|---|
| `X-Agent-Tier` | `interactive`, `batch` or `background`. Missing or unknown values count as `interactive`. A tier assigned in the console overrides it. |
| `X-Agent-Name` | Agent name shown in the console and used for tier assignments |
| `X-Agent-Token` | Agent identity token (see above) |

## Management routes

### State and telemetry

| Method and path | Returns or does |
|---|---|
| `GET /control/state?window_s=5` | Current config plus per-tier and per-backend aggregates over the last `window_s` seconds. The controller polls this. |
| `POST /control/config` | Sets any of `qos_enabled`, `weights`, `caps`; each applies immediately |
| `GET /control/calls?limit=&since=&agent=&tier=&backend=` | Recent tool calls, newest first, with queue and execution time |
| `GET /control/events?limit=100` | Gateway events: upstream changes, assignment changes, config changes |
| `GET /control/metrics/history?since_hours=24&bucket_s=60` | Bucketed history from the SQLite store (when `MCPQOS_PERSIST=1`) |
| `GET /control/diagnostics` | Version, security posture and capability support |
| `GET /trust/state` | Trust scanner state and recent risk scores |

### Upstream servers

| Method and path | Returns or does |
|---|---|
| `GET /control/upstreams` | Registered upstream MCP servers |
| `POST /control/upstreams` | Registers an upstream (HTTP URL, or stdio command allowed by `MCPQOS_STDIO_ALLOWLIST`) |
| `GET /control/upstreams/{id}` | One upstream with its tools and stats |
| `POST /control/upstreams/{id}/auth` | Sets the credentials the gateway sends upstream (bearer, custom header). Secrets are never returned. |
| `POST /control/upstreams/{id}/test` | Tests the connection |
| `POST /control/upstreams/{id}/oauth/start` | Starts an OAuth 2.0 (PKCE) authorisation; finishes at `/ui/oauth/callback` and `POST /control/oauth/exchange` |
| `POST /control/upstreams/disconnect` | Removes an upstream |
| `POST /control/rescan` | Re-reads `tools/list` from every upstream |

### Agents and tiers

| Method and path | Returns or does |
|---|---|
| `GET /control/sessions` | Agents seen by the gateway |
| `GET /control/assignments` | Tier assignments for agents and tools |
| `POST /control/assignments` | Sets or clears an assignment |
| `POST /control/assignments/config` | Assignment settings |
| `GET /control/agents` | Registered (verified) agents |
| `POST /control/agents` | Registers an agent |
| `DELETE /control/agents/{id}` | Removes an agent |
| `POST /control/agents/config` | Agent identity settings |
| `POST /control/agents/{id}/tokens` | Mints a token for an agent (shown once) |
| `POST /control/agents/{id}/tokens/{token_id}/revoke` | Revokes a token |
| `GET /control/clients/onboarding` | Setup snippets for MCP clients, used by **Connect Clients** |

### Tools and policies

| Method and path | Returns or does |
|---|---|
| `GET /control/tools` | Every tool across upstreams, with schema and policy |
| `POST /control/tools/test` | Calls a tool through the gateway with given arguments |
| `GET /control/policies` | Backend policies per upstream and per tool |
| `PUT` / `DELETE /control/policies/upstream/{name}` | Sets or clears an upstream's gate, cap and default tier |
| `PUT` / `DELETE /control/policies/tool/{name}` | Sets or clears a tool's policy |

### Alerts and observability

| Method and path | Returns or does |
|---|---|
| `GET /control/alerts` | Firing alerts, rules and incident history |
| `PUT /control/alerts/rules` | Replaces the alert thresholds |
| `POST /control/alerts/{id}/ack` | Acknowledges an alert |
| `GET` / `POST /control/observability` | Reads or changes OTLP export and history retention |

## Examples

```bash
curl -s http://127.0.0.1:8010/healthz
curl -s "http://127.0.0.1:8010/control/state?window_s=2"
curl -s -X POST http://127.0.0.1:8010/control/config \
  -H 'Content-Type: application/json' -d '{"qos_enabled": true, "caps": {"postgres": 8}}'

# From another machine
curl -s -H "Authorization: Bearer $MCPQOS_ADMIN_TOKEN" http://gateway.example:8010/control/state
```
