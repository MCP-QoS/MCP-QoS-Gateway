# Chapter 9 — Methodology, Gates, and Workload

> *A result is only as trustworthy as the harness that produced it. This chapter is the
> harness: the gates that define "done," the experiments that test them, and the methodological
> guards that keep the comparison honest.*

Volumes I–II built the system. Volume III is the evidence. Before the numbers (Chapter 10), this
chapter fixes *how* they are produced — the gate ledger, the experiment-to-research-question map,
the workload, and the four methodological decisions that separate a defensible measurement from a
misleading one.

---

## 9.1 The gate ledger: what "done" means

Development proceeds in phases (P0–P8), each ending at a **Go/No-Go gate** with a pass/fail
criterion. This is how the project avoids the trap of "it feels like it works." Current state:

| Gate | Criterion | Status | Evidence |
|---|---|---|---|
| **G0** | stateless round-trip works + a trace row is written | ✅ PASS | `make smoke` |
| **G1** | reproduce the degradation / the cliff | ◑ real cliff shown; multi-impl pending | E1 |
| **G2** | proxy overhead < 5 ms p99 | ✅ **PASS (0.35 ms)** | E3 / decomposition |
| **G3** | queueing-model error ≤ 20% | ✅ **PASS (MAPE 7.4%)** | E6 |
| **G4** | controller ≥ best static in ≥ 1 regime | ✅ **PASS** | E7 |
| **G5** | simulator error ≤ 20% | ✅ **PASS (MAPE 5.5%, engine 0.6%)** | E8 |
| **G6** | controller holds SLO under a capacity shift where static fails | ✅ **PASS** | E9 |
| **G7** | stats (reps, MWU, bootstrap CIs, Cliff's δ) + "first" scoped + artifact reproduces | ⏳ **PENDING** | P8 |

Six of seven pass. G1 is *partial* by choice — the real cliff is demonstrated, but reproducing it
across multiple independent MCP implementations is deferred. G7 is the remaining critical path:
the statistical machinery *exists* (Chapter 11), only the multi-rep runs on the testbed remain.

## 9.2 The experiment map

Each experiment targets a research question and a contribution (the C-A…C-E labels of Chapter 2):

| Exp | RQ / Contribution | What it shows | Figure |
|---|---|---|---|
| **E1** | RQ1 / CN5 | the p99 latency cliff vs. concurrent agents | F1, F2 |
| **E3** | gate | proxy overhead under idle queue | T1 |
| **E4** | RQ4 / C-C | payload-semantic WFQ + admission protects interactive under the cliff | F4 |
| **E6** | RQ2 / C-B | the queueing model predicts `R(N)` and the knee vs. the real backend | F3, F5 |
| **E7** | RQ3 / C-A | **QPC vs. static placement across regimes (headline)** | F6 |
| **E8** | RQ7 / C-E | simulator calibrated + validated, then large-scale sweeps | F8, F9 |
| **E9** | RQ6 / C-D | QPC vs. static across a mid-run capacity shift | F7 |
| **E11** | external validity | QoS in front of *real* off-the-shelf MCP servers | F10 |
| **E12** | external validity / C-A | QPC identifies the real server's *own* undisclosed pool blind | F11 |
| **E13** | RQ8 / C-A,C-C | mechanism ablation + opaque-limiter baseline: which parts carry the result | ablation |

The logical arc: **E1** establishes the problem, **E4** shows the mechanism works, **E6** shows we
can *model* it, **E7** shows the controller *adapts* it, **E8** shows it *scales*, **E9** shows it
*survives shift*, **E11** shows it works on *real* MCP infrastructure, **E12** shows it *identifies a
real server's capacity blind*, and **E13** *attributes* the protection to admission and shows an
opaque limiter matches it given the cap — so the edge is online identification. Each is a link in a
chain from "there is a problem" to "the controller solves it without foreknowledge, at scale, on real
servers."

## 9.3 The workload

All measured experiments use the closed-loop, mixed-tier workload of Chapter 2:

- **Three tiers** — interactive / batch / background — each an agent population with a tool mix
  and think time drawn from `load_generator/profiles.py`. Interactive issues light, latency-
  critical calls; background floods.
- **One OS process per agent** (`load_generator/mp_runner.py`). This is non-negotiable for
  measurement: a single asyncio loop bottlenecks the *client* long before the backend, hiding the
  real contention. (The lab canvas uses the single-loop `lab/loadgen.py`, but only at rates far
  below the client's own knee.)
- **Duration-based load, not a fixed call count.** A fixed calls-per-agent burst lets batch drain
  in the first second so the tiers never actually compete; a sustained duration keeps them
  contending for the whole measured window — which is the point.
- **The reference server + real Postgres** (Chapter 1) provides genuine bounded-pool contention;
  E11 swaps in the official filesystem/postgres MCP servers.

## 9.4 Four methodological guards (each one earned)

These are the decisions that make the comparison honest. Each exists because its absence produced
a wrong number at some point.

**1. Warmup is excluded from every metric, uniformly.** Each run's `.meta.json` carries
`warmup_s`; reported p99/compliance/objective use only `t_rel_s ≥ warmup_s`. This matters *most*
for QPC: its probing transient (sweeping the cap to identify `c`) inflates early p99. Including
warmup makes cliff-regime QPC look like ~333 ms instead of the real ~124 ms — an artifact of
convergence, not steady-state behaviour. The exclusion is applied **identically to every policy**
(baseline included), so it cannot favor QPC — it removes a transient all policies have. The figure
and report pipeline already filter; §9.5 warns against regressing this.

**2. Fresh backend per policy.** Each policy in E7 runs against a *fresh* server process and a
*truncated* write table. Without this, the last policy inherits the degraded state (bloated
tables, warm/cold caches) the earlier policies left — a fixed-order confound that would credit or
penalize a policy for its position in the sequence, not its behaviour.

**3. Compliance is success-*and*-timely.** A call counts as compliant only if it *succeeded
within* the SLO target. A timed-out or errored call is not compliant no matter how fast it
"returned." This prevents a policy from gaming compliance by failing fast.

**4. Randomized policy order across reps.** The multi-rep runner (`experiments/repeat.py`)
randomizes policy order per rep, so any residual order effect averages out across reps rather than
biasing one policy. (This is the G7 machinery — built, pending the runs.)

## 9.5 Reproducibility contract

The project's governing rule: **everything the paper cites is regenerated from saved data — no
screenshots, no hand-typed numbers.** Concretely:

- Every experiment writes CSV + `.meta.json` to `results/` (gitignored).
- `make paper` rebuilds **all** figures (`paper/figures/*.{pdf,png}`) and the statistics table
  (`paper/tables/evaluation.md`) from those CSVs. `make figures` / `make stats` are the sub-steps.
- The controller writes a per-interval decision log (`results/qpc_log_<regime>.jsonl`) that
  explains every placement move — the audit trail behind the shift timeline.

⚠️ **Do not regress the warmup filter.** `analysis/figures.py` and `analysis/report.py` both
window to `t_rel_s ≥ warmup_s`. A well-meaning "just plot everything" change would silently
reintroduce the probing transient into QPC's p99 and make the honest result look worse than it is.
This is the single most important invariant in the analysis pipeline.

---

## Key takeaways

- Development is gated: **G0–G6 PASS**, G7 (statistics + reproducible artifact) is the remaining
  critical path. G1 is partial by design (real cliff shown; multi-implementation deferred).
- The experiments form a **chain**: problem (E1) → mechanism (E4) → model (E6) → adaptation (E7)
  → scale (E8) → shift (E9) → real servers (E11).
- The workload is **closed-loop, mixed-tier, one-process-per-agent, duration-based** — each choice
  needed to expose real contention.
- Four honest guards: **exclude warmup uniformly**, **fresh backend per policy**, **compliance =
  success-and-timely**, **randomized policy order**. Each was earned by a wrong number.
- **Everything paper-facing is regenerated** from saved `results/`; the warmup filter is the
  invariant not to break.

## Design decisions

| Decision | Why | Alternative rejected |
|---|---|---|
| Gate every phase | avoids "feels like it works" | ship on vibes |
| Exclude warmup uniformly | removes the probing transient fairly | include it (unfairly inflates QPC) / exclude only for QPC (biased) |
| Fresh backend per policy | kills the fixed-order state confound | reuse one backend (last policy inherits degraded state) |
| Duration-based load | tiers actually compete for the window | fixed call count (batch drains before contention) |
| Regenerate all artifacts | no hand-typed numbers to drift | paste numbers into the paper |

## References

- Project experiment/gate reference: [`docs/07-experiments-and-gates.md`](../../docs/07-experiments-and-gates.md).
- The full P0–P8 / G0–G7 plan: [`MCP-QoS_Implementation_Plan.md`](../../MCP-QoS_Implementation_Plan.md).

## Links to the implementation

- Gate scripts — [`scripts/`](../../scripts/) (`smoke_test.py`, `validate_model.sh`, `run_e7.sh`, `run_e9.sh`, `run_e11.sh`)
- Experiment harnesses — [`experiments/`](../../experiments/) (`e6…`, `e7…`, `e8…`, `e9…`, `e11…`, `repeat.py`)
- Multi-process load generator — [`load_generator/mp_runner.py`](../../load_generator/mp_runner.py)

---

*Next: Chapter 10 — the results. Every experiment's numbers, read honestly, including exactly
where QPC does not dominate.*
