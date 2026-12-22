# Changelog

## [0.1.0b2] — Unreleased

- **PyPI page:** the README logo and its links to docs, changelog, license and other files now use full
  GitHub URLs, so they work on PyPI (they were broken on the 0.1.0b1 page). No code changes.

## [0.1.0b1] — 2026-12-22 (first public beta)

Product/research separation, stages 1–5 ([ADR-001](docs/architecture/ADR-001-product-research-separation.md)).

- **Release metadata:** version `0.1.0b1` in `mcpqos/__init__.py` and `server.json`; `server.json` now passes
  `serve` as a package argument so `uvx mcp-qos` starts the gateway; notes that said modules moved "in 0.0.2"
  now say 0.1.0, since 0.0.2 was never released.
- **Security fixes (gateway review):**
  - The OAuth callback page (`/ui/oauth/callback`, no login) escaped nothing, so a crafted link could run
    script on the gateway origin and use the management API. Its text is now escaped, it sends a strict
    nonce-based CSP, and console pages send a CSP that allows only the gateway's own scripts.
  - A caller without a token could claim a protected agent's name through the 2026-07-28
    `_meta["io.modelcontextprotocol/clientInfo"]` field; that field is now checked too.
  - With agent auth off, an unrelated `Authorization: Bearer` header no longer turns calls into 401s.
- **Docker:** the image installs only the runtime dependencies (`.[postgres]`) instead of the research
  stack, starts with `--demo` (as does `docker compose up`), and `.dockerignore` keeps research data,
  manuscripts and local environments out of the build context. The unused `deploy/Dockerfile` is removed.
- **Docs:** `wiki/` is retired. Its still-useful content now lives in `docs/`: new
  [CLI reference](docs/cli-reference.md), [HTTP API](docs/http-api.md), [Deployment](docs/deployment.md)
  and [FAQ](docs/faq.md) pages, written against the current CLI.
- **Console:** the browser tab and home-screen icons use the MCP-QoS logo.
- **`mcp-qos serve` starts only the gateway:** the bundled demo MCP server is now started only when
  `--demo` is passed.
- **Explicit `lab/` boundaries:** `lab/server.py` and `lab/web` separate product-facing routes
  (`product_router`, `product_app`) from research-only routes (`research_router`, gated by
  `MCPQOS_LAB_RESEARCH`).
- **Security hardening (Stage 3, opt-in):**
  - **S1:** optional per-agent identity authentication via `MCPQOS_AGENT_TOKENS` or HMAC-SHA256
    `MCPQOS_AGENT_SIGNING_KEY` (`X-Agent-Token`, plus `mcp-qos token <agent>` to mint tokens); rejects
    mismatched self-reported `X-Agent-Name` / `clientInfo.name` claims with 403.
  - **S2:** optional `/mcp` bearer token (`MCPQOS_MCP_TOKEN`).
  - **S5:** DNS re-check before HTTP upstream RPCs (`MCPQOS_UPSTREAM_DNS_RECHECK=1`) and upstream reply
    size cap (`MCPQOS_MAX_RESPONSE_BYTES`, default 10 MiB) on HTTP and stdio upstreams.
  - **Separate management listener:** `mcp-qos serve --admin-port PORT` / `MCPQOS_ADMIN_PORT` serves
    `/control/*`, `/trust/state`, and `/ui/` exclusively on `127.0.0.1:PORT` and hides them from the
    public gateway port.
- **Release & packaging (Stage 5):** rewrote `README.md` for product users (keeping research in its own
  section, with the MCP Registry ownership marker), added `server.json`, and updated
  `.github/workflows/release.yml` to run tests, build the UI, publish to PyPI via OIDC, and publish to
  the MCP Registry via `mcp-publisher login github-oidc` on manual workflow dispatch.
- **Product console (Stage 4):** new React 18 / TypeScript / Vite console in `ui/`, built into
  `mcpqos/ui/static/` and served by the gateway at `/ui/` (`MCPQOS_UI=0` disables it). Includes
  Dashboard, Connected Servers (with tool/scorecard drawer, connect and remove dialogs), Agents & Tiers
  (sessions, defaults, agent-tool tier matrix and enforcement), Admission Control, Security & Trust,
  Live Traces (filter, search, detail drawer, JSONL export), Metrics, Settings (light/dark/system
  theme persisted in `localStorage`, refresh controls, tier weights, session management token) and
  Diagnostics. Kept completely separate from `lab/` with no research routes.
- **Gateway console API:** read-only admin-guarded endpoints `/control/calls`, `/control/events`,
  `/control/diagnostics` (secrets reported as set/unset only; stdio allowlist basenames only) and
  `/control/upstreams/{id}`. `mcp-qos serve` now prints the console URL in its start-up summary.
- **Tests:** added `tests/test_console_api.py` (9 tests covering console endpoints, SPA serving,
  path traversal, `MCPQOS_UI=0` and cross-site origin guards; 567 passed in total).
- The installed package is now one namespace, `mcpqos` (`mcpqos.dataplane`, `mcpqos.control`, `mcpqos.trust`,
  `mcpqos.mcp_servers`, `mcpqos.cli`). The wheel no longer installs `cli`, `analysis`, `control`, `trust` and other
  generic top-level modules. In the repository the old names are aliases of the same modules, so experiments,
  `scripts/run_e*.sh`, `uvicorn dataplane.proxy:app` and `python -m control.qpc_controller` work unchanged.
  The moved controller, estimator, optimizer, queueing model and scheduler differ from 0.0.1 only in import lines.
- `pip install mcp-qos` needs only FastAPI, Uvicorn and HTTPX. New extras: `postgres`, `research`, `lab`, `dev`.
- New command name `mcp-qos`; `mcpqos` still works. New: `serve --port`, `serve --upstream URL`,
  `serve --upstream-stdio COMMAND` (no shell, allowlisted), `serve --upstream-name`, `serve --cap BACKEND=N`,
  `mcp-qos status`, `mcp-qos config`. `serve` prints a start-up summary and no longer prints a log line per request.
  Without `--upstream` it still starts the demo server.
- One version source (`mcpqos.__version__`): the CLI, the gateway's MCP `serverInfo` (was `0.4.0`) and the Lab
  footer (was `v0.5.0`) all report it.
- Research Lab: figure previews fixed (the API listed `/results/figures/…`, files are served at `/paper/figures/…`)
  with a placeholder when an image fails; the Dashboard's constant "Node Memory Load 42.8%" removed; Replay labelled
  as synthetic; Compare labelled as illustrative (its "RL Controller" does not exist); Settings no longer suggests
  settings that do not exist.
- Docs: repository audit, feature classification and ADR-001 under `docs/architecture/`; test report under
  `docs/release/`.


## [0.0.1] — 2026-12-21

First research preview. Earlier version numbers (0.9.0, 1.0.0) were withdrawn.

- Results are stored one folder per experiment (`results/eNN/`). No measured file was changed; `results/README.md`
  maps old paths to new ones and `results/SHA256SUMS` covers every versioned file.
- Added E17 (identifier and weights), E18 and E19 (recorded Qwen3 8B agents), E20 (Netflix's published limiter) and E21
  (`control/guarded_probe.py`, tested on the recorded agents).
- The manuscript is no longer part of the repository. Tables and figures are written to `results/tables` and `results/figures`.
- `make clean` no longer deletes `results/`.
- Security: the gateway's management API (`/control/*`, `/trust/state`) accepts only local requests or an
  `MCPQOS_ADMIN_TOKEN`, and refuses requests sent by web pages from other sites, including DNS rebinding. The
  Research Lab accepts only local requests. Stdio upstreams need `MCPQOS_STDIO_ALLOWLIST`; HTTP upstreams on
  link-local, metadata or private addresses are refused. `mcpqos serve` keeps the reference server and API stub on
  loopback whatever `--host` says. Docker Compose publishes ports on 127.0.0.1 only and reads the database password
  from `.env`; the images run as an unprivileged user.

## Phase 6 — MCP Tasks extension, policy-neutral (2026-10-06)

### New
- **`dataplane/tasks.py`** — task store for `io.modelcontextprotocol/tasks` (SEP-2663). Modes:
  `MCPQOS_TASKS=off` (default; never creates tasks) | `always` (conformance). A task is created
  only when the request itself opts in. Execution reuses the tools/call hot path, so WFQ and
  admission apply unchanged. 128-bit bearer task ids, TTL, bounded store with synchronous
  fallback, cooperative cancel that releases the admission slot.
- **Proxy** — `tasks/get`, `tasks/cancel`, `tasks/update` (rejected: no input flows);
  `tasks/result` / `tasks/list` → 404; `-32021` when a tasks/* request lacks the opt-in;
  `server/discover` advertises the extension.
- **`mcp_protocol.py`** — `Mcp-Name` must equal `params.taskId` for tasks/* methods.
- **`tests/test_tasks.py`** — 17 tests (opt-in invariant, lifecycle, failure, cancel + slot
  release, TTL, validation, legacy isolation, full-store fallback, WFQ parity). 236 total.

### Not included (by design)
- Any congestion- or QoS-driven decision to materialize a task.
- Authenticated per-caller task authorization (no authenticated identity exists yet).

## Phase 5 — MCP 2026-07-28 core, dual-era proxy (2026-10-06)

Protocol migration only: the QoS algorithm (classifier, scheduler, admission, controller,
estimator, optimizer) is byte-identical to Phase 4.

### New
- **`dataplane/mcp_protocol.py`** — `MCPRequestContext` + server validation for the stateless
  2026-07-28 revision: `MCP-Protocol-Version`/`Mcp-Method`/`Mcp-Name` must match the body
  (`-32020`), required `_meta` fields (`-32602`), version negotiation (`-32022`), base64-sentinel
  header decoding, W3C `traceparent` parsing, Origin guard.
- **`/mcp` is dual-era** — modern requests are served statelessly (no session read, minted or
  echoed; `server/discover`; `resultType` + `serverInfo` added; cacheable `tools/list`); the
  legacy `initialize`/session path and header-less calls are unchanged.
- **Trace rows** gain `protocol_era`, `protocol_version`, `trace_id`, `parent_span_id`,
  `reported_client` (additive; legacy rows carry `legacy` + nulls).
- **`tests/test_mcp_protocol.py`** — 37 tests: stateless/sequential/concurrent/restart,
  header-body mismatches, `_meta` validation, discover, clientInfo, traceparent, legacy + mixed
  eras, QoS path parity. 219 tests total.

### Honesty fixes
- Agent identity is documented as **self-reported** everywhere (`X-Agent-Name`,
  `clientInfo.name`); comments claiming bindings stop self-promotion now state the caveat.

### Deferred
- Tasks extension (Phase 2B), `Mcp-Param-*` validation, SSE response streams.

## Phase 4 — Substrate fixes + canonical results (2026-10-06)

Correctness and reproducibility fixes. The default QPC policy is unchanged, so every saved
result remains a valid baseline.

### Fixed
- **`dataplane/scheduler.py`** — cancelled waiters no longer leak admission slots (skipped on
  release / `set_capacity`; a waiter cancelled after hand-over returns its slot).
- **`dataplane/proxy.py`** — upstream failures (timeout/connect/decode) are recorded in the
  telemetry window and trace as `ok=False` and returned as a JSON-RPC error (502) instead of an
  unrecorded bare 500.
- **`control/qpc_controller.py`** — `--no-warm-start` (no load/save of persisted probe state),
  passed by every experiment harness (E7/E9/E11/E14/E15) so reps are independent.
  `--apply-model-caps` opts in to actuating the optimizer's caps (default: logged only, as in all
  published results).
- **`experiments/e9_shift.py`** — run config saved as `phase1_s`/`phase2_s`; it was being
  overwritten by the phase statistics (duplicate dict keys).

### Canonical results
- **F6** and **`paper/tables/evaluation.md`** (E7) now come from the 5-rep runs in `results/reps/e7`
  (mean ± Student-t 95% CI), matching `reps_e7.md`. Interpretation numbers are computed, not typed.
- **`results/`** small artifacts (CSV, `.meta.json`, `.json`, `.md`; ~33 MB) are now versioned;
  raw traces (`*.jsonl`) stay out.
- **README / CLAUDE.md** — E7 table corrected to the rep data. README previously claimed every
  static config fails in mismatch; static c=4 passes (99.8%).

### CI / tests
- CI runs the full unit suite (was `test_trust.py` only). +9 tests (scheduler cancellation,
  proxy failure accounting, warm-start opt-out): 182 total.

## Phase 3 — Novelty Audit (2026-08-08)

### New Files
- **`docs/16-novelty-audit.md`** — Full 10-level novelty audit report: search scope + exact queries,
  neighbour inventory, systems×features matrix, GitHub/products/patents/citation sweeps, top-10
  closest with one-line deltas, per-contribution stress-tests, rejected-claims registry, defended
  novelty statement, and pre-submission action list. Verdict: novelty survives; strongest single-axis
  prior art = RSVP/MBAC probing + US20080301696A1 (2008) black-box capacity estimation (flagged for
  the paper's Related Work).
- **`scripts/arxiv_sweep.py`** — Reproducible arXiv related-work sweep: 10 frozen phrase-quoted
  queries, 2024-01-01 → today, `cat:cs.*` filters, rate-limit/5xx backoff. **Merges** into
  `results/arxiv_sweep.csv` (deduped by arXiv id per query — re-runs never clobber prior hits).
- **`results/arxiv_sweep.csv`** — 224 unique hits on record after the 2026-08-08 pass.

### Modified Files
- **`Makefile`** — Added `novelty` target (re-runs the sweep; points to `docs/16`).

### Audit findings recorded (for the paper, flagged not edited)
- New neighbours to cite: PASTE (arXiv:2603.18897, MSR speculative tool execution + LLM/tool
  co-scheduling), INFRAMIND (2606.11440), Scheduling-the-Unschedulable (2604.06970, black-box LLM
  API scheduling w/ admission), SpecBox (2607.23933), cloud-scale MCP gateway (2607.15593),
  Execution Envelopes (2605.08267).
- Products (Kong/Envoy/Cloudflare/Solo/Microsoft gateways) all do static limits or reactive circuit
  breaking — none does online capacity identification or QoS placement.
- Forward citation closure of HiveMind/AgentRM/CONCUR is entirely at the inference/agent-OS layer.

### Red-team (Level 10) — hostile verdict (2026-08-08)
- **`docs/16-novelty-audit.md` §12** — Completed the red-team from PENDING to a hostile verdict.
  Four adversarial reviewers (classical / adaptive-concurrency / modern agent-MCP / products-patents-GitHub),
  primary sources only. Verdict: **no invalidating hit**; strongest attacks = US20080301696A1 (2008,
  closest single-axis prior art, pre-empted), Envoy MCP-filter + adaptive-concurrency composability
  (reframes claim to "first shipped as a unitary system"), per-pillar patents (US7792025, EP4036729B1,
  US8869148B2). Key evidence: **HiveMind §6 explicitly rejects probing** ("we do not implement slow
  start … or fast recovery"); Netflix/Envoy reactive limiters converge a *limit*, not a *capacity*.
  Three overreaches trimmed (probing is classical; reactive ≠ identifier; HiveMind is a decoy).
- **`docs/16-novelty-audit.md` §13** — Defended statement reworded to "first system to ship as a
  unitary controller…" (consistent with the red-team reframing).
- **`docs/16-novelty-audit.md` §14** — Action list updated with the §12 citation set and red-team
  completion marker.

## Phase 2 — Trust Adversarial Eval, Convergence Proof, Discussion (2025-07-19)

### New Files
- **`experiments/e_adversarial.py`** — Trust layer adversarial evaluation: 7 attack payloads (SQL injection, prompt injection, path traversal, SSH secret path, AWS key exfil, shell injection, URL exfil) against guard and strict enforcement modes. Risk scoring table with honest detection rates and false-positive analysis.
- **`tests/test_optimizer.py`** — 30 unit tests for optimizer (beta sigmoid, water-fill, score, cap_options, solve, search_caps, multi-backend, custom SLOs).
- **`tests/test_probe.py`** — 25 unit tests for _Probe state machine (idle/down/settled/reset/edge cases) + persistence (snapshot roundtrip, restore defaults, save/load, stale/missing/corrupt rejection).

### Modified Files
- **`control/qpc_controller.py`** — Persistent warm start: probe state + `X(cap)` table saved to `~/.mcpqos/probe_state.json` every 5 intervals, warm-starts on restart if <5 min old. State deleted on regime change. Configurable via `QOS_PROBE_SAVE_EVERY`, `QOS_PROBE_MAX_STATE_AGE`, `MCPQOS_STATE_DIR` env vars.
- **`control/qnetwork_model.py`** — Multi-class Reiser-Lavenberg MVA for K tiers sharing a backend. `predict_multiclass()` with iterative fixed-point MVA (converges <10 iterations for K=3). Uniform-demand fast path collapses to single-class.
- **`control/optimizer.py`** — `_predict()` wired to `predict_multiclass`; `search_caps=True` enabled by default for model-driven cap search.
- **`paper/tex/main.tex`** — 
  - New Section 12 (Discussion): what results mean, why MCP tool-serving layer matters, generality beyond MCP, open questions.
  - Proposition 1 (finite-time convergence): probe terminates in O(D·log(C_budget/c*)) steps.
  - Appendix C (Adversarial Evaluation): risk scoring table for 7 attacks, guard vs strict tradeoffs, false-positive analysis, prompt-injection limitation.
  - Limitation #10 updated to reflect adversarial evaluation exists.
  - Trust layer paragraph in §4.6 updated to reference E-adversarial.
  - Related work: Envoy adaptive concurrency citation and positioning.
  - Limitation #7 updated to reflect persistent warm start.
  - Conclusion updated to reference Discussion.
- **`paper/tex/refs.bib`** — Added `envoyadaptive` entry (AIMD-based concurrency limiter).
- **`tests/test_estimator.py`** — Added saturation positive test, regime-change fires test (single-shot z-score).
- **`tests/test_qnetwork.py`** — 7 new multi-class MVA tests (predict_multiclass, uniform demands, mixed demands, convergence, single-tier collapse).
- **`tests/test_scheduler.py`** — Added starvation-free under flood test.
- **`Makefile`** — Added `e-adversarial` target.
- **`CLAUDE.md`** — Updated with all additions: E-adversarial, convergence prop, 173 tests, paper line counts.

### Test Count
- **173 tests** across 7 modules (classifier, scheduler, estimator, qnetwork, trust, optimizer, probe), all passing.
