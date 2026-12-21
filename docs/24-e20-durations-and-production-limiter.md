# 24 — E20: Netflix's Limiter on Recorded Agent Traffic, Five-Minute Runs

**Written 2026-12-20, before any counted run.** It replaces an unfrozen draft of the same day (70 runs on scripted
agents), which was never run. E7, E17, E18, E19 and E21 are known. Four trial runs (`results/e20/development`, seed 2001)
precede this plan and are not evidence.

**Question.** The paper's gradient limiter is our own. Over a five-minute deployment, does the guarded probe
(docs/25) protect light agents better than the limiter that Netflix publishes, and does that limiter help at all here?

**Policies.** `none`; `netflix_tiered`; `guard_tiered` (unchanged from E21). Weights 8/5/1 where QoS is on. Both
controllers start at cap 32, may use 1 to 32, and are not told the pool size (10).

**Netflix.** `concurrency-limits` 0.5.4, the unmodified Java library from Maven Central, run beside the gateway
(`experiments/netflix_limiter.py`): `Gradient2Limit` inside the library's `WindowedLimit`. It sees each completed
database call: admission time, time from admission to completion, calls in flight at admission. Library defaults except
the range: the default minimum of 20 is above this pool, so it could not protect it; minimum 1 and maximum 32 are used.
Calls over the limit wait in the gateway's tiered queue and are not rejected.
*Choice of update mode.* One update per window and one per call were each tried twice at 160 agents for 100 s. The rule
set before the trials was to keep the one with more light calls in time: 25 % against 22 %, so the window was kept. Two
runs each cannot separate them.

**Workload.** Recordings, servers, tiers and replay rule of E19. 160 agents: five repetitions; 80 agents: three.
24 runs of 300 s, order shuffled, seed 20, fresh gateway per run.

**Primary contrast.** 160 agents, whole run (0 to 300 s, start-up included), share of the light agents' database calls
answered within 150 ms, `guard_tiered` − `netflix_tiered`, paired by repetition, Student-t 95% interval. If it includes
zero, the paper says that no difference was shown.

**Secondary, unadjusted.** The steady window from 80 s, as in E21; each controller − `none`, at 160 and at 80 agents
(harm check; three runs cannot show the absence of harm); light p99; heavy p50 and calls completed per second; cap paths;
the light share over the first 60, 120 and 180 s of the same runs.

**Rules.** Settings, number of runs and analysis (`experiments/agent_trace/e20_analyze.py`) are fixed. No run is excluded
for its outcome. The result is reported whichever way it falls. A lost call counts as a miss. An interrupted run is
repeated from its start and its files are kept. `results/e20/plan.sha256` fixes this file and the code. macOS thermal
pressure is logged throughout.

**Known limits.** One laptop and one model; replayed agents do not react to delay. The guarded probe was tuned on these
recordings and the Netflix limiter was not, apart from its range and update mode. No fixed cap runs here; E21 has one.
This is Netflix's algorithm in our gateway, not Netflix's deployment.

---

## Results (2026-12-20; added after the runs, the plan above is unchanged)

All 24 runs finished; code checksums matched at the end. `results/e20/plan.sha256` covers this file as it stood before the
first run, so this file no longer matches its line. One call was lost (none_n160_r0) and counts as a miss. Regenerate:
`python -m experiments.agent_trace.e20_analyze results/e20/qwen`.

**Primary.** Guarded − Netflix, 160 agents, whole run: **+33.0 ± 15.0 points**. From 80 s: +37.1 ± 17.6.

| Light calls in 150 ms (%), whole run | none | Netflix | guarded |
|---|---|---|---|
| 160 agents | 41.3 ± 7.6 | 36.3 ± 10.4 | 69.3 ± 9.4 |
| 80 agents | 100.0 ± 0.1 | 99.7 ± 1.2 | 98.3 ± 1.0 |

**Secondary.** Netflix − none at 160: −5.0 ± 14.6. Guarded − none at 160: +28.0 ± 14.5 points, and −1.0 ± 0.2 heavy calls per
second (about 7 %). **Harm at 80 agents:** guarded − none −1.7 ± 0.9 points, guarded − Netflix −1.4 ± 1.2. Light p99 at 160
over the whole run: guarded − Netflix −22 ± 272 ms, not resolved. Netflix's median cap was 22 to 25 at 160 agents.

**Not planned.** After 80 s, light calls at 160 agents spent about 290 ms at the server without QoS and under Netflix, 55 ms
under the guarded probe. Thermal pressure: "heavy" in 8 of 246 samples, "moderate" in 220, "nominal" in 18.
