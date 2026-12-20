# 25 — E21: Guarded Probe on Recorded Agent Traffic

**Written 2026-12-20, before any run of this comparison.** Four rounds of tuning and a sweep of fixed caps precede it
(`results/e21/development`); they used the same recordings, other seeds, and are not evidence.

**Question.** E19 (docs/23) showed that QPC's probe helps 160 recorded Qwen3 8B agents but harms 80, and that a fixed
cap of 8 beats it. Does the guarded probe (`control/guarded_probe.py`) protect the light agents without that harm?

**Policies.** `none`, `cap8_tiered`, `grad_tiered`, `qpc_tiered`, `guard_tiered`. Weights 8/5/1 where QoS is on.
The controllers start at cap 32 and are not told the pool size (10). QPC and the gradient limiter are unchanged.

**Recorded workload.** Recordings, servers, tiers and replay rule of E19. 160 agents: six repetitions; 80 agents:
three. 45 runs, order shuffled, seed 21, fresh gateway per run. Each run lasts 180 s; the steady window starts at 80 s,
because the guarded probe's first search took up to 77 s in tuning. Full-run numbers (0 to 180 s) are always reported too.

**Scripted workload.** E17's two regimes (docs/22), `qpc_tiered` and `guard_tiered`, three repetitions, same timing and seed.

**Primary contrast.** 160 recorded agents, steady window, share of the light agents' database calls answered within
150 ms, `guard_tiered` − `none`, paired by repetition, Student-t 95% interval.

**Harm check.** The same measure at 80 agents, `guard_tiered` − `none`. With three runs, an interval that includes zero
does not show the absence of harm; the estimate and interval are reported as they are.

**Secondary, unadjusted.** Guarded − each other policy; light p99; heavy p50, p99 and calls completed per second;
full-run versions; the cap paths; the scripted regimes.

**Rules.** Settings, number of runs and analysis (`experiments/agent_trace/e21_analyze.py`) are fixed. No run is excluded
for its outcome. The result is reported whichever way it falls. A lost call counts as a miss. An interrupted run is
repeated from its start and its files are kept. `results/e21/plan.sha256` fixes this file and the code.

**Known limits.** One machine and one model. Replayed agents do not react to delay. The probe was tuned on these
recordings, so this tests new agent mixes and orders, not new tasks. A cap of 8 was known to be good from the sweep.
The analysis shares no tuning data, but the comparison is not independent of the workload's design.

---

## Results (2026-12-20; added after the runs, the plan above is unchanged)

All 57 runs finished; `results/e21/plan.sha256` covers the plan as it stood before the first run, so this file no
longer matches its line. Code checksums matched at the end. Four calls were lost (none_n160_r2: 2, none_n160_r4: 1,
qpc_tiered_n160_r1: 1) and count as misses. Regenerate:
`python -m experiments.agent_trace.e21_analyze results/e21/qwen results/e21/scripted`.

**Primary.** Guarded − none at 160 agents, steady window: **+49.0 ± 19.7 points**. Full run: +38.2 ± 24.5.

**Harm check.** Guarded − none at 80 agents: −0.8 ± 2.9 points (three runs).

| Light calls in 150 ms (%), steady | none | cap 8 | gradient | QPC | guarded |
|---|---|---|---|---|---|
| 80 agents | 100 ± 0 | 100 ± 0 | 99.0 ± 1.1 | 83.6 ± 19.9 | 99.2 ± 2.9 |
| 160 agents | 26.3 ± 15.9 | 85.9 ± 2.1 | 81.7 ± 8.8 | 40.1 ± 23.8 | 75.3 ± 7.8 |

**Secondary at 160 agents.** Guarded − QPC +35.2 ± 24.8; guarded − cap 8 −10.6 ± 8.0; guarded − gradient −6.3 ± 13.9.

**Not planned.** (a) The first six runs were slower than the later ones, cause unknown. Without any pair that contains
one of them, guarded − none is +45.7 ± 23.0 (four pairs). (b) While the guarded probe held its chosen cap, 82.9 ± 8.8 %
of light calls were in time; while it tested another cap, 59.1 ± 12.1 %. (c) macOS thermal pressure was logged from
17:35: "heavy" in 92 of 232 samples, "moderate" in 130, "nominal" in 10 (`results/e21/thermal.log`). The laptop has no fan.
