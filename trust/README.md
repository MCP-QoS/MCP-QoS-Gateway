# trust/ — Trust & safety layer

The same payload-semantic vantage point the QoS data plane uses to *schedule* MCP tool
calls is exactly what a security layer needs to *judge* them. This package rides on the
proxy to score MCP servers and calls, and can enforce policy inline. It is **additive and
opt-in**: with `TRUST_ENABLED=0` (the default) the proxy and every experiment behave
byte-for-byte as before, so none of the paper's measured results are affected.

Modules:

- `poison.py` — static scan of a tool's advertised `name` / `description` / `inputSchema`
  for prompt-injection and tool-poisoning: "ignore previous instructions", host-imitating
  `<system>`/`<IMPORTANT>` tags, hidden zero-width / bidi-override unicode, and
  exfiltration hints (SSH keys, `.env`, credentials, external URLs). Returns evidence-
  carrying `Finding`s — never a bare verdict.
- `risk.py` — per-call runtime risk scoring for a concrete `tools/call`: destructive ops,
  secrets in arguments, path traversal, SQL mutation flowing through a read-declared tool,
  external exfil URLs. A transparent 0–100 heuristic mapped to LOW/MEDIUM/HIGH/CRITICAL,
  always with a reasons list.
- `registry.py` — tool-definition **pinning** ("rug pull" detection): SHA-256 the
  trust-relevant fields of each tool on first sight, flag any later silent change. Pins
  persist to `TRUST_PIN_PATH` (default `results/trust/trust_pins.json`).
- `scorecard.py` — aggregate findings into an **A–F grade** for a whole server (SSL-Labs
  style), adding server-level checks: transport hygiene (plaintext remote http://) and
  annotation honesty (a `delete_*` tool declaring `readOnlyHint: true`).
- `policy.py` — map a risk label to an enforcement action (allow / review / block) under a
  posture: `monitor` (never blocks — safe default), `guard` (block CRITICAL, review HIGH),
  `strict` (block HIGH+, review MEDIUM). Set via `TRUST_MODE`.
- `scanner.py` — connect to an MCP server (http / stdio / saved-JSON file), complete the
  handshake, pull `tools/list`, and produce a `Scorecard`. The engine behind `mcpqos scan`.
- `gate.py` — the proxy's single entry point: `inspect_tools_list` (on `tools/list`) and
  `inspect_call` (on `tools/call`).

## How agents connect

The proxy now speaks the real MCP handshake (`initialize` / `tools/list` / notifications /
`ping`), so a live client can point at it directly and get QoS **and** trust for free:

```bash
TRUST_ENABLED=1 TRUST_MODE=guard mcpqos serve      # endpoint: http://127.0.0.1:8010/mcp
claude mcp add --transport http guarded http://127.0.0.1:8010/mcp
```

## Scanning a server

```bash
mcpqos scan http://127.0.0.1:8010/mcp                     # a live HTTP MCP endpoint
mcpqos scan --stdio "npx -y @modelcontextprotocol/server-filesystem /tmp"
mcpqos scan examples/poisoned_tools.json --fail-under B   # offline audit + CI gate
```

## Honest scope

These are transparent heuristics, not a proof of safety: the poison scanner is pattern-
based (it will miss novel obfuscations and can false-positive on benign text that discusses
security), and the risk scorer reasons about arguments, not runtime effects. The value is a
consistent, evidence-carrying, always-inspectable signal at the one place every call passes
through. Tests: `tests/test_trust.py`.
