# Security Policy

MCP-QoS is a research artifact intended for local and testbed use. Still, we take security
reports seriously.

## Supported versions

| Version | Supported |
|---|:--:|
| `main` | ✅ |
| tagged releases | ✅ (latest) |

## Reporting a vulnerability

Please **do not** open a public issue for security-sensitive reports. Instead, use GitHub's
private vulnerability reporting (the **Security → Report a vulnerability** tab on the repository)
or contact the maintainer through the repository's profile. Include:

- a description and impact,
- steps to reproduce,
- affected component (data plane / control plane / lab / experiments),
- and any relevant logs.

We aim to acknowledge reports within a few days.

## Scope and hardening notes

- **Management API.** The gateway's `/control/*` and `/trust/state` answer only requests from
  this machine, unless `MCPQOS_ADMIN_TOKEN` is set, in which case other hosts must send
  `Authorization: Bearer <token>`. Requests sent by web pages from other sites (cross-site
  requests and DNS rebinding) are refused in both cases. The Research Lab answers only local
  requests and has no remote mode. Details: `dataplane/admin_guard.py` and docs/15.
- **Starting programs.** Registering a stdio upstream starts a program. It is refused unless
  the program is listed in `MCPQOS_STDIO_ALLOWLIST`; an allowed `npx` or `uvx` can still run
  any package an administrator names.
- **Upstream addresses.** HTTP upstreams on link-local or metadata addresses are always
  refused, and private addresses unless `MCPQOS_UPSTREAM_ALLOW_PRIVATE=1`.
- **Docker.** Compose publishes every port on 127.0.0.1 only, takes the database password from
  `.env` (template `.env.example`), and the image runs as an unprivileged user. `make pg-local`
  still uses the throwaway password `mcpqos` on 127.0.0.1 for experiments; do not reuse it.
- **Not yet covered.** TLS, rate limits on the management API, and authentication of agents on
  `/mcp` are not provided; put an authenticating reverse proxy in front before serving agents
  on an untrusted network.
- The `X-Agent-Tier` header is **trusted** by the classifier. In a multi-tenant deployment it
  must be stamped by an authenticating ingress, not by client code (see the paper's threat
  model). The optional per-tier token bucket bounds tier fair-use.
- No secrets, API keys, or credentials are stored in this repository.
