# MCP-QoS v0.0.1 — research preview

A gateway for Model Context Protocol (MCP) tool calls. It sits between agents and unmodified MCP
servers, orders waiting calls by priority tier, and limits how many calls each backend runs at
once. The limit can be set by hand or found online by probing.

This is a research artifact for local and testbed use, not a production service.

## What is included

- **Gateway** (`dataplane/`): classifies each `tools/call` by tier, start-time fair queueing per
  backend, and an admission cap per backend.
- **Controllers** (`control/`): the original capacity probe (QPC), a gradient limiter for
  comparison, and the guarded probe (`control/guarded_probe.py`, experimental, run by the
  E21 harness).
- **Experiments E1 to E21** (`experiments/`) with their raw results and SHA-256 checksums
  (`results/`), including 54 recorded Qwen3 8B agent sessions and a comparison with Netflix's
  published `concurrency-limits` library (E20).
- **CLI**: `mcpqos doctor`, `serve`, `scan`, `benchmark`, `lab`.
- **Docker**: `cp .env.example .env`, then `docker compose up`.

## Main results, with their limits

- With a pool of eight and five scripted runs, every protecting policy met the interactive target
  in steady state; a correct fixed cap needs no search.
- On recorded Qwen3 8B traffic at 160 agents, the guarded probe raised the share of timely light
  calls by 49 ± 20 points over no protection (E21), and by 33 ± 15 points over Netflix's limiter
  in five-minute runs (E20). It costs about 7% of heavy-call throughput at 160 agents and about
  two points at 80 agents.
- A fixed cap of eight beat the guarded probe by 11 ± 8 points (E21). If a safe cap is known, set it.
- All measurements come from one laptop and one model. The guarded probe was tuned on the same
  recorded sessions it was tested on.

## Security

The management API (`/control/*`) answers only local requests unless `MCPQOS_ADMIN_TOKEN` is set,
and refuses requests sent by web pages from other sites. Starting stdio upstreams requires
`MCPQOS_STDIO_ALLOWLIST`. Agents on `/mcp` are not authenticated and choose their own tier.
See `SECURITY.md`.

## Not yet done

- `mcpqos serve` starts the original probe; the guarded probe is not selectable there yet.
- Admission state is single-process; there is no multi-node coordination.
- Not published on PyPI.
