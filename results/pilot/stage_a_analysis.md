# Stage A — pre-registered GO-1 analysis (docs/17 §6)

**GO-1: PASS** — Δ̂ = -64.5 pp, 95% CI [-84.5 pp, -44.5 pp], 20 agents (pass iff Δ̂ ≤ −15 pp and CI excludes 0).

| Contrast | Estimate | 95% CI | Agents |
|---|--:|---|--:|
| A3 − A2 (signal content, primary) | -64.5 pp | [-84.5 pp, -44.5 pp] | 20 |
| A4 − A1 (natural feedback) | +0.0 pp | [+0.0 pp, +0.0 pp] | 20 |
| A2 − A1 (placebo text) | +10.5 pp | [+0.0 pp, +25.5 pp] | 20 |
| A3 − A2, waits excluded (sensitivity) | -35.4 pp | [-62.6 pp, -9.1 pp] | 11 |
| A3 − A2, signaled tool = primary | -99.1 pp | [-100.0 pp, -97.3 pp] | 11 |
| A3 − A2, signaled tool = replica | -22.2 pp | [-55.6 pp, +0.0 pp] | 9 |

| Cell | Decisions | Chose signaled | Wait | Invalid |
|---|--:|--:|--:|--:|
| A1 | 200 | 109 | 0 | 0 |
| A2 | 200 | 130 | 0 | 0 |
| A3 | 200 | 1 | 92 | 0 |
| A4 | 200 | 109 | 0 | 0 |

Invalid fraction: 0.00%.
Bootstrap: 10000 resamples, seed 20261006, paired cluster (agents), percentile.
