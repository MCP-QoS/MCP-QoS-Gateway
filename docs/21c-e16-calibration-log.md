# 21c — E16 saturation calibration log (docs/21 §4.3, §16 3.3)

**Date run:** 2026-10-28  
**Code:** commit `618d6e6` (clean tree for the first run; later runs report `dirty: true` only because the new
`results/e16/` output itself was untracked, a flag defect fixed afterwards — see item 4)  
**What was run:** `python -m experiments.e16.run calibrate`: for each C ∈ {3, 5, 6, 7, 10, 13}, a fresh stack, the
standard workload (6 interactive, 44 batch, 6 background agents) at admission cap 32 with no controller, 45 s each.
All six runs finished with status `ok`. Raw files are in `results/e16/calibration/C*/`.  
**This is a protocol check, not an E16 outcome.** It contains no comparison between variants.

## 1. First pass — and why it was wrong

The harness measured "service time" as the average of each telemetry window's *minimum* per-call server time. The
first pass reported **five of six capacities unsaturated** (C = 3 … 10) and only C = 13 saturated:

| C | 3 | 5 | 6 | 7 | 10 | 13 |
|---|--:|--:|--:|--:|--:|--:|
| wait / "service" (first pass) | 0.11 | 0.17 | 0.20 | 0.26 | 0.32 | 0.51 |

That is physically implausible: 56 closed-loop agents against a stub with 3 slots cannot leave the stub
unsaturated. The cause is in the measurement, not the stub: under heavy saturation **every** call in a window has
queued, so the window minimum is itself queue-inflated (777 ms at C = 3 against a true service time of roughly
80 ms), which collapses the ratio. The criterion text in §4.3 ("internal queue wait ≥ 0.5 × service time") is
unchanged; the harness's estimate of service time was wrong.

Had the first-pass numbers been taken at face value, §16 3.3 would have told us to double the batch agents for every
variant and capacity. That did not happen.

## 2. Independent evidence that the stub is saturated at every C

Total completed requests per second divided by C is almost constant across capacities:

| C | 3 | 5 | 6 | 7 | 10 | 13 |
|---|--:|--:|--:|--:|--:|--:|
| completions / s / slot | 12.76 | 12.53 | 12.50 | 12.44 | 12.56 | 12.50 |

Each slot completes about 12.5 requests per second (about 80 ms per call) whatever the capacity, i.e. every slot is
busy all the time. This check does not depend on the service-time estimate.

## 3. Corrected measurement

Service time is now the **run-wide floor** of the per-call server time (the lowest value seen anywhere in the run,
the same idea as the estimator's service floor); wait is the mean server time over the second half of the run minus
that floor. Recomputed from the saved raw state files with `calibrate --recompute` (no stack was started, raw files
untouched; the first-pass summary is kept as `calibration_firstpass_defective.json`):

| C | wait (ms) | service floor (ms) | wait / service | saturated (≥ 0.5) |
|--:|--:|--:|--:|:-:|
| 3 | 773.5 | 90.2 | 8.57 | yes |
| 5 | 406.7 | 105.8 | 3.84 | yes |
| 6 | 366.8 | 64.7 | 5.67 | yes |
| 7 | 300.4 | 69.9 | 4.29 | yes |
| 10 | 203.7 | 51.6 | 3.95 | yes |
| 13 | 137.9 | 58.1 | 2.37 | yes |

The weakest case is C = 13 at 2.37, still more than four times the 0.5 threshold. The floor differs between runs
(52–106 ms) because it is the minimum of a noisy per-call service time; that noise does not change any verdict.

## 4. Consequences and caveats

1. **All six capacities pass §4.3.** The "double the batch agents" rule of §16 3.3 is not triggered; the agent mix
   stays as frozen. C = 13 stays in the confirmatory design.
2. **Honest caveat.** The metric was corrected after seeing the first output. The correction is justified on physical
   grounds and by the independent throughput check above, the criterion text and the threshold were not touched, and
   both summaries are retained, but a reviewer should know the order of events. It is reported here for that reason.
3. `tests/test_e16_calibration.py` pins the corrected behaviour on a case where every window minimum is
   queue-inflated.
4. Run metadata recorded `git.dirty = true` for five of the six runs because the output directory made the tree
   look dirty. The flag now ignores `results/`; the commit hash in every run's metadata is `618d6e6`.
5. Versioning: small per-run primary files (`state.jsonl`, `probe_events.jsonl`, `COMPLETE`) are now un-ignored under
   `results/e16/`; proxy traces and logs stay out, and each run keeps a `trace_summary.json` instead.
6. No pilot or confirmatory run has been executed.
