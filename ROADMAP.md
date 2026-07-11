# Roadmap

MCP-QoS is a research artifact that is being grown into a usable open-source runtime. Status is
tracked against the validation gates (G0–G7) and the productization milestones below.

## Research gates

| Gate | What it checks | Status |
|---|---|:--:|
| G0 | Stateless round-trip + trace written | ✅ PASS |
| G1 | Reproduce the latency cliff | ✅ (real cliff shown) |
| G2 | Proxy overhead < 5 ms p99 | ✅ (0.35 ms) |
| G3 | Queueing-model error ≤ 20% | ✅ (MAPE 2.7%) |
| G4 | Controller ≥ best static in ≥1 regime | ✅ PASS |
| G5 | Simulator error ≤ 20% | ✅ (MAPE 5.5%) |
| G6 | Holds SLO under a capacity shift where static fails | ✅ PASS |
| G7 | Statistics (5 reps) + paper write-up | 🟡 in progress |

## Productization milestones

### v1.0 — "usable runtime"
- [ ] `mcpqos` console CLI: `mcpqos doctor` (env check), `mcpqos serve` (proxy+controller),
      `mcpqos benchmark` (one-command evaluation).
- [ ] PyPI package (`pip install mcp-qos`).
- [ ] Docker image + `docker compose up` (proxy + reference server + controller).
- [ ] GitHub Actions: build, tests, lint, paper-compile, docs.
- [ ] `docs/` site on GitHub Pages (mkdocs-material).
- [ ] Tagged release `v1.0.0` with a paper-artifact asset and a Zenodo DOI.

### Beyond v1.0
- [ ] A second **backend family sweep** (intermediate mismatch severities; more backend types).
- [ ] A **live agent-framework** workload (beyond the reproducible closed-loop generator).
- [ ] **Finer capacity identification** (local refinement past the coarse ÷4 descent grid).
- [ ] **Multi-proxy / multi-node** deployment with shared admission state.
- [ ] **Multi-class** queueing model to co-optimize weights *and* caps.
- [ ] Head-to-head against deployed adaptive limiters (e.g. HiveMind).

## Non-goals (for now)
- Being a general L7 service mesh — MCP-QoS is payload-semantic and MCP-specific by design.
- Replacing model-serving schedulers — MCP-QoS governs the *tool* half of the agent loop.
