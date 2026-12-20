# 22 — E17: Separating the Capacity Identifier from the Tier Weights

**Written 2026-12-20, before any E17 data.** Not part of E16 (docs/21), which is unchanged.

**Problem.** In E7, QPC ran with tier weights 8/5/1 and the gradient limiter with 1/1/1. QPC's lower
interactive tail in the mismatch regime therefore cannot be attributed to capacity identification.

**Design.** {QPC, gradient limiter} × {tiered 8/5/1, equal 1/1/1}, plus a static cap equal to the true
pool (tiered weights) as a foreknowledge reference. Regimes: cliff (pool 8) and mismatch (pool 1).
Five repetitions, fresh stack per run, order shuffled with seed 17. Workload, 18 s warm-up, 25 s
measurement and scoring are E7's. 50 runs.

**Primary contrast.** Mismatch regime, steady-state interactive p99, QPC − gradient **at tiered
weights**, paired by repetition, Student-t 95% CI.
- CI entirely below 0: identification lowers the tail beyond what weights explain.
- Otherwise: the paper withdraws the claim that probing beats an adaptive limiter.

**Also reported, descriptively:** the same contrast at equal weights, the weight effect per
identifier, both regimes, both windows (steady ≥ 18 s; full run), batch compliance, and QPC's settled
PostgreSQL cap in every run. n is fixed; no run is excluded for its outcome.

**Known limits.** The gradient limiter manages PostgreSQL only and holds the API cap at 8, that
stub's true capacity, as in E7. Single machine; in-house limiter, not a production one.

---

## Results (2026-12-20, added after all 50 runs; text above unchanged)

All 50 runs completed and are included. Full tables: `results/e17/summary.md`.

- **Primary contrast met:** mismatch, steady-state p99, QPC − gradient at tiered weights = −65 ± 33 ms.
  At equal weights: −51 ± 33 ms. QPC's own weight effect: −0.4 ± 12.7 ms.
- **Cliff:** no contrast resolved.
- **Full run:** the advantage disappears (+88 ± 109 ms tiered; +150 ± 63 ms equal).
- **Settled cap, pool 8:** tiered 8, 8, 8, 2, 8; equal 8, 2, 2, 2, 8. The published E7 repetitions settled
  at 8, 1, 2, 8, 8 (`results/qpc_log_cliff.jsonl`, matched by run time). Cause not isolated.
- **Throughput cost (post hoc, not in the plan):** 207 vs 355 PostgreSQL calls/s at caps 2 vs 8.
