# 21a — E16 Amendment 2 (PROPOSED — not in force until approved)

**Status:** APPROVED in part on 2026-10-28 and recorded in `docs/21` §15. Adopted: **A1, B1, C1–C9**.
Not adopted: A2, A3, B2, C10 (the optional ICDE-style baseline). This file is kept as the rationale; where it
disagrees with `docs/21` §15, §15 governs. Original draft status follows.  
**Draft status was:** DRAFT. Nothing in this file changed `docs/21` (frozen at `eb1de3e`) until the author approved it
and it was recorded there as a numbered, dated amendment **before any E16 data was collected**.  
**Date drafted:** 2026-10-28  
**Origin:** problems and ambiguities found while building the frozen design (`control/probe_variants.py`,
`experiments/e16/run.py`, `dataplane/scheduler.py` lane, `experiments/aimd_limiter.py`).

The first two items affect the comparison itself and need a decision. The rest are implementation
clarifications that the frozen text left open; they change no threshold.

## A. Decision needed — B3 (Gradient limiter) cannot control `external_api`

`experiments/adaptive_limiter.py` actuates `caps={backend: cap, "external_api": 8}`. With
`--backend external_api` the two keys collide and the dict collapses to `{"external_api": 8}`, so the limiter
**pins the cap at 8 forever** and never adapts. It was only ever exercised on `postgres`, where the
second key is a different backend. The frozen protocol says B3 is "unchanged", so as written B3 cannot be a
valid baseline on the E16 backend.

| Option | Effect |
|---|---|
| A1 (recommended) | One-line fix: when `backend == "external_api"`, send only `{backend: cap}`. Default (`postgres`) behaviour is byte-identical; add a unit test for both cases. The algorithm is untouched. |
| A2 | Drop B3 from E16 and rely on B4 (AIMD-style) as the only reactive baseline. Weakens the "established limiter" comparison. |
| A3 | Run B3 unfixed. Not acceptable: it would report a constant cap of 8 as "the Gradient limiter". |

Until decided, `experiments/e16/run.py` excludes B3 from every plan (`--include-b3` overrides and records it).

## B. Decision needed — frozen V1 is a weak baseline in two of six cases

On an ideal noise-free station, V1 exactly as frozen in `docs/21` §12.1 settles at:

| True C | 3 | 5 | 6 | 7 | 10 | 13 |
|---|---|---|---|---|---|---|
| QPC v1 (V0) | 2 | 8 | 8 | 8 | 8 | 32 |
| V1 as frozen | 2 | 5 | 6 | 6 | **8** | 12 |
| V1 with bracket revalidation (below) | **3** | 5 | 6 | 6 | **9** | 12 |

Cause: bisection searches only inside the V0 bracket (lo, hi]. If V0's coarse 0.65 test passes a level that is in
fact lossy (C = 10: X(8)/X(32) = 0.8), the true knee lies above `hi` and bisection cannot reach it. At C = 3
the coarse test also misses the loss at cap 2 (X(2)/X(8) = 0.67).

Because H3 asks whether the model-based identifier beats a *simple* fix, a V1 that cannot find the knee in 2 of 6
cases biases the comparison towards V2 and makes the "earned complexity" test too easy.

Proposed change (B1, recommended): before bisecting, **revalidate `hi`**. While `X(hi) < 0.85 · median X(caps > hi)`,
move the bracket up (lo ← hi, hi ← next recorded cap above) and re-check; then bisect as specified. All other V1
rules and constants are unchanged. The table above shows the effect (prototype in scratch, noise-free).
Option B2: keep V1 as frozen and report it as "bisection as originally specified", explicitly noting that H3 is
then a weaker test.

## C. Clarifications (no threshold changes)

1. **Per-level observations.** The estimator exposes only a smoothed (EWMA, α = 0.5) throughput per cap. V2
   samples that value once per interval after the cap is stable, three samples per level (or fewer after
   3 × dwell intervals). The bootstrap therefore resamples autocorrelated smoothed values and will understate
   the true uncertainty. Reported as a limitation; the 25th-percentile operating rule is unchanged.
2. **Fit procedure.** "Non-linear least squares" is implemented as profile least squares: for each knee on a
   0.25-slot grid the plateau throughput is closed-form, the knee with minimum SSE is taken (ties to the smallest).
   Deterministic, no optimiser tolerances.
3. **Extra validity rule.** A fit with no level below the fitted knee (all levels on the plateau) is
   unidentifiable and triggers the fallback (`no_ramp_points`). The frozen text only required two plateau-side levels.
4. **Fallback detail.** On fit failure V2 applies V0's pairwise 0.65 drop test to its recorded levels and bisects the
   bracket (as V1); if no drop is found it settles at the smallest recorded level within 0.85 of the plateau.
5. **Shift-detector anchor.** QPC v1 anchors the shift detector on the throughput at the settled level. A
   model-chosen cap may not be a level the probe visited, so V2 anchors on the first reading at the settled cap.
   The deviation threshold and streak (0.40, 5) are QPC v1's.
6. **Re-identification start.** After a detected shift V1 and V2-D restart from `min(budget, 2 × old cap)` (QPC v1's
   warm start); V2-A restarts from cap 2.
7. **Capacity growth is not detectable by this detector (all variants, V0 included).** A capacity increase leaves
   X unchanged at a binding settled cap, so nothing triggers a re-probe. Expect "not recovered" for the `4 → 10`
   shift in every probing variant. This is reported as a result, not treated as a harness failure.
8. **B1 in shift runs** is the static cap at the **pre-shift** C (a tuned cap that goes stale); B2 stays 8.
9. **Lane switch.** The lane is enabled by the environment variable `QOS_LANE_FRACTION` read when a gate is created
   (default 0 = off), so each run starts a fresh proxy with the value set. Strict reservation, `r = min(max(1, ⌊0.25·c⌋), c − 1)`
   and `r = 0` when `c < 2`, as in §12.4; with the flag off, gates are the plain gate and behaviour is unchanged
   (`tests/test_scheduler_lane.py`).
10. **Optional extra baseline (not required).** An ICDE-2006-style feedback controller that targets the smallest cap
    within 5% of peak throughput (see `docs/16` §15). Adding it enlarges the study; omitted unless the author asks.

## D. Observed so far (ideal station, noise-free; not E16 results)

| True C | 3 | 5 | 6 | 7 | 10 | 13 |
|---|---|---|---|---|---|---|
| V2-D | 3 | 5 | 6 | 7 | 10 | 13 |
| V2-A | 3 | 5 | 6 | 7 | 10 | 13 |

These are exact because the hinge model is the generating model of the simulated station, so they say nothing about
accuracy on the real stub, whose throughput is noisy and not perfectly work-conserving (the E15 sweep still rises
slightly beyond the knee). They only show that the implementation can recover a knee when the model fits.
