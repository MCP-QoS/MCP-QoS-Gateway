# Stage A — pre-registered GO-1 analysis (docs/17 §6)

**GO-1: PASS** — Δ̂ = -37.5 pp, 95% CI [-49.5 pp, -25.0 pp], 20 agents (pass iff Δ̂ ≤ −15 pp and CI excludes 0).

| Contrast | Estimate | 95% CI | Agents |
|---|--:|---|--:|
| A3 − A2 (signal content, primary) | -37.5 pp | [-49.5 pp, -25.0 pp] | 20 |
| A4 − A1 (natural feedback) | -0.0 pp | [-3.0 pp, +3.0 pp] | 20 |
| A2 − A1 (placebo text) | +28.5 pp | [+14.5 pp, +42.0 pp] | 20 |
| A3 − A2, waits excluded (sensitivity) | -37.6 pp | [-50.0 pp, -24.5 pp] | 20 |
| A3 − A2, signaled tool = primary | -50.0 pp | [-62.7 pp, -37.3 pp] | 11 |
| A3 − A2, signaled tool = replica | -22.2 pp | [-37.8 pp, -3.3 pp] | 9 |

| Cell | Decisions | Chose signaled | Wait | Invalid |
|---|--:|--:|--:|--:|
| A1 | 200 | 78 | 43 | 0 |
| A2 | 200 | 135 | 15 | 0 |
| A3 | 200 | 60 | 23 | 0 |
| A4 | 200 | 78 | 47 | 0 |

Invalid fraction: 0.00%.
Bootstrap: 10000 resamples, seed 20261006, paired cluster (agents), percentile.
