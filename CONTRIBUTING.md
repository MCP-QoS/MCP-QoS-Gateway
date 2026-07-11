# Contributing to MCP-QoS

Thanks for your interest in MCP-QoS — an SLO framework and QoS placement controller for
multi-agent MCP tool serving. Contributions of every kind are welcome: bug reports,
experiments on new backends, controller improvements, documentation, and lab-UI work.

## Getting started

```bash
git clone https://github.com/MCP-QoS/MCPQoS-A-SLO-Framework-for-Multi-Agent-MCP-Infrastructures.git
cd MCPQoS-A-SLO-Framework-for-Multi-Agent-MCP-Infrastructures
make venv            # Python 3.11+ venv with all dependencies
make smoke           # Gate G0: end-to-end round trip — your environment works
```

For measured experiments you need a local PostgreSQL (no Docker required):

```bash
make pg-local        # throwaway cluster on :5433
make e7              # headline experiment: controller vs static caps
```

The React Research Lab lives in `lab/web` (`make lab-build && make lab`, then open
http://127.0.0.1:8100).

## Repository map

| Area | Path | Notes |
|---|---|---|
| Data plane (proxy, WFQ, admission) | `dataplane/` | payload-semantic classification |
| Control plane (estimator, probe, optimizer) | `control/` | the QPC controller |
| Experiments & gates | `experiments/`, `scripts/` | E1–E14; each maps to a research question |
| Analysis pipeline | `analysis/` | every figure/table regenerates from saved data |
| Digital twin | `simulator/` | calibrated SimPy model |
| Research Lab UI | `lab/` | FastAPI + React/Vite |
| Handbook | `handbook/` | the ~70pp research handbook (Markdown + built PDF) |
| Docs | `docs/` | architecture, theory, roadmap, glossary |

## Ground rules

1. **Never fabricate data.** Every number in a figure, table, or README must come from a
   real run. The analysis pipeline (`make figures`, `make stats`) regenerates everything
   from `results/`; if you change behaviour, re-run the experiment — don't edit outputs.
2. **Warm-up is excluded** in every measured window (see `docs/07-experiments-and-gates.md`).
   Don't regress this: including warm-up charges the controller's one-time probing
   transient against steady state.
3. **Don't overclaim.** The honest scope of results is part of the artifact. If your change
   improves one regime and not another, say so.
4. **Verify before you PR:**
   - Python: `make smoke` must pass; run the affected experiment gate (`make e6|e7|e9|e13`).
   - Frontend: `cd lab/web && npx tsc --noEmit && npm run build`.
5. **Style**: match the surrounding code. Python is std-lib-first, type-annotated,
   comment-dense where the reasoning is non-obvious. Keep functions honest about their
   limitations in docstrings (see `control/optimizer.py` for the house style).

## Pull requests

- One logical change per PR, with the motivating problem in the description.
- If the change affects measured behaviour, include the before/after gate output in the PR.
- New experiments should follow the existing pattern: a harness in `experiments/`, a
  driver in `scripts/`, results in `results/`, and a figure generator in `analysis/figures.py`.

## Reporting issues

Open a GitHub issue with: what you ran, what you expected, what happened, OS/Python
version, and the relevant log tail (`/tmp/mcpqos_*.log` for stack components).

## Code of conduct

This project follows the [Contributor Covenant](CODE_OF_CONDUCT.md). Be kind; assume good
faith; argue about queues, not people.

## License

By contributing, you agree that your contributions are licensed under the [MIT License](LICENSE).
