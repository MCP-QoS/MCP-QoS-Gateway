# Stage A — pre-registered GO-1 analysis (docs/17 §6)

**GO-1: PASS** — Δ̂ = -46.5 pp, 95% CI [-67.5 pp, -25.5 pp], 20 agents (pass iff Δ̂ ≤ −15 pp and CI excludes 0).

| Contrast | Estimate | 95% CI | Agents |
|---|--:|---|--:|
| A3 − A2 (signal content, primary) | -46.5 pp | [-67.5 pp, -25.5 pp] | 20 |
| A4 − A1 (natural feedback) | -1.0 pp | [-2.5 pp, +0.0 pp] | 20 |
| A2 − A1 (placebo text) | -0.5 pp | [-1.5 pp, +0.0 pp] | 20 |
| A3 − A2, waits excluded (sensitivity) | -45.6 pp | [-66.1 pp, -25.0 pp] | 20 |
| A3 − A2, signaled tool = primary | -84.5 pp | [-100.0 pp, -63.6 pp] | 11 |
| A3 − A2, signaled tool = replica | +0.0 pp | [+0.0 pp, +0.0 pp] | 9 |

| Cell | Decisions | Chose signaled | Wait | Invalid |
|---|--:|--:|--:|--:|
| A1 | 200 | 111 | 0 | 0 |
| A2 | 200 | 110 | 0 | 0 |
| A3 | 200 | 17 | 11 | 0 |
| A4 | 200 | 109 | 0 | 0 |

Invalid fraction: 0.00%.
Bootstrap: 10000 resamples, seed 20261006, paired cluster (agents), percentile.
