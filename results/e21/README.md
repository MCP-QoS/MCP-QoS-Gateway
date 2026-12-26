# Recorded sessions in E19, E20 and E21

E19, E20 and E21 replay the same pool of recorded agent sessions. What differs is which sessions
each replayed agent draws, in what order the runs happen, and the seeds. This note says how the
sessions are assigned, so the results can be checked against the recordings.

## The session pool

All three experiments replay the 54 sessions recorded for E18 (`results/e18/recordings`, see
`results/e18/README.md`):

| Suite | Folder | Sessions | Tier when replayed |
|---|---|---|---|
| light | `results/e18/recordings/light` | 30 (10 tasks x 3) | `interactive` |
| heavy | `results/e18/recordings/heavy` | 24 (8 tasks x 3) | `batch` |

`trial1` is not replayed. The `plan.json` of E19 and of the first E21 tuning runs lists the folders'
earlier names, `results/agent_trace/trial2` (light) and `results/agent_trace/heavy1` (heavy). They
hold the same recordings, which later moved to `results/e18/recordings` (docs/23 describes E19's
workload as E18's recorded sessions).

## How a run draws sessions

The code is `experiments/agent_trace/qos_replay.py` (`load_run`) and
`experiments/agent_trace/replay.py` (`agent`).

- A run with `n` agents makes agents `0, 2, 4, ...` light and `1, 3, 5, ...` heavy.
- Agent `i` gets its own random generator, seeded with the string `"{seed}:{rep}:{n}:{i}"`.
- The agent repeatedly draws a session from its suite, uniformly and with replacement. Its first
  session starts at a random step, after a random fraction of the first pause, so agents do not
  start in step.
- The generator is used only for these choices, never for timing. So the sequence of sessions an
  agent draws depends only on `seed`, `rep`, `n` and `i`.

The policy is not part of the seed. Within one experiment, runs with the same repetition and agent
count give every policy the same agents and the same session sequences, which makes the policy
comparisons paired. Different policies may reach different points in that sequence before the
run stops, because they serve calls at different speeds.

The order of runs is shuffled with `random.Random(seed)`. Each experiment's `plan.json` records
its arguments and the shuffled plan.

## Seeds

| Runs | Folder | Seed | Cells (agents:repetitions) |
|---|---|---|---|
| E19 | `results/e19` | 19 | 160:5, 80:3, 320:3 |
| E20 trial runs | `results/e20/development` | 2001 | 160:2 |
| E20 | `results/e20/qwen` | 20 | 160:5, 80:3 |
| E21 tuning, rounds 1 to 4 | `results/e21/development/qwen_round*` | 2101, 2102, 2104, 2107 | 160:2 or 3, 80:1 |
| E21 cap sweep | `results/e21/development/cap_sweep` | 2106 | 160:1, 80:1 |
| E21 | `results/e21/qwen` | 21 | 160:6, 80:3 |

## What this means for the results

E20 and E21 use new random mixes and run orders of the same 54 sessions. They do not use new
tasks. The guarded probe was tuned on the same recordings with seeds 2101 to 2107 (docs/25), so
E20 and E21 test it on agent mixes and orders it was not tuned on, but on the same recorded tasks.
docs/24 and docs/25 list the remaining limits.
