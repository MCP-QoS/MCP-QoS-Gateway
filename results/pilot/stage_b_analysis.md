# Stage B — pre-registered GO-2 / GO-3 analysis (docs/17 §6, amendment 3)

**GO-2: NOT EVALUATED (null check failed)** — H_B1 = nan, H_B2 = 6.74, diff +nan, 95% CI [+nan, +nan]; permuted null B1 nan / B2 0.66.

**GO-3: FAIL** — U ratio B2/B1 = 5.773 (95% CI [3.608, 11.069], floor 0.95); p99 4033 → 3680 ms; SLO compliance 0.0% → 0.0%.

```json
{
  "B1": {
    "decisions": 1200,
    "primary_rate": 1.0,
    "replica_rate": 0.0,
    "wait_rate": 0.0,
    "invalid_rate": 0.0,
    "accuracy": 1.0,
    "load_share_spectrum": [
      {
        "period_rounds": 60.0,
        "amplitude": 0.0
      }
    ]
  },
  "B2": {
    "decisions": 3600,
    "primary_rate": 0.16166666666666665,
    "replica_rate": 0.2594444444444444,
    "wait_rate": 0.5788888888888889,
    "invalid_rate": 0.0,
    "accuracy": 0.9036939313984169,
    "load_share_spectrum": [
      {
        "period_rounds": 2.0,
        "amplitude": 0.20355179521029365
      },
      {
        "period_rounds": 2.07,
        "amplitude": 0.10896928721229462
      },
      {
        "period_rounds": 2.07,
        "amplitude": 0.2244050776807176
      }
    ]
  }
}
```
