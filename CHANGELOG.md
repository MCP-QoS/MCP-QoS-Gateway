# Changelog

All notable changes to MCP-QoS are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/), and versions aim for
[Semantic Versioning](https://semver.org/).

## [1.0.0] — 2026-07-12
### Added
- **`mcpqos` CLI** (`doctor` / `serve` / `benchmark` / `lab`) — a stdlib-only console entry
  point that runs the runtime (reference server + proxy + QPC controller) and reproduces
  experiments end to end.
- **Docker**: root `Dockerfile` (defaults to `mcpqos serve`) + a clean `docker compose up`
  (runtime + Postgres; observability behind a `--profile observability`).
- **PyPI packaging**: the runtime + CLI ship as the `mcp-qos` wheel (`pip install mcp-qos`);
  `benchmark`/`lab` degrade gracefully to a "clone the repo" hint when the research trees are
  absent. A tag-triggered `release.yml` builds and publishes via PyPI trusted publishing (OIDC).
- CI now byte-compiles and smoke-tests the CLI.
- `RELEASE_NOTES_v1.0.0.md`.

## [Unreleased]
### Added
- Open-source release scaffolding: README overhaul, `LICENSE` (MIT), `CONTRIBUTING.md`,
  `CODE_OF_CONDUCT.md`, `SECURITY.md`, `ROADMAP.md`, `CITATION.cff`, `pyproject.toml`.
- Architecture diagram (`assets/architecture.svg`) and result figures in `assets/figures/`.
- **E15** — blind capacity identification on a rate-limited API backend (second backend family):
  the sweep recovers the true concurrency; the coarse-grid probe settles one step above; the
  interactive SLO holds in every run.
- **E14** — bursty background-flood experiment (matches the motivating scenario).
- **E13** — mechanism ablation with an opaque-limiter baseline.
- Adaptive concurrency-limiter baseline (Netflix-Gradient2 / AIMD stand-in) for RQ4/RQ8.
- Multi-rep runners and aggregators (`repeat.py`, `agg_rq7.py`, `agg_e15.py`) with Student-t CIs.
- New figure generators: stability (D4), RQ3, burst, latency-distribution box, scale heatmap.

### Changed
- Evaluation now reports across-run confidence intervals as the primary evidence; single-run
  figures are labelled as such.
- Honest scoping: capacity identification is grid-bounded (can under- or over-estimate); the
  paper reports this and interactive safety rests on WFQ + the SLO margin.

## [0.9.0] — 2026-07-11
- First public open-source release. Data plane, control plane (QPC), calibrated digital twin,
  Research Lab, and the reproducible paper pipeline. Gates G0–G6 PASS.
