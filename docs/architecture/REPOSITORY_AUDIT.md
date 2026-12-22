# Repository audit (Phase 0)

Audited on 2026-12-21 at commit `82b9cc7` (`main`), before any code change on the
`release/product-research-separation` branch. Nothing was moved or modified during the audit.
Each finding below was checked against the code; where something was not checked, the text
says so.

## 1. Current architecture

MCP-QoS is a flat Python repository. Every component is a top-level package, and the same
packages serve both the gateway product and the research experiments.

```text
agents ──HTTP /mcp──► dataplane.proxy (FastAPI, :8010)
                         │ classify → fair queue (SFQ/WFQ) → admission gate per backend
                         │ optional trust gate (trust.*)
                         ├──► upstreams: HTTP MCP servers, stdio MCP servers (dataplane.upstreams)
                         └──► default upstream: mcp_servers.reference_server (:8001, demo tools)
control.qpc_controller ──HTTP /control/*──► proxy (reads telemetry, sets caps)
lab/server.py (:8100) ──spawns stack, proxies /control/*──► proxy; serves lab/web (React)
experiments/*, scripts/*, analysis/*, simulator/* ──import dataplane/control/... directly
```

| Package | Python files | Role |
|---|---|---|
| `dataplane/` | 11 | Gateway: proxy, classifier, scheduler, admission gates, upstream registry, assignments, admin guard |
| `control/` | 8 | QPC controller, estimator, optimizer, MVA model, guarded probe, probe variants |
| `trust/` | 9 | Poisoning scan, risk score, pinning, scorecard, policy, agent discovery |
| `cli/` | 2 | `mcpqos` command |
| `mcp_servers/` | 2 | Reference (demo) MCP server; optional PostgreSQL backend via `asyncpg` |
| `backends/` | 6 | Rate-limited API stub, stdio↔HTTP bridge, schemas |
| `simulator/` | 4 | SimPy digital twin |
| `analysis/` | 7 | Statistics, figures, tables (imports `experiments`, `matplotlib`, `scipy`) |
| `load_generator/` | 4 | Synthetic agent load |
| `experiments/` | 49 | E1–E21 harnesses, pilot studies |
| `lab/` | 3 + React app | Research Lab server and web front end |
| `tests/` | 22 | 527 tests |

## 2. Runtime entry points

| Entry point | What it starts |
|---|---|
| `mcpqos serve` (`cli/main.py:94`) | Reference demo server :8001 + proxy :8010 + QPC controller. Optional API stub :8002. Always forwards to the demo server; real servers are added at runtime via `/control/upstreams`. |
| `uvicorn dataplane.proxy:app` | Proxy only (used by Makefile, `deploy/Dockerfile`, every `scripts/run_e*.sh`) |
| `python -m control.qpc_controller` | Controller loop against a proxy URL |
| `mcpqos lab` / `uvicorn lab.server:app` | Research Lab back end :8100 (needs a source checkout) |
| `npm --prefix lab/web run dev` | Lab front end (Vite dev server) |
| `Dockerfile` | `mcpqos serve --host 0.0.0.0` as non-root user `mcpqos` |
| `deploy/Dockerfile` | `uvicorn dataplane.proxy:app --host 0.0.0.0` |

## 3. Python dependency graph (imports between first-party packages)

| Package | Imports first-party | Third-party |
|---|---|---|
| `cli` | `trust` (and spawns `dataplane`, `control`, `mcp_servers`, `backends` as subprocesses) | — |
| `dataplane` | `dataplane`, `trust` | fastapi, starlette, httpx |
| `trust` | `trust` | httpx |
| `control` | `control` | httpx; `numpy` only in `control/probe_variants.py` (research) |
| `mcp_servers` | — | fastapi, httpx; `asyncpg` lazily, only with `DATABASE_URL` |
| `backends` | — | fastapi |
| `simulator` | `control`, `simulator` | simpy |
| `analysis` | `analysis`, `experiments`, `load_generator` | numpy, scipy, matplotlib |
| `load_generator` | `load_generator` | httpx |
| `lab` | `dataplane`, `trust`, `load_generator` | fastapi, httpx |

**Finding.** The gateway runtime (`cli`, `dataplane`, `trust`, the QPC path of `control`,
`mcp_servers`, `backends`) needs only **fastapi, uvicorn, httpx**. `numpy`, `scipy`,
`matplotlib` and `simpy` are research-only, yet all are core dependencies in `pyproject.toml`.

## 4. Front end / back end dependency graph

`lab/web` (React 18 + Vite + Tailwind + ECharts) talks only to `lab/server.py` through `/api/*`,
`/ws/*` and `/paper/*` (Vite dev proxy, `lab/web/vite.config.ts`). `lab/server.py` forwards
gateway operations to the proxy's `/control/*` routes with the admin token, and spawns the
stack, load generator and controller as subprocesses. There is no product UI separate from
the Lab.

## 5. Gateway runtime dependencies

fastapi ≥ 0.111, uvicorn[standard] ≥ 0.30, httpx ≥ 0.27. Python ≥ 3.11 (uses `tomllib`).
`asyncpg` is optional (PostgreSQL-backed demo tools).

## 6. Research-only dependencies

numpy, scipy, matplotlib (analysis, figures, probe variants), simpy (simulator), Node.js + npm
(Lab front end), PostgreSQL client tools and `npx` (some experiments).

## 7. Current CLI commands (`mcpqos`)

| Command | Works from a wheel install? |
|---|---|
| `doctor` | Yes |
| `serve [--host] [--no-controller] [--no-qos] [--api-stub] [--api-concurrency N]` | Yes (verified it starts in a source tree; wheel run not verified because ports were busy) |
| `scan <target> [--http/--stdio/--file] [--json] [--no-pin] [--fail-under G]` | Yes |
| `agents [--scan] [--all] [--json]` | Yes |
| `benchmark <smoke/e6/e7/e9/e11/e12/e13/e15>` | No: prints "needs the source repo" (verified) |
| `lab [--port]` | No: needs `lab/` from the source repo |
| `version`, `-V` | Yes |

There is no `status` or `config` command, no `--port`, and no `--upstream` option.

## 8. API endpoints

**Gateway (`dataplane/proxy.py`, :8010)**

| Route | Guard |
|---|---|
| `POST /mcp` | None (MCP data plane; Origin check for browsers) |
| `GET /healthz` | None |
| `GET /trust/state` | Admin |
| `GET/POST /control/upstreams`, `POST /control/upstreams/disconnect`, `POST /control/rescan` | Admin |
| `GET /control/sessions` | Admin |
| `GET/POST /control/assignments`, `POST /control/assignments/config` | Admin |
| `GET /control/state`, `POST /control/config` | Admin |

"Admin" = `dataplane/admin_guard.py`: valid `MCPQOS_ADMIN_TOKEN` from anywhere, otherwise
loopback client **and** local `Host` header; cross-site browser requests refused.

**Research Lab (`lab/server.py`, :8100)** — all routes behind `LocalOnlyMiddleware`:
`/ws/telemetry`, `/ws/experiment/{name}`, `/api/stack/{start,stop}`, `/api/load/{start,stop}`,
`/api/controller/{start,stop}`, `/api/control/config`, `/api/inject/capacity`, `/api/traces`,
`/api/results`, `/api/figures`, `/api/trust/state`, `/api/scan`, `/api/gateway/*` (8 routes),
`/api/agents/discover`, `/api/mcp/{servers,connect,disconnect}`, static `/paper/figures`,
`/assets`, SPA catch-all.

**Other:** reference server (`/healthz`, `/mcp`), API stub (`/healthz`, `/admin/concurrency`,
`/call`), stdio bridge (`/healthz`, `/mcp`).

## 9. Front-end routes

14 routes in `lab/web/src/routes.tsx`. Classification in
[FEATURE_CLASSIFICATION.md](FEATURE_CLASSIFICATION.md).

## 10. Experiment structure

`experiments/` holds harnesses E1–E21 and `experiments/pilot/` (Studies A/B). Shell drivers in
`scripts/run_e*.sh` start `uvicorn dataplane.proxy:app` and `python -m control.qpc_controller`
by module path — **these module paths are an interface**: moving the packages breaks them
unless a compatibility layer keeps the old names. `results/` holds 1,032 tracked files
(~185 MB tracked, 730 MB on disk) with `results/SHA256SUMS`; `results/figures/` and
`results/scratch/` are git-ignored (a fresh clone has no figures until `make paper`).

## 11. Package metadata (`pyproject.toml`)

Name `mcp-qos`, version `0.0.1`, MIT, Python ≥ 3.11, setuptools. One script:
`mcpqos = "cli.main:main"`. Packages shipped: `cli`, `dataplane`, `control`, `simulator`,
`analysis`, `load_generator`, `mcp_servers`, `backends`, `trust` — **as top-level modules**.
Extras: `dev` only. Version is also hard-coded in `cli/main.py:26` (`VERSION = "0.0.1"`) and
the Lab footer shows `v0.5.0` (`lab/web/src/app/shell/NavRail.tsx:114`).

Built and inspected on 2026-12-21: wheel 59 files, sdist includes `tests/`. Neither contains
`paper/`, `results/`, `experiments/` or credentials. A clean install pulls numpy, scipy,
matplotlib, simpy and asyncpg, and makes `import cli`, `import analysis`, `import control`,
`import trust` resolve to MCP-QoS (verified) — a namespace collision risk for any user.

## 12. Security boundaries (re-audited)

| # | Area | Current state | Severity |
|---|---|---|---|
| S1 | Agent identity and priority | Agent identity is the MCP `clientInfo.name` the client sends. Unbound agents get the tier from their own `X-Agent-Tier` header. With `enforce` on, an agent can still claim another bound agent's name. No authenticated identity exists. | High (for multi-tenant use) |
| S2 | `/mcp` data plane | No authentication. With `--host 0.0.0.0` (the Docker default) anyone who can reach the port can call every fronted tool. | High (network deployment) |
| S3 | Management API | Guarded: loopback + local `Host`, or bearer token (constant-time compare); browser cross-site refused. Shares the listener with `/mcp`. | OK; separate listener recommended |
| S4 | stdio upstreams | Refused unless the program name is in `MCPQOS_STDIO_ALLOWLIST`; argv split with `shlex`, no shell. Allowlist covers the program, not its arguments (`npx` can run any package). | Medium (documented) |
| S5 | HTTP upstream SSRF | Scheme check; link-local/metadata/reserved always refused; private refused unless opted in. DNS resolved at check time only (rebinding window). httpx does not follow redirects by default. No response-size cap. | Medium |
| S6 | Research Lab | Local-only middleware; spawns processes; `/api/agents/discover` returns local config paths. Never meant for network exposure. | OK if kept local; must not ship in the product UI |
| S7 | Containers | Non-root, health check, ports bound to 127.0.0.1, Postgres password required from `.env`. Product container runs the demo server and controller too. Prometheus/Grafana use `:latest` and Grafana default credentials (optional profile, localhost). | Low/Medium |

## 13. Release workflow

`.github/workflows/release.yml`: on a `v*.*.*` tag builds wheel + sdist and attaches them to the
GitHub release; PyPI publish (trusted publishing, environment `pypi`) only on manual
`workflow_dispatch`. It does not run the tests, does not validate wheel contents and has no MCP
Registry step. `ci.yml`: ruff (error classes only), compile, import smoke, tests.

## 14. Tests

Baseline on this branch before changes: `.venv/bin/python -m pytest tests/ -q` →
**527 passed, 0 failed, 0 skipped, 2 warnings, 24.3 s** (Python 3.11, macOS, Apple Silicon).
There are no front-end tests and no packaging tests.

## 15. Integrity findings in the Lab UI

These pages show values that are not measurements:

| Page | Problem |
|---|---|
| Compare | Hard-coded series for four controllers, including an "RL Controller" that **does not exist** in the code, with no label saying the data are illustrative. |
| Dashboard | "Node Memory Load 42.8%" is a constant. |
| Replay | Traces come from a `Math.random()` generator; the UI does not say they are synthetic. |
| Results & Figures | The API lists `/results/figures/*.png`, but files are mounted at `/paper/figures/` and Vite proxies only `/paper` → broken previews. `results/figures/` is git-ignored, so a fresh clone shows none. |
| Settings | Placeholder text only; no settings. |
| Footer | `v0.5.0`, unrelated to package version `0.0.1`. |
