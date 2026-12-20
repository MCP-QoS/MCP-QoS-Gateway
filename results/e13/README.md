# E13 — Mechanism Ablation (RQ8)

**Question.** Which parts of the MCP-QoS data plane actually carry the result?

We hold one workload fixed (interactive/batch/background mix, `pool=4`) and enable one
mechanism at a time, measuring the interactive tier's tail latency and SLO compliance at
each rung. Five repetitions; mean ± 95% CI (Student-t). Reuses the E7 load generator and
scorer so the metrics are identical.

## Configurations (the four rungs)

| Code | Configuration          | What it isolates |
|------|------------------------|------------------|
| `A0` | No QoS                 | pass-through FIFO forwarding (enforcement off) |
| `OP` | Opaque limiter         | a payload-agnostic connection limiter — the *same* fixed admission cap as the static config, but equal tier weights and no online capacity identification. A faithful stand-in for what a service mesh / L7 proxy can enforce without reading payloads. |
| `A1` | Scheduling only (WFQ)  | weighted-fair scheduling on, admission caps ~infinite (P1 without P2) |
| `A2` | WFQ + Admission        | scheduling on, per-backend cap at the pool size (P1 + P2) |

**Takeaway:** admission is the load-bearing mechanism — the two rungs with a cap (`OP`, `A2`)
hold the interactive SLO; the two without it (`A0`, `A1`) fail. Given the *same* good cap, a
payload-agnostic opaque limiter protects interactive about as well as tier-weighted
scheduling. What distinguishes MCP-QoS from an off-the-shelf limiter is *identifying that cap
online*, not the enforcement mechanism itself.

## Note on the (absent) adaptive rung

Earlier drafts of this experiment included a fifth rung — `A3`, the full adaptive QPC
controller. **It was intentionally removed from the final artifact.** A short ablation window
measures the controller's one-time probing/warm-up transient rather than its steady-state
behaviour, which would unfairly penalize it here. The adaptive controller — identifying the
cap online with no foreknowledge — is evaluated separately on the longer, warmup-excluded
runs of **E7 / E11 / E12** (paper RQ4 / RQ6 / RQ7), where adaptation is the subject of the
experiment.

The code (`experiments/e13_ablation.py`), the metadata (`e13_ablation.meta.json`), the figure
(`f12_ablation`), the handbook, and the paper all describe exactly these four rungs.

## Files

- `e13_ablation.csv` — aggregated per-rung means + 95% CI (what the figure/paper cite).
- `e13_ablation.meta.json` — run config + per-rep arrays for each of the four rungs.
- Generator: [`experiments/e13_ablation.py`](../../experiments/e13_ablation.py) (`make e13`).
- Figure: `fig_ablation` in `analysis/figures.py` → `results/figures/f12_ablation.{pdf,png}`.

Do **not** hand-edit the CSV or figure; regenerate with `make e13` (needs the proxy +
reference server + local Postgres stack) and `make figures`.
