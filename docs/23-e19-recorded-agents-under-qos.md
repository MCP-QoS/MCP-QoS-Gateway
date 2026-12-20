# 23 — E19: Recorded Agent Traffic Under Each QoS Policy

**Written 2026-12-20, before any E19 data** (only a short functional smoke run precedes it, whose
numbers are discarded). E18 is known: without QoS, 160 agents (half heavy) overload the server.

**Question.** Does admission control at the gateway protect the light agents when the traffic was
chosen by a language model, and does identifying the cap online help?

**Workload.** E18's recorded sessions, replay rule and servers, through the gateway. Light agents
are tagged *interactive*, heavy agents *batch*. The same seed gives every policy the same agents.

**Policies.** `none` (gateway forwards on arrival); `cap8_equal` and `cap8_tiered` (the natural guess,
weights 1/1/1 and 8/5/1); `cap4_tiered`; `grad_tiered` (our gradient limiter); `qpc_tiered`.
Both controllers are the published code, start at cap 32, and are told nothing about the pool (10).

**Telemetry.** The unmodified servers do not report execution time, which the gradient limiter needs.
The stdio-HTTP bridge therefore times each server call (`MCP_BRIDGE_TIMING=1`) for every policy. That
time includes any wait for a pooled connection, as it does for the reference server.

**Runs.** 160 agents: all six policies, 5 repetitions. 80 and 320 agents: `none`, `cap8_tiered`,
`grad_tiered`, `qpc_tiered`, 3 repetitions. 54 runs, order shuffled (seed 19), fresh gateway per run.
Each: 60 s, steady window from 18 s. Calls are assigned by send time. A call the gateway fails (30 s timeout) is a miss.
Replies carrying an error the model caused when recorded (a wrong path or bad SQL) are served calls: they
recur identically under every policy and are scored on latency like any other.

**Primary contrast.** 160 agents, steady window, share of light agents' database calls within 150 ms,
`qpc_tiered` − `none`, paired by repetition, Student-t 95% interval. If it includes zero, the paper says
that the controller was not shown to protect recorded traffic.

**Secondary, unadjusted:** QPC − each other policy; light p99; heavy p50, p99 and calls completed per
second; full-run versions; the cap path of both controllers. n is fixed; no run is excluded for its
outcome.

**Known limits.** One machine, one model, open to all limits of E18. Agents do not react to delay.

## Deviation 1 (2026-12-20, during data collection, after 26 of 54 runs)

Run 27 (`grad_tiered`, 320 agents, repetition 2) aborted because one agent's connection to the gateway was lost
(`ReadError`) and the harness stopped on any such error. The probable cause is an idle connection that the gateway
closed as the agent reused it; this was not proven. The 26 finished runs contain no lost call, since one would have
stopped them. Changes: a lost call is now recorded as a miss, scored at 30 s and not retried, which is the rule
already stated above; the harness can resume. The aborted run's files are kept in `qos1/aborted/` and it is run again
from its start. The order, seeds, policies, windows and contrasts are unchanged. Database and bridge were restarted
from the same seed. Interim per-run results had been seen when this was written.

## Results (2026-12-20; `results/agent_trace/qos1`, 54 of 54 runs, no lost calls after the fix)

Regenerate: `python -m experiments.agent_trace.qos_analyze results/agent_trace/qos1`.

**Primary:** 160 agents, steady window, light database calls within 150 ms, QPC − none: **+43.0 ± 32.9 points**
(per repetition: see `summary.json`). The interval excludes zero, so the planned claim stands.

Share within 150 ms, steady window, mean ± 95 % CI:

| Policy | 80 agents (n = 3) | 160 agents (n = 5) | 320 agents (n = 3) |
|---|---|---|---|
| none | 97.7 ± 5.4 | 5.0 ± 12.1 | 0 |
| cap8_equal | – | 30.3 ± 28.1 | – |
| cap8_tiered | 100 ± 0 | 74.7 ± 21.6 | 16.8 ± 69.8 |
| cap4_tiered | – | 78.3 ± 7.5 | – |
| grad_tiered | 97.2 ± 10.8 | 75.6 ± 11.1 | 48.4 ± 47.0 |
| qpc_tiered | 55.5 ± 28.3 | 48.0 ± 34.1 | 0 |

**Secondary, unadjusted.** QPC − cap8_tiered at 160: −26.6 ± 23.9 points. QPC − none at 80: −42.2 ± 29.8 points.
QPC settled at 1, 8, 1, 2, 2 (160 agents) and 1, 1, 1 (80 agents) on a pool of ten.

**Post hoc, not planned.** (1) The saturation flag compares the mean execution time with the lowest seen; with mixed
calls it is set without queueing. (2) The pairwise 0.65 test accepts losses that add up: 19.6, 16.3 and 13.3 calls/s
at caps 8, 2 and 1. (3) At a cap of one, light calls wait for the running scan. None of these has been tested by
changing the controller.

**Conditions.** The laptop was not isolated: a browser was started during collection (12:22) and short shell
commands were run alongside. Run order was shuffled, so this adds noise more than bias.
