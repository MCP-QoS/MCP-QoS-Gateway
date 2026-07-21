# 10 — Roadmap

The critical path (CP) is the must-have thesis: testbed + model + controller + payload-semantic
data plane + simulator calibration. Stretch (S) adds full learning, federation, isolation, and
large sweeps. This chapter tracks phases, gate status, risks, and what comes next.

## Phase plan and status

| Phase | Scope | Deliverable | Gate | Status |
|---|---|---|---|---|
| **P0** Setup & spec | k8s/Compose skeleton; stateless round-trip | stack boots | **G0** | ✅ done |
| **P1** Characterization (CP) | decomposer, load gen, ≥3 servers, shared backend; E1 | reproduce known ranges | **G1** | ◑ real cliff shown; multi-impl pending |
| **P2** Data-plane proxy + CN2 (CP) | classifier/cost/effect, token bucket, backend admission; E3, E4 | cost-model report | **G2** | ✅ done (overhead 0.35 ms) |
| **P3** Queueing model (CP) | MVA solver, parameterize from E1; E2, E5 | model error term; knee | **G3** | ✅ done (MAPE 7.4%) |
| **P4** QPC controller (CP, headline) | estimator + QPC + optimizer + actuator; E6/E7 | controller vs static | **G4** | ✅ done (ties in cliff; uniquely protects interactive in mismatch) |
| **P5** Simulator (CP) | SimPy twin, calibrate to testbed; E8 | sim-vs-testbed validation | **G5** | ✅ done (MAPE 5.5%) |
| **P6** Learning under shift (S) | shift generator; QPC vs static; E9 | convergence/adaptation | **G6** | ✅ done (QPC holds SLO across a capacity shift; static drops it) |
| **P7** Scale/federation/isolation (S) | large sweeps, multi-backend, cross-tenant | isolation findings | — | ◑ partial (in the validated simulator's sweeps, P5) |
| **P8** Write-up + artifact (CP) | thesis + paper; Helm artifact; scoop-check re-run | thesis draft + repo | **G7** | ⏳ submission |

The thesis is **complete at P5 + P8**; P6–P7 are stretch. See the plan §11 for the full table
and the Gantt.

## Gate ledger

`G0` stateless round-trip ✅ · `G1` reproduce known characterization ◑ (real cliff shown,
multi-impl pending) · `G2` proxy overhead < 5 ms ✅ (0.35 ms) · `G3` queueing-model error ≤
target ✅ (MAPE 7.4%) · `G4` controller ≥ best static in ≥1 regime ✅ (ties in cliff; uniquely
protects interactive in mismatch) · `G5` simulator within error ✅ (MAPE 5.5%) · `G6` QPC holds
SLO under shift where static drops ✅ · `G7` stats cited + "first" scoped + scoop-check re-run +
artifact reproduces ⏳.

## Phase 5 — the simulator (Gate G5) — DONE

A **SimPy discrete-event twin** of the exact topology (closed-loop agents → proxy WFQ +
per-backend admission → backend pool), driven by the same workload profiles. Calibrated by
fitting service time + spread to the uncontended testbed point and **validated** to the real
backend within **MAPE 5.5%** (Gate G5, ≤ 20%); the DES engine also reproduces analytical MVA at
0.6%. Once validated it sweeps regimes the physical rig can't reach: interactive SLO to 2000
agents, bottleneck migration across backends, noisy-neighbour isolation. Full write-up in
[11 — Simulator](11-simulator.md).

## Phase 6 — learning under distribution shift (Gate G6, stretch) — DONE

Injects a mid-run **capacity shift** (the resizable API stub drops its concurrency) and compares
QPC against a static config frozen at the pre-shift optimum. QPC re-identifies the new capacity
(cap 8 → 2) and holds the interactive SLO at 99% where the static config collapses to 5% — **Gate
G6 PASS**. Built on the change-point machinery already in the estimator; this phase also fixed a
latent Start-time-Fair-Queuing virtual-time bug in the real WFQ scheduler that the heavier
workload exposed. Full write-up in [12 — Learning Under Shift](12-learning-under-shift.md). The
contextual-bandit comparison the plan lists as optional is left as future work.

## What's next: Phase 8 — write-up + artifact (Gate G7)

The critical path is complete (P0–P5) and both stretch demonstrations (P6 shift, P7 sweeps via
the simulator) are in place. The **paper pipeline is now built** — figures and statistics are
generated from saved `results/` with `make paper` (see
[07 — Experiments & Gates](07-experiments-and-gates.md#paper-artifacts)):

- `analysis/stats.py` — bootstrap CIs, Mann–Whitney U, Cliff's δ, Wilson/t CIs, MAPE.
- `analysis/figures.py` → `paper/figures/*.{pdf,png}` (6 publication figures, measured/post-warmup
  windows matching the gates).
- `analysis/report.py` → `paper/tables/evaluation.md` (per-policy p99 + CIs, compliance, objective J).
- `experiments/repeat.py` — the multi-rep runner + aggregator (randomized policy order per rep →
  mean ± t-CI); the *run* phase needs the testbed.

What remains for submission:
1. **Statistics reps** — run `experiments/repeat.py --exp e7 --reps 5` and `--exp e9 --reps 5`
   on the testbed for across-run CIs, then `make paper`.
2. **The paper/thesis** — no `.tex` yet; figures + `evaluation.md` are ready to drop in.
3. **Related Work + scoop-check** — a first sweep is done (2025–2026: HiveMind, AgentRM, CONCUR,
   SLOs-Serve, HexAGenT, Aequitas, FairBatching); see [14 — Related Work](14-related-work.md) for
   the neighbourhood, the precise defensible delta, and the required **HiveMind head-to-head**.
   Re-run right before submission.
4. **Artifact** — Helm/Docker packaging; the repo already reproduces figures/tables via `make paper`.

Open modeling item: the single-class placement-model gap (the multi-class closed-network model
that lets `optimizer.solve(search_caps=True)` switch on). Deferred, non-blocking. **Semantic
elision** (a third QoS lever using MCP effect semantics) is scoped as future work / Paper 2 —
see [14 — Related Work](14-related-work.md#semantic-elision--deferred-future-work--paper-2).

## Known limitations (carried forward honestly)

| # | Limitation | Where addressed |
|---|---|---|
| Single-class placement model | Water-fill predictor scores interactive protection but not the volume tiers' gain from a larger gate → model-driven cap search over-throttles them | **P6** multi-class closed-network model; `optimizer.solve(search_caps=True)` ready to switch on |
| Constant-S queueing model | Overpredicts in the under-saturated + cache-warming regime | holds when the backend is the bottleneck; report + correction factor |
| Single backend types | Postgres pool + API stub only | **P7** federation / multi-backend |
| Synthetic latencies for LLM | Inference modeled as delay/cost, no GPU | future work: real GPU-layer arm |
| Client header requirement | Tier from `X-Agent-Tier` (with call-rate fallback) | CN4 dynamic tiering |
| Single-rep experiments | Fresh-backend isolation, but not yet 3–5 reps w/ CIs | **P8** full stats (Mann–Whitney U, bootstrap CIs, Cliff's δ) |
| Fixed K (no scale-out) locally | Scale-out is a k8s concern, modeled with delay | **P7** cluster deployment |

## Risk register (abridged; full version in the plan §13)

| Risk | Mitigation |
|---|---|
| Scope: "all four axes" overruns | CP/stretch split; thesis complete at P5 + P8 |
| Proxy overhead > 5 ms | G2 → Go/Rust hot path (not needed: 0.35 ms) |
| Queueing model error too high | report + empirical correction; model still frames the controller (not needed: 7.4%) |
| QPC unstable / oscillates placement | hysteresis + min dwell + safe static fallback (implemented) |
| Placement gain marginal vs static | **designed-in**: reframe as *when placement is trivial*; attribution + model still stand (this is the mismatch-regime finding) |
| Scooped by an unseen paper | pre-submission scoop-check; claims hedged; measurement is the fallback value |

## Discipline (why no single outcome sinks the thesis)

- If the controller **beats** static, C-A wins.
- If static **wins** on aggregate, the *attribution + model + contention-migration* (C-B / CN1 /
  CN3) are the finding — and the controller still uniquely protects the latency-critical tier.
- The **simulator and testbed** are contributions regardless.

This is why the G4 result is framed as it is: QPC ties the best static where placement is easy
and uniquely protects interactive where it is hard, and the honest aggregate-J limitation is a
documented, designed-for outcome pointing at the P6 model.

## Thesis chapters (plan §16)

1 Introduction · 2 Background (MCP, stateless spec, QoS/queueing, MPC) · 3 Related Work · 4
System Model & Problem Formulation · 5 Design (data plane + control plane + simulator) · 6
Implementation · 7 Evaluation (E1–E9, F1–F9) · 8 Discussion & Limitations · 9 Conclusion &
Future Work.
