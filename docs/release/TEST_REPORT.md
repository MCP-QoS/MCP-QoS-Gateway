# Test report — product/research separation, stages 1 and 2

Date: 2026-12-21. Branch `release/product-research-separation`. Version `0.0.2.dev0`.
Environment: macOS 26.6.2, Apple Silicon (arm64), Python 3.11.7, pytest 8.4.2, uv (for `uvx`).
Nothing was published; all servers ran on 127.0.0.1.

## 1. Unit and integration suite

| Run | Command | Passed | Failed | Skipped | Duration |
|---|---|---|---|---|---|
| Baseline, before any change (`82b9cc7`) | `.venv/bin/python -m pytest tests/ -q` | 527 | 0 | 0 | 24.3 s |
| After the move, before the test update | same | 526 | 1 | 0 | 23.9 s |
| Stages 1–2 final | same | 558 | 0 | 0 | 23.8 s |
| Stage 4 (after console + API tests) | same | 567 | 0 | 0 | 25.23 s |
| Stages 3 & 5 (security hardening + release prep) | same | 574 | 0 | 0 | 24.08 s |
| Product/research boundary tightening (`serve --demo`, `lab/` routers) | same | 578 | 0 | 0 | 24.61 s |

The one failure after the move was `test_probe_variants.py::test_importing_variants_leaves_qpc_v1_untouched`,
which asserted the controller class's module name (`control.qpc_controller`). The class now lives in
`mcpqos.control.qpc_controller`; the expectation was updated. The test's purpose (importing the variants does not
patch the original controller) is unchanged.

New file `tests/test_product_packaging.py`: 31 tests.

- Old and new module names give the same module object (8 cases); `import dataplane`, `import trust` give
  the new packages; research modules stay in `control/`; `importlib.reload` works through an alias.
- `python -m control.qpc_controller --help` runs.
- Nine algorithmic modules (controller, estimator, optimizer, queueing model, scheduler, classifier, admin
  guard, assignments, token bucket) differ from `82b9cc7` only in import lines. Checked to fail when a moved
  file is altered.
- One version source; the wheel ships only `mcpqos`; core dependencies exclude numpy, scipy, matplotlib,
  simpy and asyncpg; both commands point at the same entry point.
- Importing the gateway, controller and CLI loads no research package or heavy library.
- CLI validation: `--upstream` (scheme, host, duplicates, extra names), `--upstream-stdio` (refused
  without the allowlist, refused for unlisted programs, split without a shell), `--cap`, `serve` exits
  before starting anything on bad input, `config` never prints the admin token, `status` reports a
  missing gateway.

Not covered by automated tests: the Research Lab front end (no front-end test suite exists), and the
end-to-end runs below, which were done by hand.

## 2. Lint and build

| Check | Result |
|---|---|
| `ruff check --select E9,F63,F7,F82,F811 .` (the CI gate) | All checks passed |
| `npx tsc --noEmit` and `npm run build` in `lab/web` | Passed (one existing chunk-size warning) |
| `python -m build` | `mcp_qos-0.0.2.dev0-py3-none-any.whl` and `.tar.gz` built |

Full `ruff check` reports 16 style findings in moved files (semicolons, an unused variable, import order);
they existed before the move and were left alone so the algorithmic files stay import-only changes.

## 3. Package contents

- Wheel: 39 files: `mcpqos/` (33) and `dist-info` (6). No `paper`, `results`, `experiments`, `.env`,
  manuscript or credential files.
- sdist: 76 files: `mcpqos/`, `tests/`, metadata. Same exclusions.
- Requires: fastapi, uvicorn[standard], httpx. Extras: postgres, research, lab, dev.
- Console scripts: `mcp-qos` and `mcpqos` → `mcpqos.cli.main:main`.

## 4. Research regression

| Check | Result |
|---|---|
| Import every module under `experiments/`, `simulator/`, `analysis/`, `load_generator/`, `control/`, `backends/`, `lab/` (repo on `PYTHONPATH`) | 77 imported, 0 failed |
| `shasum -a 256 -c results/SHA256SUMS` | 1,031 OK, 0 failed |
| `git diff 82b9cc7 -- results paper experiments scripts simulator analysis load_generator backends` | empty |
| Research Lab: start stack, controller and load generator from the Dashboard (they launch `dataplane.proxy:app` and `control.qpc_controller` by their old names) | Ran with live data (interactive p99 159 ms, 258 req/s) |
| Lab pages after the fixes | Figures preview, footer shows `v0.0.2.dev0`, Compare and Replay show their labels, no console errors |

Experiment harnesses (`mcpqos benchmark …`, `make e7`) were **not** rerun; they take minutes to hours and
use the same module paths verified above.

## 5. Clean install and end-to-end (outside the repository)

A fresh Python 3.11 virtual environment in a scratch directory; only the built wheel installed.

| Step | Result |
|---|---|
| Installed packages | mcp-qos, fastapi, uvicorn, httpx (+ their dependencies); no numpy, scipy, matplotlib, simpy, asyncpg |
| `import cli / analysis / control / trust / dataplane / simulator / experiments` | All fail (nothing leaked into site-packages) |
| `mcp-qos --version`, `mcpqos --version`, `mcp-qos serve --help`, `mcp-qos doctor` | Work; doctor marks research libraries optional |
| `mcp-qos benchmark smoke` | Refuses with "needs the source repo" (expected) |
| `uvx --from <wheel> mcp-qos --version` | `mcp-qos 0.0.2.dev0` |
| `mcp-qos serve --port 8030 --upstream http://127.0.0.1:9100/mcp --upstream-name user-db --upstream-stdio "<python> stdio_echo_server.py" --upstream-name echo` with `MCPQOS_STDIO_ALLOWLIST=<python>` | Both upstreams ready (5 + 1 tools), controller started, no demo server |
| `initialize`, `tools/list`, `tools/call` (stdio `echo`, HTTP `file_read`) | 200, 6 tools, both calls returned results |
| 120 concurrent calls, 40 per tier | 120/120 OK; mean gateway queue time interactive 5 ms < batch 11 ms < background 36 ms |
| `mcp-qos status` | Upstreams, caps (`fs` raised to 64 by QPC), per-tier rate and p99 shown |
| Management API with `Host: evil.example` / cross-site `Origin` / `Sec-Fetch-Site: cross-site` | 403 / 403 / 403 |
| Register `http://169.254.169.254/latest` | Refused (`PermissionError`, metadata address) |
| Register stdio `bash -c id` | Refused (not in allowlist) |
| Research processes started | None |
| `mcp-qos serve` with no upstream | Demo server + gateway + controller; summary printed; MCP `serverInfo.version` = `0.0.2.dev0` |

Not verified: `pip install "mcp-qos[research]"` from a wheel (research code is not in the wheel by design;
the research environment is `pip install -e ".[research]"` in a checkout, which is what the suite above used),
Docker images (not rebuilt), Linux and Windows.

## 6. Known limitations

- Failed upstream registrations stay listed with status `failed` until disconnected.
- Security items S1, S2 and S5 of the audit (agent identity, `/mcp` authentication, DNS re-check and
  response size) are unchanged; they are Stage 3.

## 7. Console (Stage 4)

- **API and static serving tests (`tests/test_console_api.py`):** 9 passed (included in the 567 full-suite run above). Covers `/control/calls` (`since` and `limit`, newest-first ordering), `/control/events` (merges config updates, omits `tools_call`), `/control/diagnostics` (token reported as bool only, stdio basenames only, no secrets), `/control/upstreams/{id}` (404 on unknown id), `/ui/` and `/ui/servers` SPA fallback, path-traversal prevention, `MCPQOS_UI=0` (404), and 403 on cross-site `Origin` and remote callers for all new routes.
- **Console front-end build:** `npm --prefix ui run build` (`tsc --noEmit && vite build`) passed in 597 ms, outputting `mcpqos/ui/static/index.html` and `assets/console.{js,css}`.
- **Wheel contents:** `python -m build` produced `mcp_qos-0.0.2.dev0-py3-none-any.whl` (44 files: `mcpqos/` including `mcpqos/ui/static/` and `dist-info`). No `paper/`, `results/`, `experiments/`, `.env`, or secrets.
- **Lint & data integrity:** `ruff check --select E9,F63,F7,F82,F811 .` passed; `shasum -a 256 -c results/SHA256SUMS` reported 1,031 OK, 0 failed.
- **Boundary enforcement (`tests/test_boundaries.py`):** 4 passed (included in the 578 full-suite run above). Verifies `mcp-qos serve` starts only the gateway unless `--demo` is passed, an unconfigured gateway returns `-32601` cleanly, and `lab/server.py` separates `product_router` (`product_app`) from `research_router` (`MCPQOS_LAB_RESEARCH=0` omits all research routes and `/paper/figures`); `npm --prefix lab/web run build` (`tsc -b && vite build`) passed in 2.61 s.
- **Live browser QA (`http://localhost:8010/ui/`):** Tested all 9 pages (Dashboard, Connected Servers, Agents & Tiers, Admission Control, Security & Trust, Live Traces, Metrics, Settings, Diagnostics) with live `tools/call` traffic, light and dark themes, theme persistence across reload, and mobile/tablet/desktop layout. Fixed horizontal clipping on `.cmd` command copy boxes, card header/segmented control wrapping, HTML5 `step="any"` validation on tier-weight inputs, and immediate history refresh after config mutations.

## 8. Security Hardening & Release Prep (Stages 3 & 5)

- **Stage 3 security tests (`tests/test_stage3_security.py`):** 7 passed (included in the 574 full-suite run above). Covers S1 per-agent static & HMAC-signed tokens (`MCPQOS_AGENT_TOKENS`, `MCPQOS_AGENT_SIGNING_KEY`, `mcp-qos token`, spoofing 403 rejection), S2 optional `/mcp` bearer auth (`MCPQOS_MCP_TOKEN`), S5 DNS rebinding re-check on upstream HTTP RPCs and upstream reply size limit (`MCPQOS_MAX_RESPONSE_BYTES`), and `--admin-port` / `MCPQOS_ADMIN_PORT` split loopback listener (hiding `/control/*`, `/trust/state`, `/ui/*` from the public port while serving them on `127.0.0.1:<admin_port>`).
- **Stage 5 artifacts:** Added `server.json` (90-char description, `io.github.MCP-QoS/mcp-qos-gateway`, `pypi`/`uvx`, `streamable-http`), rewrote `README.md` for product users with the `<!-- mcp-name: io.github.MCP-QoS/mcp-qos-gateway -->` ownership marker, and updated `.github/workflows/release.yml` (pytest, console UI build, wheel verify, PyPI trusted publish, and `mcp-publisher login github-oidc` registry job, manually dispatched).
- **Wheel & clean-venv install:** Rebuilt `mcp_qos-0.0.2.dev0-py3-none-any.whl` (45 files, including `mcpqos/dataplane/security.py` and `mcpqos/ui/static/*`); verified clean-venv `pip install`, `uvx --from <wheel> mcp-qos --version` (`mcp-qos 0.0.2.dev0`), and `mcp-qos serve --port 8032 --admin-port 8033 --no-controller` from `/tmp` (`MCP call status: 200`, console at `:8033/ui/`, `404` on `:8032/ui/`, no top-level module leak).
- **Lint & data integrity:** `ruff check --select E9,F63,F7,F82,F811 .` passed; `shasum -a 256 -c results/SHA256SUMS` reported 1,031 OK, 0 failed.
- **Boundary enforcement (`tests/test_boundaries.py`):** 4 passed (included in the 578 full-suite run above). Verifies `mcp-qos serve` starts only the gateway unless `--demo` is passed, an unconfigured gateway returns `-32601` cleanly, and `lab/server.py` separates `product_router` (`product_app`) from `research_router` (`MCPQOS_LAB_RESEARCH=0` omits all research routes and `/paper/figures`); `npm --prefix lab/web run build` (`tsc -b && vite build`) passed in 2.61 s.
