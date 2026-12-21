# Examples

Runnable scenarios that exercise MCP-QoS end to end. Each maps to a `make` target and a driver
in [`scripts/`](../scripts). Bring up a venv first: `make venv`.

| Scenario | What it shows | Run |
|---|---|---|
| **basic** | Stateless round-trip through the proxy (Gate G0) | `make smoke` |
| **postgres** | Contention on a real PostgreSQL pool; controller vs static caps | `make pg-local && make e7` |
| **filesystem + postgres (real MCP)** | In front of the *unmodified* official MCP servers | `make e11` |
| **http (rate limit)** | Blind capacity ID on a rate-limited API backend | `make e15` |
| **adaptive shift** | Capacity cut mid-run; controller re-identifies and recovers | `make e9` |
| **burst** | A background flood; interactive is protected | `bash scripts/run_e14.sh` |
| **custom_classifier** | Add a tool→backend mapping (edit `dataplane/classifier.py`) | see docs |

Watch any of these live in the **Research Lab**:

```bash
make lab-build && make lab      # http://127.0.0.1:8100 → Workflow Studio / Digital Twin
```

> These examples reuse the experiment harnesses so every scenario is reproducible and records
> results under `results/`. Dedicated minimal snippets (one file per scenario) are planned — see
> [10 — Roadmap](../docs/10-roadmap.md).
