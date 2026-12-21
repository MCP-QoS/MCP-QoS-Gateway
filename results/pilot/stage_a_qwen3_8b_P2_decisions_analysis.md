# Stage A — pre-registered GO-1 analysis (docs/17 §6)

**GO-1: PASS** — Δ̂ = -60.0 pp, 95% CI [-80.0 pp, -40.0 pp], 20 agents (pass iff Δ̂ ≤ −15 pp and CI excludes 0).

| Contrast | Estimate | 95% CI | Agents |
|---|--:|---|--:|
| A3 − A2 (signal content, primary) | -60.0 pp | [-80.0 pp, -40.0 pp] | 20 |
| A4 − A1 (natural feedback) | -0.5 pp | [-1.5 pp, +0.0 pp] | 20 |
| A2 − A1 (placebo text) | +4.5 pp | [-1.5 pp, +15.0 pp] | 20 |
| A3 − A2, waits excluded (sensitivity) | -60.0 pp | [-80.0 pp, -40.0 pp] | 20 |
| A3 − A2, signaled tool = primary | -100.0 pp | [-100.0 pp, -100.0 pp] | 11 |
| A3 − A2, signaled tool = replica | -11.1 pp | [-33.3 pp, +0.0 pp] | 9 |

| Cell | Decisions | Chose signaled | Wait | Invalid |
|---|--:|--:|--:|--:|
| A1 | 200 | 111 | 0 | 0 |
| A2 | 200 | 120 | 0 | 0 |
| A3 | 200 | 0 | 0 | 0 |
| A4 | 200 | 110 | 0 | 0 |

Invalid fraction: 0.00%.
Bootstrap: 10000 resamples, seed 20261006, paired cluster (agents), percentile.
