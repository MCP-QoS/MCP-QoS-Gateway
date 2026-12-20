# Recorded agent tool calls

Trial recordings made 2026-12-20 with `scripts/record_agent_trace.sh`: local `qwen3:8b` through
Ollama, the unmodified filesystem and PostgreSQL MCP servers, one agent at a time, no QoS layer.
`trial1` tests the recorder only. `light` and `heavy` are the recorded suites of experiment E18.

| Run | Sessions | Setup | Correct |
|---|---|---|---|
| `trial1` | 10 | Schema v1: the agent must look up the database schema itself | 3 |
| `light` (light suite) | 30 (10 tasks x 3) | Schema v2: table schema supplied in the system prompt | 19 |
| `heavy` (heavy suite) | 24 (8 tasks x 3) | Schema v2, 2 million message rows, no full-text index | 18 |

The setup changed because in `trial1` the model guessed table names or gave up. Wrong answers are
kept: they are agent behaviour.

Limits: one small local model, so think gaps reflect this machine; tasks, tiers and data are
synthetic; tool latencies are unloaded; repetitions of a task are often near-identical, so 30
sessions are not 30 independent samples. `fs_root` was temporary: replay must remap it.

Event fields are described in `experiments/agent_trace/record.py`; summarise a run with
`python -m experiments.agent_trace.summarize results/e18/recordings/light`.

## Replay (`replay`, E18)

18 replays of the `light` and `heavy` sessions against the unmodified PostgreSQL MCP server
(pool 10), no QoS, three runs per population. 60 s each; calls sent in the first 15 s are excluded.
`mixed` is half light and half heavy agents. Share of light agents' database calls within 150 ms:

| Population | Run 1 | Run 2 | Run 3 |
|---|---|---|---|
| mixed 10, 40 | 100 % | 100 % | 100 % |
| mixed 80 | 99.5 % | 100 % | 100 % |
| mixed 160 | 17.3 % | 0 % | 46.3 % |
| mixed 320 | 0 % | 0 % | 0 % |
| light 320 | 100 % | 100 % | 100 % |

Replay has no idle time between sessions and cannot show how an agent would react to delay.
The per-call files are versioned; the large gateway traces are not.

## Replay under QoS policies (`results/e19`, E19)

54 replays of the same sessions through the gateway under six policies. Plan, deviation and results:
`docs/23-e19-recorded-agents-under-qos.md`. `results/e19/aborted/` holds one interrupted run, which was repeated.
