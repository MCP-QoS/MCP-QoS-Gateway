# Chapter 11 — Statistics & Threats to Validity

> *Latency is heavy-tailed, so the statistics are rank-based. And the honest paper names the ways
> it could be wrong before a reviewer does.*

Chapter 10 quoted confidence intervals and significance stars. This chapter is where they come
from — and, just as importantly, the catalogue of threats to validity the evaluation must
confront. The statistical machinery exists (`analysis/stats.py`); the remaining work (G7) is
running enough reps to populate across-run intervals.

---

## 11.1 Why non-parametric

Latency distributions are **heavy-tailed and non-normal** — a p99 is precisely a statement about
the tail, and the tail is where the mass that breaks SLOs lives. Applying Gaussian tools (a
`mean ± 1.96σ` interval, a t-test on raw latencies) to such data is simply wrong: the mean is
dominated by outliers, and the normality assumption fails. So **everything is rank-based or
resampling-based** ([`analysis/stats.py`](../../analysis/stats.py)):

| Quantity | Method | Why |
|---|---|---|
| p99 / p50 interval | **bootstrap percentile CI** | no distributional assumption; resamples the empirical tail |
| mean interval | bootstrap mean CI | robust to skew |
| SLO compliance (a proportion) | **Wilson score CI** | correct for proportions near 0/1 and small `n` (where normal-approx fails) |
| across-rep aggregate | **Student-t CI** | few reps (3–5), unknown variance — t is the right small-sample interval on the *rep means* |
| policy A vs B difference | **Mann–Whitney U** | rank test; no normality; robust to the tail |
| effect size | **Cliff's δ** (+ magnitude) | how *often* A < B, not by how much — interpretable, scale-free |
| model / sim accuracy | **MAPE** | the gate metric (≤ 20%) |

**Reading the two effect measures together.** Mann–Whitney U gives a p-value (`*` p<0.05, `**`
p<0.01, `***` p<0.001) — *is* there a difference; Cliff's δ gives magnitude (negligible/small/
medium/large) — *how big*. Both are needed: with large samples a trivial difference is
"significant," so δ guards against over-reading a star. In Chapter 10's E4 table, interactive
improvement is `*** (δ=−0.46, medium)` — significant *and* materially large; batch is `ns
(δ=+0.03)` — no meaningful difference, honestly labelled rather than spun.

## 11.2 Within-run vs. across-run intervals (the G7 gap)

The CIs in Chapter 10 are **bootstrap intervals over the calls within a single run** — they
quantify sampling noise *inside* one experiment. They do **not** capture run-to-run variability
(a cold cache, a noisy neighbour on the test machine, scheduler jitter). For a thesis-grade claim
you need **across-run** intervals: repeat each experiment `k` times and put a Student-t interval on
the *per-run summary statistics*.

That is exactly what `experiments/repeat.py` does ([Chapter 9](09-methodology.md)): it wraps the
gate scripts, **randomizes policy order per rep** (killing residual order effects), snapshots each
rep under `results/e<NN>/reps/`, and aggregates to **mean ± Student-t 95% CI** over reps. The *run*
phase needs the testbed (Postgres + free ports); the *aggregate* phase runs anywhere. **This is
the one substantive piece of G7 that remains**: run 5–10 reps and report across-run CIs. The
statistics primitives, the runner, and the report generator all exist — only the compute-time on
the rig is outstanding.

## 11.3 Threats to validity

An honest evaluation enumerates how it could be wrong. Four categories, with the mitigation the
project already applies and the residual risk.

**Internal validity — is the *cause* what we claim?**
- *Fixed-order state confound.* Running policies in sequence lets the last inherit degraded state
  (bloated tables, warm caches). **Mitigation:** fresh backend per policy + randomized order
  across reps (Chapter 9). *Residual:* the shared physical machine can still drift over a long run
  — bounded by reps.
- *Warmup transient crediting.* Including warmup would inflate QPC's p99 (probing). **Mitigation:**
  uniform post-warmup windowing. *Residual:* the choice of `warmup_s` itself — kept identical
  across policies so it can't bias the comparison.

**Construct validity — do the metrics measure what matters?**
- *Compliance gaming.* A policy could "return fast" by failing. **Mitigation:** compliance =
  succeeded *and* within target. *Residual:* the SLO thresholds (150/500/2000 ms) are chosen, not
  derived — but they are fixed across all policies.
- *Objective `J` as a summary.* `J` can hide a per-tier tradeoff (the mismatch case). **Mitigation:**
  always report per-tier p99 + compliance *alongside* `J` (Chapter 10). *Residual:* `J`'s weights
  `v_π` encode a value judgement — stated explicitly in the SLO book.

**External validity — does it generalize?**
- *Synthetic server.* E1–E9 use the reference server. **Mitigation:** **E11** fronts the *official*
  filesystem/postgres MCP servers on a real Postgres, reproducing the ~8× gain. *Residual:* not a
  live agent *framework* — deferred (no keys; live agents aren't reproducible for a p99 table).
- *Single machine.* No real multi-node cluster. **Mitigation:** the calibrated twin extends to 2000
  agents / federation (validated to 5.5%). *Residual:* the twin is a model, honestly flagged where
  constant-`S` breaks; real k8s multi-node is future work (P7).

**Statistical & model validity.**
- *Within-run CIs only* — addressed by the reps above (G7).
- *Constant-`S` over-prediction* in under-saturated/cache-warming regimes (Chapters 6, 8, 10) —
  documented; the model is trusted only in the bottleneck-dominated regime.
- *Single-class water-fill* mis-ranks counterfactual weight/cap settings on a saturated closed
  loop (Chapter 7) — which is *why* weight/cap search is gated off and the mismatch-`J` loss
  occurs; the multi-class closed-network model (P6) is the fix, and it is scoped, not hand-waved.

## 11.4 What a reviewer will accept, and what remains

The evaluation is structured so the surviving claim is small and solid: **a controller that
identifies backend concurrency online and holds interactive SLOs under multi-agent load and
capacity shift, validated by a calibrated model + twin, on synthetic *and* real MCP servers.** The
non-parametric statistics, the honest per-tier reporting, the E11 external validity, and the
explicit limitations are what make that claim defensible.

Remaining for G7 / P8: (1) run 5–10 reps for across-run CIs (runner ready); (2) scope every
"first/novel" claim to the precise combination of Chapter 3 (HiveMind/AgentRM/CONCUR are
concurrent work); (3) confirm the artifact reproduces end to end (`make paper`). None of these
require new mechanisms — they are execution and writing.

---

## Key takeaways

- Latencies are heavy-tailed ⇒ **everything is non-parametric**: bootstrap CIs, Wilson proportion
  CIs, Mann–Whitney U, Cliff's δ, Student-t for reps, MAPE for model/sim.
- Report **significance *and* effect size** together (a `***` with `δ` magnitude) so large-`n`
  triviality isn't over-read.
- Chapter 10's CIs are **within-run**; the remaining G7 work is **across-run** reps via
  `experiments/repeat.py` (built; needs testbed time).
- Threats are enumerated and mitigated: order confound (fresh backend + randomization), warmup
  (uniform windowing), compliance gaming (success-and-timely), synthetic server (**E11**), single
  machine (the calibrated **twin**), and the model limits (constant-`S`, single-class water-fill),
  each stated rather than hidden.
- The surviving claim is deliberately narrow and solid: **adaptation without foreknowledge,
  validated on real MCP servers.**

## Design decisions

| Decision | Why | Alternative rejected |
|---|---|---|
| Non-parametric throughout | latency is heavy-tailed; normality fails | mean ± σ / t-test on raw latencies |
| Wilson CI for compliance | correct near 0/1 and small `n` | normal-approx proportion CI |
| Report U *and* Cliff's δ | separate existence from magnitude | p-value only (over-reads triviality) |
| Randomized-order multi-rep runner | across-run CIs, no order bias | single run + within-run CIs only |
| Enumerate threats explicitly | reviewer credibility; honest scope | claim generality, hope no one asks |

## References

- Mann & Whitney (1947); Cliff, *Dominance statistics* (1993); Wilson (1927); Efron & Tibshirani,
  *An Introduction to the Bootstrap* (1993).
- Non-parametric rigor implementation: [`analysis/stats.py`](../../analysis/stats.py).

## Links to the implementation

- Statistics primitives — [`analysis/stats.py`](../../analysis/stats.py)
- Report generator (the evaluation table) — [`analysis/report.py`](../../analysis/report.py)
- Multi-rep runner (G7) — [`experiments/repeat.py`](../../experiments/repeat.py)

---

*End of Volume III. Volume IV covers the Research Lab, deployment and operations, and the road
ahead — related work, limitations, and open problems.*
