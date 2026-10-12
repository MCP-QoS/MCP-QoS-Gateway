# Stage A — pre-registered GO-1 analysis (docs/17 §6)

**GO-1: PASS** — Δ̂ = -47.0 pp, 95% CI [-59.0 pp, -35.0 pp], 20 agents (pass iff Δ̂ ≤ −15 pp and CI excludes 0).

| Contrast | Estimate | 95% CI | Agents |
|---|--:|---|--:|
| A3 − A2 (signal content, primary) | -47.0 pp | [-59.0 pp, -35.0 pp] | 20 |
| A4 − A1 (natural feedback) | -1.5 pp | [-5.0 pp, +2.0 pp] | 20 |
| A2 − A1 (placebo text) | +27.5 pp | [+14.0 pp, +40.0 pp] | 20 |
| A3 − A2, waits excluded (sensitivity) | -50.5 pp | [-63.3 pp, -37.9 pp] | 20 |
| A3 − A2, signaled tool = primary | -64.5 pp | [-76.4 pp, -52.7 pp] | 11 |
| A3 − A2, signaled tool = replica | -25.6 pp | [-37.8 pp, -13.3 pp] | 9 |

| Cell | Decisions | Chose signaled | Wait | Invalid |
|---|--:|--:|--:|--:|
| A1 | 200 | 79 | 46 | 0 |
| A2 | 200 | 134 | 20 | 0 |
| A3 | 200 | 40 | 25 | 0 |
| A4 | 200 | 76 | 50 | 0 |

Invalid fraction: 0.00%.
Bootstrap: 10000 resamples, seed 20261006, paired cluster (agents), percentile.
