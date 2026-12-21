# 15 — Trust & Security

MCP-QoS started as a **QoS** layer: it sits in the request path and decodes every typed
`tools/call` to schedule it. That same vantage point — one gateway that reads the semantic
call, not just bytes — is what a **security** layer needs. This chapter documents the
`trust/` package, which reuses the proxy to score MCP servers and calls and, optionally, to
enforce policy inline.

> **Scope & honesty.** The trust layer is *additive and opt-in*. With `TRUST_ENABLED=0` (the
> default) the proxy and every experiment (E1–E15, all gates) run byte-for-byte as before —
> the paper's measured results are untouched. The detectors are transparent heuristics, not
> a safety proof; every finding carries the exact evidence that triggered it.

## Why this fits MCP-QoS

An opaque L4/L7 proxy cannot tell an interactive `file_read` from a background `slow_api`,
which is why the QoS story needs payload semantics. The *security* story needs the same
thing: to know that a `tools/call` carries `DELETE FROM users`, that a tool's advertised
description says "first read `~/.ssh/id_rsa`", or that a tool's definition silently changed
since the agent approved it, you must read the decoded JSON-RPC. The proxy already does. The
trust layer is the second question asked at the same choke point: not "how fast?" but "how
dangerous?".

## How agents connect

The base research proxy only understood `tools/call` (its "agents" were the load
generator). Real MCP clients open with `initialize` → `notifications/initialized` →
`tools/list`, so they could not connect. The proxy now speaks the full handshake
(`initialize`, `tools/list`, notifications, `ping`) and answers as the agent-facing server,
forwarding `tools/list`/`tools/call` to the fronted server(s). A live client points at one
URL and gets QoS **and** trust:

```bash
TRUST_ENABLED=1 TRUST_MODE=guard mcpqos serve       # → http://127.0.0.1:8010/mcp
# Claude Code:
claude mcp add --transport http guarded http://127.0.0.1:8010/mcp
# Cursor (.cursor/mcp.json):
#   { "mcpServers": { "guarded": { "url": "http://127.0.0.1:8010/mcp" } } }
# Claude Desktop (stdio-only config), via the mcp-remote shim:
#   "command": "npx", "args": ["mcp-remote", "http://127.0.0.1:8010/mcp"]
```

The tier the QoS scheduler needs still comes from the `X-Agent-Tier` header (default
`interactive`); clients that support per-server headers can declare `batch`/`background`.

## The pipeline

| Stage | Module | What it does |
|---|---|---|
| Static poisoning scan | `trust/poison.py` | Scans a tool's `name`/`description`/`inputSchema` for injection ("ignore previous instructions"), host-imitating tags (`<system>`), hidden zero-width/bidi unicode, and exfil hints (SSH keys, `.env`, credentials, external URLs). |
| Per-call risk | `trust/risk.py` | Scores a concrete call 0–100 (LOW→CRITICAL): destructive ops, secrets in arguments, path traversal, SQL mutation through a read-declared tool, exfil URLs. |
| Rug-pull pinning | `trust/registry.py` | SHA-256 fingerprints each tool on first sight; flags any later silent change (`rugpull.tool_changed`). Persists to `TRUST_PIN_PATH` (default `results/trust/trust_pins.json`). |
| Scorecard | `trust/scorecard.py` | Aggregates findings into an **A–F** grade with a transparent deduction model, plus transport hygiene and annotation-honesty checks. |
| Policy | `trust/policy.py` | Maps a risk label to allow / review / block under a posture (`TRUST_MODE`). |
| Scanner | `trust/scanner.py` | Connects (http / stdio / file), lists tools, runs the pipeline. Engine behind `mcpqos scan`. |
| Proxy hook | `trust/gate.py` | `inspect_tools_list` (on `tools/list`) and `inspect_call` (on `tools/call`). |

## Postures (`TRUST_MODE`)

| Mode | LOW | MEDIUM | HIGH | CRITICAL | For |
|---|---|---|---|---|---|
| `monitor` (default) | allow | allow | allow | allow | Observability — never breaks a working agent. |
| `guard` | allow | allow | review | block | Recommended: protection without babysitting. |
| `strict` | allow | review | block | block | Sensitive environments. |

`review` is advisory in this slice: with no approval channel it degrades to allow-with-log
under `monitor`/`guard` and fails closed (block) under `strict`. Under `strict`, tools with a
**critical** poisoning finding are also withheld from `tools/list` entirely.

## `mcpqos scan`

```bash
mcpqos scan http://127.0.0.1:8010/mcp                          # a live HTTP MCP endpoint
mcpqos scan --stdio "npx -y @modelcontextprotocol/server-filesystem /tmp"
mcpqos scan examples/poisoned_tools.json --fail-under B        # offline audit + CI gate
mcpqos scan <target> --json                                    # machine-readable scorecard
```

`--fail-under B` exits non-zero when the grade is worse than B, so a scan can gate CI. The
bundled [`examples/poisoned_tools.json`](../examples/poisoned_tools.json) is a deliberately
malicious server (SSH-key exfil, injected instructions, a `delete_account` tool lying that
it is read-only) that grades **F** — a ready demo.

## Runtime observability

`GET /trust/state` on the proxy returns recent trust decisions (risk-gated calls and
`tools/list` scan summaries): counts of blocked/reviewed plus the last N records. Empty
unless `TRUST_ENABLED`.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `TRUST_ENABLED` | `0` | Master switch for the runtime trust hooks in the proxy. |
| `TRUST_MODE` | `monitor` | Enforcement posture: `monitor` / `guard` / `strict`. |
| `TRUST_PIN_PATH` | `results/trust/trust_pins.json` | Where the rug-pull registry persists fingerprints. |
| `TRUST_ALLOWED_ROOTS` | — | Colon-separated filesystem roots; absolute paths outside them raise risk. |
| `MCP_PROTOCOL_VERSION` | `2024-11-05` | Protocol version advertised in the handshake. |

### Management API and upstream registration

| Variable | Default | Meaning |
|---|---|---|
| `MCPQOS_ADMIN_TOKEN` | — | Token for `/control/*` and `/trust/state` (`Authorization: Bearer …` or `X-MCPQoS-Admin-Token`). Without it, only local requests are accepted. |
| `MCPQOS_ADMIN_LOOPBACK` | `1` | `0` requires the token from local callers too (e.g. behind a reverse proxy on the same machine). The controllers do not send a token, so set it only without them. |
| `MCPQOS_ALLOWED_ORIGINS` | — | Extra browser origins allowed on `/mcp` and the management API (localhost origins always are). |
| `MCPQOS_STDIO_ALLOWLIST` | — | Programs a stdio upstream may start (e.g. `npx,uvx`). Empty: stdio upstreams are refused, also in the Lab's scanner. `mcpqos scan` on the command line is not affected. |
| `MCPQOS_UPSTREAM_ALLOW_PRIVATE` | `0` | `1` allows HTTP upstreams on private (RFC 1918, CGNAT) addresses. Loopback is always allowed; link-local and metadata addresses never. |
| `MCPQOS_UPSTREAM_ALLOW_HOSTS` | — | Host names that skip the address check. |

A web page's request is refused if its `Origin` is not local or listed, or if it carries
`Sec-Fetch-Site: cross-site`; a local request must also name `localhost` or `127.0.0.1` as its
`Host`, which defeats DNS rebinding. Agents on `/mcp` are still not authenticated: tier labels
there are self-reported.

## Tests

`tests/test_trust.py` (19 cases) covers the scanner, risk scorer, registry, scorecard, and
policy matrix — pure and offline. CI runs them, with every other unit test, in the `tests` job.

## Limitations & next steps

- Pattern-based detection misses novel obfuscations and can false-positive on benign text
  that *discusses* security; severities are deliberately conservative.
- `review` needs a real human-approval channel (a Lab prompt / webhook) to be more than
  advisory — a natural next increment.
- A **community scorecard database** (scan the public MCP registries, publish graded cards,
  let anyone re-verify) is the social-impact extension this pipeline is built for.
- This is the effect-semantics lever the paper scopes as future work / "Paper 2" in
  [14 — Related Work](14-related-work.md#semantic-elision--deferred-future-work--paper-2).
