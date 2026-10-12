# Stage A — pre-registered GO-1 analysis (docs/17 §6)

**GO-1: PASS** — Δ̂ = -50.0 pp, 95% CI [-65.0 pp, -35.0 pp], 20 agents (pass iff Δ̂ ≤ −15 pp and CI excludes 0).

| Contrast | Estimate | 95% CI | Agents |
|---|--:|---|--:|
| A3 − A2 (signal content, primary) | -50.0 pp | [-65.0 pp, -35.0 pp] | 20 |
| A4 − A1 (natural feedback) | -1.5 pp | [-4.5 pp, +1.5 pp] | 20 |
| A2 − A1 (placebo text) | +32.0 pp | [+18.5 pp, +45.0 pp] | 20 |
| A3 − A2, waits excluded (sensitivity) | -51.5 pp | [-66.5 pp, -35.8 pp] | 20 |
| A3 − A2, signaled tool = primary | -73.6 pp | [-88.2 pp, -56.4 pp] | 11 |
| A3 − A2, signaled tool = replica | -21.1 pp | [-31.1 pp, -11.1 pp] | 9 |

| Cell | Decisions | Chose signaled | Wait | Invalid |
|---|--:|--:|--:|--:|
| A1 | 200 | 70 | 57 | 0 |
| A2 | 200 | 134 | 20 | 0 |
| A3 | 200 | 34 | 31 | 0 |
| A4 | 200 | 67 | 59 | 0 |

Invalid fraction: 0.00%.
Bootstrap: 10000 resamples, seed 20261006, paired cluster (agents), percentile.
