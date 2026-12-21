# 21b — E16 Amendment 3 (PROPOSED — not in force until approved)

**Status:** APPROVED 2026-10-28 with D2 = no extra baselines (D1 yes; D3 left open and not gating the pilot), and
recorded as Amendment 3 in `docs/21` §16, which governs where it differs from this file. This file is kept as the
rationale. Original draft status follows.  
**Draft status was:** DRAFT. Nothing here changed `docs/21` until the author approved it and it was recorded there as a
numbered, dated amendment **before the calibration and the 12-run pilot are run**.  
**Date drafted:** 2026-10-28  
**Origin:** the external review of 2026-10-28 and the pre-pilot validation work (`tests/test_probe_edge_cases.py`,
`tests/test_e16_analyze.py`, `experiments/e16/analyze.py`). It changes no hypothesis, no §7 threshold and no
§12 constant.

## 0. Evidence status (to be added to the `docs/21` header on approval)

Everything produced so far is **development evidence**: unit and property tests, an ideal-station replay, and
short smoke runs written outside `results/e16/`. None of it is an E16 outcome, and no number from it may be
quoted as a result. Passing tests show the code does what it was written to do; they do not show that the
design answers the research question.

## 1. Identification is not change detection (Stage 3)

Edge-case tests found an asymmetry that must be stated before anyone reads the Stage 3 table:

- The shared detector watches throughput **at the settled cap**. A capacity **cut** (10 → 4) always lowers it,
  and all variants detect it (tested).
- A capacity **growth** (4 → 10) is invisible to an identifier that settled at the true capacity, but **is** visible
  to one that over-admits: QPC v1 settles at 8 for C = 4, so when capacity rises to 10 its throughput at cap 8
  jumps and it re-probes (tested: `test_growth_detection_depends_on_overshoot_not_on_better_identification`).
  A growth-recovery gap between variants therefore says nothing about identification quality, and an *accurate*
  identifier can look *worse* than an inaccurate one.

Rules (no new detector is added):
1. Report for each shift run, separately: **detection delay**, **post-detection convergence time**, and **recovery
   time**, with the fraction of runs detected and recovered. Never report recovery alone.
2. `4 → 10` runs are descriptive only. They are excluded from the confirmatory families and are described as a
   limitation of the shared detector.
3. Confirmatory Stage 3 statements are limited to the `10 → 4` cut, and are labelled as comparisons of
   recovery *given a common detector*.
4. A different detector, if wanted, needs its own preregistered amendment and its own runs.

## 2. Baseline validation

Properties tested on an idealised station (all pass): every variant stays inside `[1, 32]`, settles for 60 random
curves with capacities 1–40 and noise 0–20%, treats a flat curve as a serialised backend, stays within the budget
when the true capacity exceeds it, and V1's bracket revalidation terminates on a pathological table and never
leaves recorded levels.

Documented differences (kept, not equalised — they are part of what is being compared):

| | V0 | V1 | V2-D | V2-A |
|---|--:|--:|--:|--:|
| Control intervals to settle, C = 3 / 6 / 13 (ideal station) | 13 / 10 / 7 | 25 / 22 / 31 | 61 / 51 / 31 | 26 / 36 / 41 |
| Lowest cap it can test | 1 | 1 | 1 | **2** (ascending start) |
| Reading per cap level | 1 | 1 | up to 3 smoothed samples | up to 3 smoothed samples |

All variants share the workload, run length, budget cap (32), dwell (3), control interval (1 s) and a fresh stack.
Probing time differs on purpose and is reported (convergence time, probing overhead). V2-A's floor of 2 cannot
affect the six registered capacities (all ≥ 3). B3's tendency to undershoot (cap 4 for C = 7 in a 40 s smoke run) is
**preserved as measured**; B3 is not tuned.

## 3. The pilot is a protocol check

**Validity.** A pilot run is valid iff: the stack came up and the stub reported the requested concurrency; the
attempt's status is `ok`; `rows.csv`, `state.jsonl` and (for controller variants) `controller.jsonl` are present
and non-empty; and the saturation calibration for that C passed. Invalid runs are re-run once (docs/21 §9). If
more than 2 of the 12 pilot runs remain invalid, the pilot is repeated after the cause is fixed; the fix is
recorded and no confirmatory run starts.

**What may be read from the pilot** — `python -m experiments.e16.analyze pilot` emits only: validity counts, the
V2-D fallback rate, and a conservative per-run SD of absolute error. It prints **no** between-variant means or
differences (tested). Reading effect sizes from the pilot to choose a design is not allowed.

**Fixing n (prespecified).**
1. σ̂ = the larger of V1's and V2-D's pooled within-cell SD of absolute error, inflated to its one-sided 80%
   upper confidence bound with the chi-square distribution.
2. n = the smallest value in {8, 12, 16} with power ≥ 0.80 to detect δ = 0.5 slot in the replicate-level paired
   test (α = 0.025 per family, Holm over two families), using `power_paired`.
3. If none qualifies, n = 16, the result is labelled **underpowered**, H1 is reported as exploratory, and claims are
   limited to effects at least as large as the smallest δ that n = 16 does detect.
4. n is written into `docs/21` with the pilot's hash before the first confirmatory run. Pilot runs are reported but
   **excluded** from the confirmatory analysis. The rule is not revisited after confirmatory data exist.

**If C = 13 does not saturate the stub.** Double the batch agents once, for every variant and every C, re-run the
calibration, and record the change. If C = 13 still fails, drop it from the confirmatory design (it is reported
descriptively, V0's predicted C = 13 pathology becomes untested, and `n_caps` in the power calculation becomes 5).

## 4. Lane resource accounting (V2-X versus V2-XL)

The lane re-allocates slots inside the same total cap `c`; it adds none. Both arms use the same identifier and the
same rule for `c(t)`, so the backend sees the same concurrency budget. To prove the comparison is about allocation
and not extra resource, report for every run (analysis already computes them):

- entitled slots per tier (time-averaged over the steady window): interactive `c`, non-interactive `c − r`;
- completed throughput per tier and in total (steady and full run), and interactive latency;
- time-averaged in-flight concurrency per tier from the proxy trace (Little's law, full run);
- the cost of protection: relative loss in non-interactive throughput **and** in total throughput.

The H2 decision rule is unchanged (≥ 50% fewer identification-window violations, batch + background cost ≤ 10%).
Total-throughput cost is reported alongside but is not an additional gate.

## 5. Analysis interpretations fixed in code

(a) H1 criterion 4 ("within 5% of B1") requires V2-D / B1 steady-state throughput ≥ 0.95 **for every** capacity in
the five-capacity stratum. (b) Criterion 3 is checked over all six capacities. (c) Criteria 1–2 and H3 use the
five-capacity stratum; all six and C = 13 alone are also reported. (d) Replicates missing any required cell are
dropped, and the count is reported. (e) Holm's two families use the t-test p-value of V2-D versus V0 (five-capacity
stratum) for H1 and the smallest p among the three 2 × 2 effects for H2. (f) The permutation test is a sign-flip
test, exact up to 14 replicates and 10,000 draws with a fixed seed beyond that. (g) Convergence uses a ±1-slot band.
(h) Recovery requires the cap within ±1 of the new capacity from that point on and interactive SLO compliance ≥ 99%
in the following 10 s. (i) Zero-variance paired differences give p = 0 or 1 exactly, not NaN.

## 6. Analysis script gate

`experiments/e16/analyze.py` reads every complete run, excludes and lists the rest with reasons (no COMPLETE marker,
malformed record, failed status, failed saturation check), computes all §6 metrics in both windows, the registered
comparisons and the pilot report, and produces a byte-identical report on re-run. It is tested against synthetic
records with known answers (`tests/test_e16_analyze.py`, 30 tests). It has not been run on real E16 data.

## 7. Decisions for the author

- **D1.** Approve items 0–6 as written (record as Amendment 3 in `docs/21`)? Any threshold or constant you want
  changed should be changed here, before the pilot.
- **D2.** Additional reactive baselines. The two reactive baselines now in E16 (B3, B4) both react to **latency**.
  The database literature (`docs/16` §15) also describes **throughput**-driven controllers: a throughput-gradient
  hill-climb (VLDB 1992 summary of earlier work) and an ICDE-2006-style controller targeting the smallest cap within
  5% of peak throughput. Options: none (current), B5 only, B6 only, or both. Each adds about 6 × n runs per stage-1
  block (about 3 hours at n = 12) plus implementation and tests. They would be added to the plan before the pilot and
  would be reported as baselines, not tuned.
- **D3.** Whether the remaining reading of the three database papers (their experimental sections) must be finished
  before the pilot, or before submission.
