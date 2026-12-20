# 24 — E20: Deployment Length and a Production Limiter (DRAFT, not frozen)

**Drafted 2026-12-20. No E20 data exist.** E7, E17 and the first E19 and E18 results are known. Freeze this
file (date and hash) before the first counted run; later changes only by numbered amendment.

**Questions.** (a) How long must a deployment run before the start-up search is repaid? (b) Does the
comparison of E17 hold against a limiter used in production, at the same weights?

**Workload.** E17's agents, tools and targets, unchanged. Both regimes: PostgreSQL pool 8 and pool 1.
Every policy uses weights 8/5/1 and every controller starts at cap 32.

**Policies.**
1. fixed cap 4 (cautious); 2. fixed cap 8 (natural guess); 3. fixed cap at the true pool (reference)
4. Netflix `concurrency-limits` 0.5.4, class `Gradient2Limit`, the published Java library run in a small
   sidecar that receives each completed database call (latency, calls in flight) and returns the cap.
   Two settings, because the library's default minimum limit is 20, above both true limits:
   4a. library defaults (minimum 20, maximum 200, smoothing 0.2, tolerance 1.5, long window 600), start 32;
   4b. the same with minimum 1 and maximum 32, the range QPC may use
5. QPC as published
6. improved probe: whichever variant E16 stage 1 selects by its own rule (docs/21 §7). If E16 selects none
   (outcome C), coarse-then-bisect (V1) runs and is labelled as not validated

**Runs.** One 300 s run per policy, regime and repetition; 5 repetitions, shuffled within repetition, fresh
stack per run: 70 runs, about 6.5 hours. Shorter deployments are the first 30, 60 and 120 s of the same runs,
so durations within a run are dependent and are read as a curve, not as separate experiments.

**Measures.** Cumulative from t = 0, no warm-up removed: interactive compliance at 150 ms, interactive p99,
batch and background compliance, completed database calls per second, settled cap. Gateway queue length by tier.

**Primary contrast.** Mismatch regime, whole 300 s, interactive compliance, QPC as published − Gradient2 (4b),
paired by repetition, Student-t 95% interval. If it includes zero, the paper says that no difference was shown
over a five-minute deployment.

**Secondary, unadjusted.** QPC − each other policy at 30, 60, 120 and 300 s; improved probe − QPC; the first
second after which cumulative compliance stays at or above 99%, or "not reached".

**Why 4b is primary.** The default cannot reach either true limit, so beating it would show little. 4a is
reported beside it because it is what a user gets without tuning.

**Provenance.** `com.netflix.concurrency-limits:concurrency-limits-core:0.5.4` from Maven Central, SHA-1 checked,
download approved by the author on 2026-12-20. **Open before freezing:** a Java runtime is still to be installed.

**Limits.** One machine; five repetitions; a run of 300 s says nothing about hours-long drift.
