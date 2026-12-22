# MCP-QoS — Post-Merge Release Acceptance Audit

- **Date:** 2026-12-22
- **Audited branch / commit:** `main` @ `98dd5f8` (`Merge pull request #18 from MCP-QoS/release/product-research-separation`)
- **Baseline compared against:** `82b9cc7` (`v0.0.1`)
- **Version under test:** `0.0.2.dev0` (`mcpqos/__init__.py`)
- **Recommendation:** **NOT READY FOR PUBLIC BETA** — core product extraction, console, security boundaries, and research preservation are verified, but **3 concrete release/deployment defects** (`0.0.2.dev0` dev version string, `Dockerfile` / `docker-compose.yml` missing `--demo`, and external PyPI/Registry OIDC publisher setup) must be resolved before tagging and publishing.

---

## Executive Summary by Requirement

| Area | Classification | Summary |
|---|---|---|
| 1.1 Python package structure & imports | **VERIFIED** | `mcpqos` package isolated; all 21 top-level directories preserved; `_compat.py` aliases resolve identically (`578 passed`). |
| 1.2 `pyproject.toml` & optional dependencies | **VERIFIED** | Core runtime requires only `fastapi`, `uvicorn[standard]`, `httpx`; research libs isolated in `[project.optional-dependencies]`. |
| 1.3 CLI entry points & backward compatibility | **VERIFIED** | `mcp-qos` and `mcpqos` both point to `mcpqos.cli.main:main`; `python -m mcpqos`, `python -m control.qpc_controller`, and alias imports work. |
| 1.4 Gateway-only startup (`serve` vs `--demo`) | **VERIFIED** | `mcp-qos serve` starts only the gateway (+ QPC controller unless `--no-controller`); `--demo` starts `reference_server` on `:8001`. |
| 1.5 HTTP & stdio upstream registration | **VERIFIED** | Both HTTP (live UI + API against `:8001`) and allowlisted stdio (`stdio_echo.py` in clean venv) registered, listed tools, scanned Grade A, and executed `tools/call`. |
| 1.6 Product UI routes & console quality | **VERIFIED** | All 9 pages, light/dark/system themes, theme persistence, 375 px mobile drawer, empty/error/loading states, and real traffic verified in Chrome DevTools (`0` uncaught JS errors). |
| 1.7 Research Lab route & API isolation | **VERIFIED** | `lab/server.py` separates `product_router` (`product_app`) and `research_router` (`MCPQOS_LAB_RESEARCH=0` returns `404` on `/api/results`, `/api/figures`, `/api/traces`, `/api/stack/start`). |
| 1.8 Admin listener & authentication | **VERIFIED** | `--admin-port` / `MCPQOS_ADMIN_PORT` splits `/control/*`, `/trust/state`, `/ui/*` to `127.0.0.1:<port>` (`404` on public port); `MCPQOS_ADMIN_TOKEN` + `admin_guard` enforce 401/403 across all 15 privileged endpoints. |
| 1.9 Agent identity & tier enforcement | **VERIFIED** | Opt-in S1 (`MCPQOS_AGENT_TOKENS`, `MCPQOS_AGENT_SIGNING_KEY`, `X-Agent-Token`, `mcp-qos token`) verifies identity and blocks spoofing (`403`); S2 (`MCPQOS_MCP_TOKEN`) gates `/mcp` (`401`). |
| 1.10 SSRF & DNS protections | **VERIFIED** | Metadata/link-local/private SSRF blocked; DNS re-checked before HTTP RPCs (`MCPQOS_UPSTREAM_DNS_RECHECK=1`); `follow_redirects=False`; `MCPQOS_MAX_RESPONSE_BYTES` enforced (`502`). |
| 1.11 Docker deployment | **NEEDS_FIX** | `Dockerfile` and `docker-compose.yml` still invoke `mcpqos serve --host 0.0.0.0` without `--demo` while setting `DATABASE_URL` / `PG_POOL_MAX` for the demo server; `Dockerfile` also installs full `requirements.txt` and `deploy/Dockerfile` omits controller/UI build. |
| 1.12 MCP Registry manifest (`server.json`) | **NEEDS_FIX** | Valid against `server.schema.json` (`name`, 90-char `description`, `streamable-http`), **but** `version` is `0.0.2.dev0` and `packages[0]` omits `packageArguments` (`["serve"]`) for `runtimeHint: "uvx"`. |
| 1.13 GitHub release workflow | **IMPLEMENTED_NOT_VERIFIED** | `.github/workflows/release.yml` defines `test`, `build` (with UI build + wheel check), `publish-pypi` (OIDC), and `publish-registry` (`mcp-publisher login github-oidc`), not yet executed in GitHub Actions; requires PyPI pending-publisher setup (**BLOCKED** externally). |
| 1.14 Research preservation vs `82b9cc7` | **VERIFIED** | Zero diff in `results/`, `paper/`, `experiments/`, `scripts/`, `simulator/`, `analysis/`, `load_generator/`, `backends/`; `SHA256SUMS` 1,031/1,031 OK; 64/64 modules import; `analysis.report` & `mcpqos lab` run cleanly. |

---

## 1. Merged Implementation Inspection (`main` @ `98dd5f8`)

- **Package & aliases (`mcpqos/` + `_compat.py`):** Confirmed all 21 existing top-level directories (`analysis/`, `assets/`, `backends/`, `benchmarks/`, `cli/`, `control/`, `dataplane/`, `deploy/`, `docs/`, `examples/`, `experiments/`, `handbook/`, `lab/`, `load_generator/`, `mcp_servers/`, `results/`, `scripts/`, `simulator/`, `tests/`, `trust/`, `wiki/`) remain at repo root. Product runtime modules live under `mcpqos/{cli,control,dataplane,mcp_servers,trust,ui}` while `cli/`, `dataplane/`, `trust/`, `mcp_servers/`, and `control/__init__.py` use `mcpqos._compat` so legacy imports share identical module objects.
- **Packaging (`pyproject.toml`):** `[project]` specifies `name = "mcp-qos"`, `dynamic = ["version"]` (`mcpqos.__version__`), `requires-python = ">=3.11"`, core `dependencies = ["fastapi>=0.111", "uvicorn[standard]>=0.30", "httpx>=0.27"]`, optional extras (`postgres`, `research`, `lab`, `dev`), `[project.scripts]` (`mcp-qos` and `mcpqos` → `mcpqos.cli.main:main`), `[tool.setuptools.packages.find]` `include = ["mcpqos", "mcpqos.*"]`, and `[tool.setuptools.package-data]` including `"mcpqos.ui" = ["static/*", "static/assets/*"]`.
- **Gateway startup (`mcpqos/cli/main.py`, `mcpqos/dataplane/proxy.py`):** `cmd_serve` sets `demo = bool(args.demo)`. Without `--demo`, it spawns only `mcpqos.dataplane.proxy:app` (and `mcpqos.control.qpc_controller` unless `--no-controller`) with `MCP_SERVER_URL=""`. An unconfigured gateway returns `legacy_target: null`, `tools: []` on `tools/list`, and JSON-RPC `-32601` on `tools/call`.
- **Docker defect (`Dockerfile`, `docker-compose.yml`, `deploy/Dockerfile`):**
  - `docker-compose.yml` line 25 runs `command: ["mcpqos", "serve", "--host", "0.0.0.0"]` with `DATABASE_URL` and `PG_POOL_MAX: "8"`, and `Dockerfile` line 28 runs `CMD ["mcpqos", "serve", "--host", "0.0.0.0"]` with comments stating it runs the reference MCP server. Since `serve` no longer starts the reference server without `--demo`, containerized default runs start with no upstream and ignore Postgres.
  - `Dockerfile` also runs `pip install --no-cache-dir -r requirements.txt` (pulling research dependencies into the runtime image) rather than `pip install .`, and `deploy/Dockerfile` runs `uvicorn mcpqos.dataplane.proxy:app` directly (no controller, `MCP_SERVER_URL` falls back to `http://127.0.0.1:8001/mcp`).

---

## 2. Independent Validation Results

| Check | Command | Exit | Exact Result |
|---|---|---:|---|
| Full test suite | `.venv/bin/python -m pytest tests/ -q` | `0` | **578 passed**, 0 failed, 0 skipped, 2 warnings in `24.56s` |
| Ruff CI gate | `.venv/bin/python -m ruff check --select E9,F63,F7,F82,F811 .` | `0` | `All checks passed!` |
| Full Ruff style check | `.venv/bin/python -m ruff check .` | `1` | `Found 179 errors` (pre-existing style findings: import order `I001`, semicolons `E702`, unused vars in research/test files) |
| Python byte-compile | `.venv/bin/python -m compileall -q mcpqos cli dataplane control simulator analysis load_generator experiments backends mcp_servers trust lab` | `0` | Clean (0 errors) |
| Product console build | `npm --prefix ui run build` | `0` | `tsc --noEmit && vite build` → `1809 modules transformed`, built `mcpqos/ui/static/{index.html,assets/console.{css,js}}` in `628ms` |
| Research Lab build | `npm --prefix lab/web run build` | `0` | `tsc -b && vite build` → `2570 modules transformed`, built `lab/web/dist/` in `2.58s` |
| Package build | `.venv/bin/python -m build` | `0` | Built `mcp_qos-0.0.2.dev0.tar.gz` (`88` entries) and `mcp_qos-0.0.2.dev0-py3-none-any.whl` (`45` entries) |
| Wheel & sdist contents | `.venv/bin/python -m zipfile -l dist/*.whl` & `tar -tzf dist/*.tar.gz` | `0` | Wheel contains `mcpqos/` only (incl. `mcpqos/ui/static/*` and `mcpqos/dataplane/security.py`) + `dist-info`; neither wheel nor sdist contains `paper/`, `results/`, or `.env`. |
| Clean-venv install & CLI smoke | Clean venv in `/tmp` (`pip install dist/*.whl`) | `0` | Installed `mcp-qos==0.0.2.dev0`, `fastapi==0.168.4`, `uvicorn==0.58.0`, `httpx==0.29.0` (no `numpy`/`scipy`/`matplotlib`/`simpy`/`asyncpg`). `mcp-qos --version`, `mcpqos --version`, `mcp-qos doctor`, `mcp-qos config --json` all passed. |
| Gateway + stdio E2E + `--admin-port` | `mcp-qos serve --port 8034 --admin-port 8035 --upstream-stdio ".../stdio_echo.py" --upstream-name echo --no-controller` | `0` | `:8034/ui/` → `404`; `:8035/ui/` → `200`; `echo` upstream registered `ready` (`Grade A`, `['echo_tool']`); `tools/list` returned `['echo_tool']`; `tools/call` returned `[{'type': 'text', 'text': 'hello-e2e'}]`. |
| Gate G0 smoke test | `.venv/bin/python scripts/smoke_test.py` | `0` | `GATE G0 PASSED — stateless round-trip + decomposition works.` (`total_ms=29.0288`, `proxy_overhead_ms=0.2117`). |
| Live HTTP gateway + QPC | `mcp-qos serve --demo --port 8010` + 90s multi-tier traffic driver | `0` | Demo server `:8001`, gateway `:8010`, QPC controller started; `console: http://127.0.0.1:8010/ui/`; live tier separation observed (`interactive p95 192ms`, `batch 612ms`, `background 1266ms`). |

---

## 3. Research Preservation vs. Baseline `82b9cc7`

| Check | Outcome | Evidence |
|---|---|---|
| Raw results, experiments, harnesses, simulator, analysis | **VERIFIED** | `git diff --stat 82b9cc7..HEAD -- results paper experiments scripts simulator analysis load_generator backends` is empty (0 modified files). |
| Data checksums | **VERIFIED** | `(cd results && shasum -a 256 -c SHA256SUMS)` → **1,031 OK, 0 failed**. |
| Research & lab module imports | **VERIFIED** | Imported all `64` Python modules under `experiments/`, `simulator/`, `analysis/`, `load_generator/`, `control/`, `backends/`, `lab/` → `0 failed`. |
| Analysis table generation | **VERIFIED** | `.venv/bin/python -m analysis.report` exited `0`, regenerated `results/tables/evaluation.md` with zero `git diff` against `results/`. |
| Independent Lab launch | **VERIFIED** | `.venv/bin/python -m mcpqos lab --port 8102` started cleanly; `GET /api/boundaries` → `200` (`research_enabled: true`), `GET /api/version` → `0.0.2.dev0`, `GET /` → `200`. |
| Intentional changes from `82b9cc7` | **VERIFIED** | Product runtime files moved to `mcpqos/` (`test_product_packaging.py` verifies `control/{qpc_controller,estimator,optimizer,qnetwork_model}.py` and `dataplane/{admin_guard,assignments,classifier,scheduler,token_bucket}.py` differ from `82b9cc7` only in import lines); `lab/server.py` and `lab/web/` gained explicit `product_router` / `research_router` boundaries and honesty/bug fixes without altering any experiment IDs or results. |

---

## 4. Security Audit

### Privileged Endpoints Verified (`15/15`)

Tested `GET /trust/state`, `GET /control/state`, `POST /control/config`, `GET /control/upstreams`, `POST /control/upstreams`, `POST /control/upstreams/disconnect`, `GET /control/upstreams/{up_id}`, `POST /control/rescan`, `GET /control/sessions`, `GET /control/assignments`, `POST /control/assignments`, `POST /control/assignments/config`, `GET /control/calls`, `GET /control/events`, and `GET /control/diagnostics`:

- **Remote caller (`203.0.113.9`) without token:** `403` on all 15 endpoints.
- **Cross-site browser (`Origin: https://evil.example`):** `403` on all 15 endpoints.
- **DNS rebinding (`Host: evil.example:8010` from `127.0.0.1`):** `403` on all 15 endpoints.
- **With `MCPQOS_ADMIN_TOKEN` set:** `401` when missing or wrong bearer token; authorized bearer token admitted on all 15 endpoints.
- **Lab server (`lab/server.py`):** `LocalOnlyMiddleware` returns `403` to remote clients, cross-site `Origin`, DNS-rebinding `Host`, and cross-site WebSockets; `/api/scan` and `/api/mcp/connect` enforce `MCPQOS_STDIO_ALLOWLIST`.

### S1, S2, S5 & Network Boundaries (`test_stage3_security.py`, `test_admin_guard.py`)

- **S1 (`MCPQOS_AGENT_TOKENS`, `MCPQOS_AGENT_SIGNING_KEY`):** Verified `401` on missing/bad `X-Agent-Token`, `403` when `X-Agent-Name` or `clientInfo.name` mismatches the token's agent, and authoritative attribution into `_calls` and `_assignments`.
- **S2 (`MCPQOS_MCP_TOKEN`):** Verified `401` (`WWW-Authenticate: Bearer`) when missing/invalid and `200` on valid `Authorization: Bearer` or `X-MCPQoS-Token`.
- **S5 (SSRF, DNS re-check, reply limits):** Verified metadata/link-local/RFC1918 blocking, DNS re-check refusal on rebinding to `169.254.169.254` during `UpstreamRegistry.forward`, `follow_redirects=False`, and `502 ResponseTooLargeError` when `Content-Length` or payload exceeds `MCPQOS_MAX_RESPONSE_BYTES`.
- **Split admin listener (`--admin-port` / `MCPQOS_ADMIN_PORT`):** Verified `/control/*`, `/trust/state`, and `/ui/*` return `404` on the public port and are served exclusively on `127.0.0.1:<admin_port>`, while `admin_app` returns `404` for `/mcp`.

### Unresolved Security Findings / Caveats

- **Critical / High (in default local mode):** None when deployed on loopback as intended. For shared/networked deployments (`--host 0.0.0.0`), operators **must** opt into `MCPQOS_MCP_TOKEN`, `MCPQOS_AGENT_TOKENS`/`MCPQOS_AGENT_SIGNING_KEY`, and `--admin-port` / `MCPQOS_ADMIN_TOKEN` because all three are opt-in (off by default to preserve zero-config local DX).
- **Medium / Low hardening notes (non-blocking for beta, documented):**
  1. **DNS TOCTOU window:** `security.recheck_upstream_url` validates `socket.getaddrinfo` immediately before `httpx` connects, rather than pinning the resolved IP onto the TCP socket.
  2. **Inbound request body limit:** Outbound upstream replies are capped (`MCPQOS_MAX_RESPONSE_BYTES`), whereas inbound `POST /mcp` bodies (`await request.body()`) have no explicit byte cap beyond ASGI server defaults.
  3. **Stdio allowlist granularity:** `MCPQOS_STDIO_ALLOWLIST` constrains the executable basename/path, not its package arguments (e.g., `npx` can run any package).

---

## 5. Product UI Quality Audit (`http://localhost:8010/ui/`)

Independently tested in Chrome DevTools against a live `:8010` `--demo` gateway with 3 concurrent agents (`claude-code`, `report-bot`, `indexer`):

- **All 9 pages verified (`VERIFIED`):**
  - **Dashboard:** Live KPIs (`35.4 calls/s`, `192 ms` interactive p95, `100.0%` success, `4 waiting`), `p95 latency by tier` chart, 3 admission gates, `Tiers right now` table, empty-servers card, and `Recent gateway events`.
  - **Connected Servers:** Empty state (`Servers (0)`), `Connect server` (`http://127.0.0.1:8001/mcp` → `ready`, `5` tools, `Grade A`), `ServerDrawer`, `Rescan all` toast, and `Remove` → `Disconnect` back to empty state.
  - **Security & Trust:** Scorecard click opens `ServerDrawer`, `Rescan servers` updates timestamp, `All` / `Review & block` segmented filter toggles, and `Per-call inspection is off` banner + empty state render cleanly.
  - **Agents & Tiers:** `Agents seen` (`report-bot`, `indexer`, `claude-code`), default tier dropdown + clear, 3×5 tier assignment matrix set/clear, and `Only allow bound tools` Confirm modal.
  - **Admission Control:** 3 backend gates + utilization gauges, `Set cap` modal, `QoS scheduling` Confirm modal, cap & waiting charts, and `Configuration changes` table.
  - **Live Traces:** Live stream (`500 shown`), tier filter (`interactive` → `116 shown`), `Errors` filter (`No call matches these filters`), search (`slow_api` → `120 shown`), Call details drawer, `Export JSONL`, and `Clear view` empty state.
  - **Metrics:** All 5 charts, `1 min` / `5 min` / `15 min` / `30 min` window selector, `p50`/`p95`/`p99` percentile selector, `Pause`/`Resume` banner, and `Reset`.
  - **Settings:** Theme (`Light`/`Dark`/`System`), `Live updates`, `Refresh every`, `Chart history`, `Tier weights` (`step="any"` accepted `1.5` cleanly with live contention `%`, Apply & Discard verified), and Management token `Use`/`Forget`.
  - **Diagnostics:** `Run checks` passed all 4 API checks (`2–14 ms`), `Copy report` toast shown, no secret values or full filesystem paths exposed.
- **Themes, persistence & responsive layout (`VERIFIED`):** Light/Dark/System cycle verified; Light theme persisted across `location.reload()`; at `375x812` mobile viewport, navigation drawer, KPI grid, and `CopyCommand` (`claude mcp add ...`) wrapped cleanly without clipping or page overflow.
- **Browser console & network (`VERIFIED`):** `0` uncaught JS exceptions; `345/347` HTTP requests returned `200` (the 2 `401`s occurred only while intentionally testing a dummy `MCPQOS_ADMIN_TOKEN` in Settings before clicking `Forget token`). Non-blocking DevTools notice: missing `id`/`name` attributes on some form fields.

---

## 6. Release Readiness Check

| Item | Status | Detail |
|---|---|---|
| PyPI package name & metadata | **VERIFIED** | `mcp-qos` in `pyproject.toml`, MIT license, Python `>=3.11`, classifiers, URLs, core deps `fastapi`/`uvicorn`/`httpx`. |
| Version string for public release | **NEEDS_FIX** | Currently `0.0.2.dev0` in `mcpqos/__init__.py` and `server.json`; README badge still says `v0.0.1 preview`. Must be bumped to a release/beta version (e.g. `0.0.2b1` or `0.1.0b1`) before tagging. |
| Console entry points | **VERIFIED** | `mcp-qos` and `mcpqos` both resolve to `mcpqos.cli.main:main` in built wheel `entry_points.txt`. |
| Wheel & sdist contents | **VERIFIED** | 45 files in wheel (`mcpqos/` + `dist-info`), 88 files in sdist; built UI static assets included; `paper/`, `results/`, `.env` excluded. |
| README ownership marker | **VERIFIED** | Line 1 of `README.md` contains `<!-- mcp-name: io.github.MCP-QoS/mcp-qos-gateway -->`. |
| `server.json` vs official schema | **NEEDS_FIX** | Validated against `https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json` (`ServerDetail`, `Package`, `StreamableHttpTransport`, 90-char description `<= 100`). Needs version bump away from `0.0.2.dev0` and optionally `packageArguments: [{"type": "positional", "value": "serve"}]` so `uvx mcp-qos` launches `serve` instead of printing `--help`. |
| GitHub Actions OIDC & workflow | **IMPLEMENTED_NOT_VERIFIED** | `.github/workflows/release.yml` configures `test`, `build`, `publish-pypi` (`pypa/gh-action-pypi-publish@release/v1`, `id-token: write`, env `pypi`), and `publish-registry` (`mcp-publisher login github-oidc`, `id-token: write`), gated on `workflow_dispatch`. Has not run in CI yet. |
| PyPI pending publisher setup | **BLOCKED** | External one-time setup required in PyPI account (`project: mcp-qos`, `owner: MCP-QoS`, `repository: MCP-QoS-Gateway`, `workflow: release.yml`, `environment: pypi`). |

---

## Final Recommendation

**NOT READY FOR PUBLIC BETA**

Before tagging and running the manual release workflow, fix these three concrete items:

1. **Docker defaults (`NEEDS_FIX`):** Add `--demo` to `CMD` in `Dockerfile` and `command` in `docker-compose.yml` (so the compose stack's Postgres demo server actually starts), and update `Dockerfile` to install the product package (`pip install .`) rather than the research `requirements.txt`.
2. **Release version & badge (`NEEDS_FIX`):** Bump `mcpqos/__init__.py` and `server.json` from `0.0.2.dev0` to the public beta version (e.g., `0.0.2b1` or `0.1.0b1`), update the release badge in `README.md`, and optionally add `packageArguments: ["serve"]` in `server.json`.
3. **PyPI & CI verification (`BLOCKED` / `IMPLEMENTED_NOT_VERIFIED`):** Configure the PyPI Trusted Publishing pending publisher for environment `pypi`, push the release prep commit + version tag, and verify `.github/workflows/release.yml` passes in GitHub Actions before dispatching `publish-pypi` / `publish-registry`.
