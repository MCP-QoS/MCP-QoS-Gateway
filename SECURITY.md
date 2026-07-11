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

- The default dev stack uses a **local, throwaway PostgreSQL password** (`mcpqos`) for the
  local container only. **Do not reuse it** or expose that database publicly.
- The proxy's `/control/*` and the lab's `/api/*` endpoints are **unauthenticated by design**
  for local research use. Do not expose them on an untrusted network without adding auth.
- The `X-Agent-Tier` header is **trusted** by the classifier. In a multi-tenant deployment it
  must be stamped by an authenticating ingress, not by client code (see the paper's threat
  model). The optional per-tier token bucket bounds tier fair-use.
- No secrets, API keys, or credentials are stored in this repository.
