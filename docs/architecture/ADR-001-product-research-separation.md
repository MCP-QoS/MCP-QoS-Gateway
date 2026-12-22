# ADR-001: Separate the gateway product from the research environment

- Status: **Accepted** for Stages 1–5 (maintainer approval 2026-12-21).
  Implementation notes are at the end of this record.
- Date: 2026-12-21
- Inputs: [REPOSITORY_AUDIT.md](REPOSITORY_AUDIT.md), [FEATURE_CLASSIFICATION.md](FEATURE_CLASSIFICATION.md)

## Context

One flat repository serves two audiences. A developer who wants a QoS gateway in front of
their MCP servers gets the whole research stack: `pip install` pulls numpy, scipy, matplotlib
and simpy; the wheel installs generic top-level modules (`cli`, `analysis`, `control`,
`trust`, …) into site-packages; `mcpqos serve` forwards to a demo server; and the only web
interface is the Research Lab, which mixes live operations with experiments, synthetic data
and publication figures.

The research code depends on the current module names. Twelve shell drivers start
`uvicorn dataplane.proxy:app` and `python -m control.qpc_controller`, and 49 experiment
modules plus 22 test modules import `dataplane`, `control`, `trust`, `simulator`,
`load_generator` and `analysis` by those names. Frozen protocols (E16, Studies A–C) record
commit hashes of this code.

## Decision

### What is product, research, optional

| Layer | Contents | Installed by |
|---|---|---|
| Product runtime | `dataplane`, `trust`, QPC path of `control` (`qpc_controller`, `estimator`, `optimizer`), `cli`, stdio bridge | `pip install mcp-qos` |
| Optional | `asyncpg` (PostgreSQL demo tools), reference demo server | `mcp-qos[postgres]`, `serve --demo` |
| Research | `simulator`, `analysis`, `load_generator`, `experiments`, `control/{qnetwork_model,guarded_probe,probe_variants,qpc_variants}`, `backends/api_stub`, `lab/`, `results/` | Source checkout + `pip install -e ".[research]"` |
| Private | `paper/` (git-ignored), manuscript drafts | Never packaged or committed |

### Namespace

All shipped code moves under one import package, `mcpqos`:

```text
mcpqos/
  __init__.py        __version__ (single source of the version)
  cli/               product CLI (mcp-qos) + legacy entry (mcpqos)
  dataplane/         gateway, scheduler, admission, upstreams, assignments, admin guard
  control/           qpc_controller, estimator, optimizer (supported controller only)
  trust/             scanning, risk, pinning, policy
  servers/           reference demo server, stdio bridge
```

The research packages stay where they are (`simulator/`, `analysis/`, `experiments/`,
`load_generator/`, `lab/`, research parts of `control/`). They are not moved, so their paths,
experiment IDs and result references do not change.

### Legacy imports (compatibility layer)

The old top-level names `dataplane`, `trust`, `control` and `cli` remain in the repository as
thin alias packages. Each one maps its submodules to the new location
(`dataplane.proxy` → `mcpqos.dataplane.proxy`) through a small meta-path finder, so:

- `uvicorn dataplane.proxy:app`, `python -m control.qpc_controller` and every
  `from dataplane.scheduler import …` in experiments, scripts and tests keep working unchanged;
- module objects are shared, not copied (one `scheduler` state, one `app`);
- research-only modules that stay in `control/` (e.g. `control.guarded_probe`) are still found
  in place.

The alias packages are **not** included in the wheel. They are removed only after every
caller has moved, in a later, separately approved change.

### CLI compatibility

- New primary command `mcp-qos`; `mcpqos` stays as an alias of the same entry point.
- All existing subcommands and flags keep their meaning.
- New: `serve --port`, `serve --upstream URL [--upstream-name NAME]`, `serve --demo`, `status`,
  `config`.
- **Behaviour change (needs approval):** `serve` stops starting the demo server unless
  `--demo` is given or no upstream is configured. Until approved, the current behaviour stays
  and `--demo` is accepted as a no-op.

### Dependency isolation

```toml
dependencies = ["fastapi>=0.111", "uvicorn[standard]>=0.30", "httpx>=0.27"]
[project.optional-dependencies]
postgres = ["asyncpg>=0.29"]
research = ["numpy>=1.26", "scipy>=1.11", "matplotlib>=3.8", "simpy>=4.1", "asyncpg>=0.29"]
lab      = ["mcp-qos[research]"]        # plus Node.js for the front end
dev      = ["ruff>=0.5", "pytest>=8.0", "pytest-asyncio", "build"]
```

`requirements.txt` stays the pinned research environment, so experiment reproduction is
unchanged.

### How experiments stay executable

- No experiment, script, result or ID is renamed or moved.
- The alias packages keep every old module path working.
- The controller algorithm is moved byte-for-byte except its import lines
  (`from control import optimizer` → `from mcpqos.control import optimizer`). A test asserts the
  moved files differ from their originals only in import lines.
- The full test suite (527 tests at baseline) and an import smoke of every experiment module run
  after each stage; `results/SHA256SUMS` is re-checked to prove raw data is untouched.

### UI separation

A product console is built from the existing components with its own route table (Dashboard,
Connected Servers, Agents & Tiers, Admission Control, Server Trust, Metrics, Settings,
Diagnostics) and served by the gateway at `/ui`, reading only `/control/*` and `/healthz`
through the existing admin guard. The Research Lab keeps all 14 pages and its own server.
Research APIs live only in `lab/server.py`, which the product never imports or starts, so they
cannot be reached by typing a URL into the product console.

## Staged plan

| Stage | Scope | Risk | Needs approval |
|---|---|---|---|
| 1 | Version single source; dependency split; `mcp-qos` alias; `serve --port/--upstream`; `status`/`config`; Lab fixes (figure paths, footer version from the API, "synthetic"/"illustrative" labels, constant 42.8 % removed) | Low | No |
| 2 | Move product packages under `mcpqos/` with `git mv`; alias packages; wheel ships `mcpqos` only | Medium: touches import lines of `control/qpc_controller.py` and the gateway | **Yes** |
| 3 | Security: per-agent tokens for identity (S1), optional `/mcp` token (S2), separate management listener, response-size cap and DNS re-check (S5) | Medium: changes defaults when enabled | Yes, for defaults |
| 4 | Product console at `/ui`; Compare page fixed or removed | Medium | Yes, for removing Compare |
| 5 | Docs restructure, README rewrite, `server.json`, release workflow with tests + registry job | Low | No (nothing is published) |

## Consequences

- Users get a three-dependency install and a namespaced package; research users run
  `pip install -e ".[research]"` and everything works as before.
- The alias layer is extra code to maintain until callers migrate.
- The commit history of moved files is kept by `git mv` (`git log --follow`).

## Open questions for the maintainer

1. Approve Stage 2, which edits import lines (only) of `control/qpc_controller.py`,
   `estimator.py`, `optimizer.py` and the gateway modules?
2. Approve the `serve` default change (no demo server unless `--demo`)?
3. Compare page: remove it, or keep it with an "illustrative, not measured" banner? It currently
   shows an "RL Controller" that does not exist.

## Implementation notes (Stages 1–5, 2026-12-21)

- Package names kept their old leaf names under the namespace (`mcpqos.mcp_servers`, not
  `mcpqos.servers`), so every alias is a plain prefix mapping.
- `control/qnetwork_model.py` moved with the controller: `control/optimizer.py` imports it, so it
  is on the gateway's path (the Phase 0 classification said otherwise and was corrected).
- Moved with `git mv`: 11 `dataplane`, 9 `trust`, 2 `cli`, 2 `mcp_servers` files and 4 `control`
  modules. `tests/test_product_packaging.py` checks that the controller, estimator, optimizer,
  queueing model, scheduler, classifier, admin guard, assignments and token bucket differ from
  commit `82b9cc7` only in import lines.
- `serve` default updated: `mcp-qos serve` now starts only the gateway (+ QPC controller unless
  `--no-controller`). Passing `--demo` starts the bundled reference demo server (`:8001`).
- `lab/server.py` and `lab/web` boundaries: separated product-facing routes (`product_router` /
  `product_app`) from research-only routes (`research_router` / `/paper/figures`, gated by
  `MCPQOS_LAB_RESEARCH`), preserving all `lab/` paths and workflows.
- One test expectation changed: `tests/test_probe_variants.py` checked the controller class's
  module name, which is now `mcpqos.control.qpc_controller`.
- **Stage 3 (security hardening, opt-in):** added `mcpqos/dataplane/security.py` and wired S1
  (`MCPQOS_AGENT_TOKENS`, `MCPQOS_AGENT_SIGNING_KEY`, `mcp-qos token`), S2 (`MCPQOS_MCP_TOKEN`), S5
  (DNS re-check before HTTP upstream RPCs and `MCPQOS_MAX_RESPONSE_BYTES` on HTTP/stdio replies), and
  optional `--admin-port` / `MCPQOS_ADMIN_PORT` split loopback listener (`admin_app` inside the
  gateway process). Loopback defaults remain open unless configured.
- **Stage 4 (product console):** built in `ui/` and compiled into `mcpqos/ui/static/` (45 files in
  the wheel). Served at `/ui/` by `mcpqos/dataplane/proxy.py` (`MCPQOS_UI=0` disables it), backed by
  admin-guarded `/control/calls`, `/control/events`, `/control/diagnostics` and
  `/control/upstreams/{id}`. `lab/` was left untouched, keeping the Compare page labelled as
  illustrative per maintainer decision.
- **Stage 5 (release engineering, local only — nothing published):** rewrote `README.md` for product
  users with the MCP Registry ownership marker and a separate research section, added `server.json`,
  and updated `.github/workflows/release.yml` with tests, UI build, PyPI OIDC, and `mcp-publisher`
  OIDC registry jobs.
