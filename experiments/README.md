# Experiments

Run every command from the repository root. Scripts in `scripts/` start and stop the servers they need.
Timed runs need a quiet machine. Existing results are only overwritten if you run an experiment again in place.

| ID | Question | Run | Results | Protocol |
|---|---|---|---|---|
| E1 | How does latency respond to more agents? | `make e1` (servers running) | `results/e01` | `docs/07` |
| E4 | What does QoS change for one mixed workload? | `python -m experiments.e4_qos_compare` | `results/e04` | `docs/07` |
| E6 | Does the queueing model predict latency? | `make e6` | `results/e06` | `docs/07` |
| E7 | Controller against fixed caps and a gradient limiter | `python -m experiments.repeat --exp e7` | `results/e07` | `docs/07` |
| E8 | Does the digital twin match the testbed? | `make e8` | printed | `docs/11` |
| E9 | What happens when capacity falls during a run? | `python -m experiments.repeat --exp e9` | `results/e09` | `docs/12` |
| E11 | Does it work in front of unmodified MCP servers? | `make e11` | `results/e11` | `docs/07` |
| E12 | Can it find an undisclosed pool? | `python -m experiments.repeat --exp e12` | `results/e12` | `docs/07` |
| E13 | Which mechanism carries the effect? | `make e13` | `results/e13` | `docs/07` |
| E14 | What happens in a burst? | `bash scripts/run_e14.sh` | `results/e14` | `docs/07` |
| E15 | Can it find an undisclosed service limit? | `python -m experiments.repeat --exp e15` | `results/e15` | `docs/07` |
| E16 | Which probe identifies the limit best? | `python -m experiments.e16.run -h` | `results/e16` | `docs/21`, frozen; **only piloted** |
| E17 | Identifier or tier weights? | `bash scripts/run_e17.sh` | `results/e17` | `docs/22` |
| E18 | When do Qwen3 8B agents overload a server? | `bash scripts/record_agent_trace.sh` | `results/e18` | `results/e18/README.md` |
| E19 | Which policy protects those agents? | same script, `ACTION=qos` | `results/e19` | `docs/23` |
| E20 | Does Netflix's published limiter protect this traffic? | same script, `--experiment e20`; needs a JDK (`experiments/netflix_limiter.py`) | `results/e20` | `docs/24` |
| E21 | Does a guarded probe fix the failures of E19? | same script, `--experiment e21` | `results/e21` | `docs/25` |

`pilot/` holds the agent-behaviour pilot (Studies A and B, `docs/17`). Analysis: `python -m experiments.e17_analyze`,
`python -m experiments.agent_trace.qos_analyze results/e19`,
`python -m experiments.agent_trace.e21_analyze results/e21/qwen results/e21/scripted`,
`python -m experiments.agent_trace.e20_analyze results/e20/qwen`, and `make paper` for the tables and figures of E1 to E15.
