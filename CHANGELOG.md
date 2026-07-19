# Changelog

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
