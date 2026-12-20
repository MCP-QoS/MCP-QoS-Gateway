# 21 — Model-Based, Tier-Aware Capacity Identification: Pilot Pre-Registration (E16)

**Status:** PRE-REGISTERED (FROZEN PRIOR TO DATA COLLECTION)  
**Date drafted:** 2026-10-28  
**Date frozen:** 2026-10-28 (author approval of the design, the §7 thresholds and Amendment 1 as written in §12)  
**Freeze commit:** `eb1de3e` (the protocol text at that commit differed from the original freeze text only by the hash line).  
**Amendments:** 1 (frozen with the protocol, §12); 2 (approved 2026-10-28, before any E16 data; §15; recorded in `c655878`); 3 (approved 2026-10-28, before the calibration and pilot; §16; recorded in `ff15e09`; probe event log and edge-case tests `4d7709b`, analysis script `462acb8`).  
**Amendment 4:** approved 2026-10-28 after the pilot and before any confirmatory run (§17, recorded in `3a02bfc`): confirmatory replications n = 12; pilot data in `1c15055`.  
**Evidence status:** everything produced so far (unit and property tests, the ideal-station replay, short smoke runs outside `results/e16/`) is *development evidence*. None of it is an E16 outcome, and no number from it may be quoted as a result. Passing tests show the code does what it was written to do, not that the design answers the research question.  
**Implementation commits (no E16 data collected as of these):** lane flag `d4576b5`; variants, AIMD baseline, B3 repair and harness `c9d0355`.  
**After freeze:** the design, thresholds, constants and analysis rules in this file may change only through a
numbered, dated amendment made before the data it affects. E16 implementation may begin only after the
prerequisites in §14 that precede coding are met.  
**Experiment ID:** `e16` (results under `results/e16/`, never under `results/e15*`)  
**Parent evidence:** E15 (`results/e15_api_blind.meta.json`: hidden C = 6, swept knee 6, QPC v1 settled
cap 8); E12 (pool of 10, settled cap 8); `docs/16-novelty-audit.md`; external audit of 2026-10-28.  
**Independence:** This protocol does not amend, and must not be read as amending,
`docs/17-phase3-pilot-design.md` or `docs/20-study-c-protocol.md`.

---

## 1. Motivation and scope

QPC v1 identifies a backend's operating cap by descending a coarse grid (`cap // 4`; see
`control/qpc_controller.py`). The grid can skip the true knee: with budget 32 it visits 32 → 8 → 2 → 1.
Probing also runs on live traffic, so interactive requests share the backend while the cap is explored
(full-run unmasked p99 of ~365–383 ms in E7 versus ~86 ms steady state).

### 1.1 Analytic prediction for V0 (to be verified, not a result)
Replaying the unmodified `_Probe.step` logic on an ideal work-conserving station
(X(cap) = rate · min(cap, C), noise-free) predicts these settled caps for QPC v1:

| True C | 3 | 5 | 6 | 7 | 10 | 13 |
|---|---|---|---|---|---|---|
| Predicted V0 settled cap | 2 | 8 | 8 | 8 | 8 | **32** |
| Predicted signed error | −1 | +3 | +2 | +1 | −2 | **+19** |

The replay reproduces the two empirical observations we have (C = 6 → 8 in E15; pool of 10 → 8 in E12),
which raises, but does not establish, confidence in the other entries. With ±15% multiplicative noise the
replay's modal outcomes were unchanged except that C = 3 settled at 2 or 8 and C = 13 at 32 or 8.
The prediction for **C = 13** is that the probe reaches 8, sees X(8)/X(32) ≈ 0.62 < `KNEE_RATIO` 0.65,
treats that as a decisive drop, and settles back at the budget cap, i.e. it does not throttle at all. Any
capacity of 13 or more is predicted to behave this way. If confirmed, this is a limitation of QPC v1
that should be reported, and it means a large share of V0's error in this pilot would come from one
cell; the decision rules in §7 are written to prevent that single cell from deciding the outcome.
The replay script will be committed under `experiments/e16/` at freeze.

### 1.2 Scope
This pilot asks whether two changes address two observed weaknesses **at acceptable cost**, and whether
they beat a much simpler fix. A null or negative result is acceptable and reportable.

**Not in scope:** semantic backpressure (Study C), agent behaviour (Studies A/B), and any claim about
real third-party APIs. All E16 runs use the repository's `backends/api_stub` bounded-concurrency
server; results must be labelled "controlled stub" every time they are reported.

## 2. Hypotheses and possible outcomes

- **H1 (identification accuracy).** A confidence-aware, model-based identifier (V2) has lower mean
  absolute cap error than QPC v1 (V0) and than a coarse-then-bisect baseline (V1).
- **H2 (probing safety, factorial).** Two separable changes reduce interactive SLO violations during
  the identification window: (a) probing **upward** from a low cap instead of downward from the
  budget cap, and (b) a **reserved interactive lane** inside a fixed total cap. H2 compares them
  without changing the total backend concurrency (§12.4).
- **H3 (complexity must be earned).** If V1 (bisection) is within the margin in §7 of V2, V2 is
  rejected as unnecessary complexity and V1 is reported as the result.

| Outcome | Condition | Consequence |
|---|---|---|
| A | V2 satisfies H1 and clears the V1 margin | The model-based identifier is a candidate contribution. |
| B | V1 is within the margin of V2 | Bisection is the stronger engineering result; V2 is rejected. |
| C | Neither V1 nor V2 reliably identifies capacity or meets the throughput bound | The approach needs further development; report as negative. |

None of A, B or C is presumed. A lower cap error and fewer SLO violations establish an empirical
advantage under the tested conditions; they do not establish theoretical safety or priority over prior
work.

## 3. Variants (controllers under test)

| ID | Name | Description | Code status |
|---|---|---|---|
| V0 | QPC v1 | `control/qpc_controller.py` at the commit recorded at freeze. **Unchanged.** | Exists |
| V1 | Coarse + bisect | V0's coarse descent until a drop is detected, then bisection between the last lossless and first lossy cap (§12.1). | To write |
| V2-D | Model-based, descending | Hinge-model fit with bootstrap interval (§12.2), descending probe schedule from the budget cap. Called **V2** in H1. | To write |
| V2-A | Model-based, ascending | Same identifier, ascending probe schedule from cap 2 (§12.3). | To write |
| V2-D+L | V2-D with reserved lane | Same cap trajectory as V2-D; interactive lane inside the total cap (§12.4). | To write |
| V2-A+L | V2-A with reserved lane | As V2-A plus the lane. | To write |
| B1 | Static oracle | Fixed cap = true C (uses foreknowledge; upper reference). | Config only |
| B2 | Static natural guess | Fixed cap = 8. | Config only |
| B3 | Gradient limiter | `experiments/adaptive_limiter.py`, unchanged. | Exists |
| B4 | AIMD limiter | Specified in §12.6; labelled **"AIMD-style, not HiveMind"**. | To write |

V0 and B3 must not be modified. New variants live in new files. The lane requires a flag in the data
plane; its default must leave behaviour bit-identical, enforced by a regression test (§12.4).

## 4. Design

### 4.1 Stages
- **Stage 1 (H1, H3):** V0, V1, V2-D, B3, B4 and references B1, B2, at each C ∈ {3, 5, 6, 7, 10, 13}.
- **Stage 2 (H2):** the 2 × 2 {V2-D, V2-A} × {no lane, lane} at C ∈ {6, 10}.
- **Stage 3 (recovery):** capacity shifts `10 → 4` and `4 → 10` via `POST /admin/concurrency`, for V0,
  V1, V2-D, B3, B4 and references B1, B2.

### 4.2 Workload and run length
Workload as in E15 (6 interactive agents with 120 ms think, 44 batch, 6 background; SLO 300 ms at 99%).
Run length is longer than E15's 40 s because descending and ascending probes need time: static and
Stage 2 runs last **90 s**, steady-state window `t ≥ 60 s`; shift runs last **150 s** with the resize at
`t = 75 s`, steady-state window `t ≥ 120 s`. Windows are fixed here and not tuned.

### 4.3 Saturation calibration (before any counted run)
For every C, at cap 32 the stub's mean internal queue wait must be at least 0.5 × the mean service
time; otherwise the load does not saturate that C. If it fails at any C (most likely C = 13), the agent
mix is increased once, for all variants, and recorded in the freeze commit.

### 4.4 Replication: internal pilot, then fixed n (resolves the power issue)
The run is the unit, and V0 is nearly deterministic (E15 gave 8.0 ± 0.0 over 5 runs), so power depends
on the variance of V1/V2. That variance is unknown. A power calculation (paired replicate-level design,
SD of the per-replicate difference = √2·σ/√6 with σ the per-run SD of absolute error; two-sided
α = 0.025 for Holm over two families) gives:

| n | δ=0.5, σ=0.5 | δ=0.5, σ=1.0 | δ=0.5, σ=1.5 | δ=1.0, σ=1.0 | δ=1.0, σ=1.5 |
|--:|--:|--:|--:|--:|--:|
| 5 | 0.66 | 0.20 | 0.10 | 0.66 | 0.34 |
| 8 | 0.96 | 0.41 | 0.19 | 0.96 | 0.67 |
| 12 | 1.00 | 0.66 | 0.32 | 1.00 | 0.90 |
| 16 | 1.00 | 0.82 | 0.45 | 1.00 | 0.98 |

Five replications are therefore insufficient unless σ is small. Procedure:
1. **Internal pilot:** V1 and V2-D, C ∈ {6, 13}, 3 runs each (12 runs). Estimate σ.
2. **Fix n** by the rule: the smallest n in {8, 12, 16} giving power ≥ 0.80 for δ = 0.5 slot at the
   pilot σ; if even 16 does not reach 0.80, use 16 and record the shortfall as a limitation.
3. **Confirmatory runs** are fresh runs. Internal-pilot runs are reported but **excluded** from the
   confirmatory analysis. The same n applies to all variants; B1 and B2 use n = 5 as references.
4. The rule, δ = 0.5 and the n candidates are fixed at freeze; they are not revisited after seeing
   confirmatory data.

Approximate machine time at n = 12: about 22 hours (about 420 Stage 1 runs, 96 Stage 2 runs, 140
Stage 3 runs, each followed by about 15 s of stack setup).

### 4.5 Randomization
Condition order is randomized per replicate with a recorded seed; each run starts a fresh stack (stub,
server, proxy). Replicate r uses the same seed position for every variant at a given C (paired design).

## 5. Dual-window reporting

Every time-dependent metric is reported in both windows and never mixed: **steady state** (§4.2) and
**full run** (including the identification transient). The project rule on online controllers applies.

## 6. Metrics

| Metric | Definition | Role |
|---|---|---|
| Absolute cap error | `|ĉ − C|`, ĉ = cap in force at the end of the run | **Primary for H1** |
| Signed cap error | `ĉ − C` | Direction |
| Overshoot / undershoot rate | fraction of runs with ĉ > C / ĉ < C | Secondary |
| Convergence time | first time after which the cap stays within ±1 of its final value | Secondary |
| Identification-window violation fraction | fraction of interactive calls with latency > 300 ms or failed, for `t` from 0 to the variant's convergence time | **Primary for H2** |
| Interactive SLO compliance, p99 | steady-state and full-run | Secondary |
| Probing overhead | requests issued while the cap was below its final value; probe-driven cap changes | Secondary |
| Throughput lost while probing | `1 − X_probing / X_final` from `/control/state` | Secondary |
| Batch + background throughput cost | relative change versus the same variant without the lane | Bound for H2 |
| Recovery time after shift | resize until the cap is within ±1 of the new C and compliance is back at target | Secondary |
| Oscillation | direction reversals of the cap after convergence | Secondary |
| Fallback rate (V2 only) | fraction of runs in which the model fit failed and V1 behaviour was used | Secondary |

A failed call counts as non-compliant. Ground truth for C is the configured stub concurrency, checked
through `/healthz` and cross-checked by the independent knee sweep (`experiments/e12_blind_id._knee`),
which must agree within ±1; any disagreement is reported.

## 7. Decision rules (set before any data)

Thresholds are the author's proposals at draft time and are fixed at freeze. All criteria use
replicate-level paired differences (matched on C and seed position).

**Capacity strata.** V0's predicted pathology at C = 13 (§1.1) must not decide the outcome alone.
Every H1 comparison is therefore reported three ways: all six capacities, the five capacities
excluding C = 13, and C = 13 alone. The criteria below apply to the **five-capacity** analysis.

**H1 supported only if all hold:**
1. V2-D's mean absolute error is ≥ 30% lower than V0's, 95% CI of the difference excluding 0.
2. V2-D's mean absolute error is ≥ 15% lower than V1's, 95% CI excluding 0.
3. In no individual capacity is V2-D worse than V0 by more than 1 slot.
4. V2-D's steady-state throughput is within 5% of B1.

**H3 (reject V2):** if V1's error is within 10% (relative) of V2-D's, or V2-D fails criterion 3 or 4,
V2 is rejected and V1 is reported as the contribution.

**H2 supported only if**, in the 2 × 2 at C ∈ {6, 10}, a given change (ascending probing, or the lane)
lowers the identification-window violation fraction by ≥ 50% relative to its counterpart (95% CI
excluding 0), **and** batch + background throughput cost is ≤ 10%. Each of the two main effects and
their interaction is reported; no effect is credited to the lane if ascending probing alone explains it.

**Reporting regardless of outcome:** all runs, all cells and variants, including failures, with per-run
values and run-level intervals. No cell with fewer than n valid runs is silently dropped.

## 8. Statistics

- Unit: the independent execution run. Replicate-level difference d_r = mean over capacities of the
  paired absolute-error difference; t-based 95% intervals on d_r; permutation test (10,000 shuffles)
  as a robustness check.
- Multiplicity: two primary families (H1: absolute cap error; H2: identification-window violation
  fraction), Holm correction at α = 0.05. Secondary metrics are descriptive.
- No early stopping and no extension of replications after looking at confirmatory data; any addition
  requires a numbered, dated amendment made before those runs.

## 9. Exclusions

A run is invalid only if the stack failed to start, the stub's configured C did not match the request,
or the saturation check (§4.3) failed. Invalid runs are re-run once with the same seed and both
attempts are recorded. No run is excluded because of its outcome.

## 10. Reproducibility

- Harnesses in `experiments/e16/`, output in `results/e16/`, one `*.meta.json` per run (variant, C,
  seed, git commit, durations, warm-up, command line).
- E15 files, `results/pilot/` and `paper/tex/main.tex` are not modified.
- SHA-256 manifests for raw files per batch, in the style of `results/pilot/study_a_manifest.sha256`.
- One analysis script from raw files to tables; tables are regenerated, not hand-edited.
- Freeze commit hash recorded here before the first counted run.

## 11. Prior-art review (2026-10-28)

Seven web searches in total (standard mode; two restricted to arxiv.org), aimed at primary or
near-primary sources. This is a bounded pass, not a systematic review.

| Source | Relevance | Implication for this pilot |
|---|---|---|
| Schroeder & Harchol-Balter, ICDE 2006, and the Waterloo thesis *Automatically Tuning Database Server Multiprogramming Level* | Find the lowest MPL that gives near-optimal throughput; a too-low MPL under-uses resources, a too-high one loses scheduling control | **Closest ancestor of H1.** The objective of V2 is essentially this. Online MPL adaptation is not new. |
| Moenkeberg & Weikum, VLDB 1992 (self-tuning load control); a VLDB 1994 feedback paper on MPL with per-class response-time goals (`vldb.org/conf/1994/P072.PDF`; authors not verified here) | Adaptive MPL, including per-class goals | Class-aware adaptive concurrency has database precedent; check the 1994 paper before claiming tier-aware control is new. |
| Belgian OR journal paper on the knee criterion for admission | Knee criterion as a static/dynamic admission policy | "Knee" is established terminology. |
| Commercial: SQL Anywhere automatic MPL | Throughput-driven automatic MPL | Product precedent. |
| BBR (Cardwell et al., ACM Queue 2016; IETF `draft-ietf-ccwg-bbr`) | ProbeBW cycles periodically probe above the estimated bandwidth (gain 5/4) then drain (3/4) | Periodic up/down probing around an estimate is established in transport; V2-A is not new as a technique. |
| LEDBAT (RFC 6817) | Delay-based low-priority "scavenger" transport that yields to other traffic | Low-priority background use of spare capacity has transport precedent. |
| USL literature on arXiv (e.g. 0808.1431, 1105.4301) | Throughput-versus-concurrency curve fitting | Curve fitting for concurrency is established, mostly offline; V2's hinge fit is not a new model class. |
| HiveMind (2604.17111) | Proxy with admission control, AIMD, priority queuing; its ablation suggests retry coordination mattered more than admission alone (search summary, not verified) | Nearest agent-proxy baseline; B4 is only "AIMD-style". |
| CONCUR (2601.22705); US7792025B2 (probe-and-recalibrate admission); patent on priority-aware RPC admission | Adjacent | Already tracked in `docs/16`. |

**Conclusion of this pass.** No source found combines all of: an MCP gateway, SLO tiers, active
capacity identification, and an interactive-protected probe. But each ingredient, and the *objective*
of finding the lowest concurrency with near-optimal throughput, has clear precedent in the database
MPL, transport and USL literatures. The contribution therefore cannot be "model-based plus
low-priority probing". It is whatever E16 shows the mechanism does better than bisection, and under
which conditions, in the MCP tool-serving setting. **Required before any novelty claim:** read the
1992/1994 VLDB papers and the ICDE 2006 paper in full, and record the result in `docs/16`.

## 12. Amendment 1 (APPROVED by the author, 2026-10-28; frozen with this protocol)

### 12.1 V1: coarse + bisect
1. Run V0's descent unchanged until its pairwise test (`KNEE_RATIO` 0.65) declares a drop between a
   lossless cap `hi` and a lossy cap `lo`.
2. Define the plateau `X_plat` as the median of X over the recorded caps ≥ `hi`.
3. Bisect on the integer interval (`lo`, `hi`]: probe `mid = ⌊(lo + hi)/2⌋`, dwell as V0; call `mid`
   lossless if X(mid) ≥ 0.85 · `X_plat` (two consecutive dwell windows), else lossy. Stop when the
   interval width is 1. Output the smallest lossless cap.
4. The 0.85 level is a design choice, chosen to sit between the ±5% plateau noise seen in the E15
   sweep and the ~33% drop per slot at small C. It is fixed at freeze.

### 12.2 V2-D: hinge model, bootstrap, fallback
- **Model:** `X(c) = X_max · min(c, k) / k` (work-conserving rise to a knee `k`, then a plateau).
  Chosen because it is the shape the existing probe already assumes; no new physics is claimed.
- **Schedule:** descending geometric levels with ratio 0.75 from the budget cap (32, 24, 18, 14, 10,
  8, 6, 5, 4, 3, 2, 1), dwell as V0. Stop after two consecutive levels with X < 0.8 · `X_plat`
  (`X_plat` = median X of the top three levels).
- **Fit:** non-linear least squares on per-interval (cap, X) observations.
- **Interval:** B = 500 bootstrap resamples of intervals within each cap level; take the 25th
  percentile of the refit knee `k̂`. **Operating cap** = max(1, round(`k̂_25`)).
- **Fit-failure rule (fallback to V1):** fewer than 4 distinct caps with ≥ 2 on the plateau side;
  residual R² < 0.8; or bootstrap interval width > 0.5 · `k̂`. The event is logged and counted.
- **Parameters** (ratio 0.75, 0.8, q = 25%, B = 500, R² 0.8) are fixed here and not tuned on E16 data.

### 12.3 V2-A: ascending schedule
Start at cap 2; multiply by 1.5 (minimum +1) while `X_new ≥ 1.15 · X_prev`; at the first level that
fails, probe two more levels as confirmation, then fit as in §12.2. Ascending probing never admits
beyond the final cap before the plateau is reached, at the cost of lost throughput while ramping.

### 12.4 Reserved lane and the resource-budget confound
- **Total cap is the same across lane / no-lane.** The lane re-allocates slots *inside* the identified
  cap `c`; it adds none. The backend therefore sees the same total concurrency trajectory `c(t)` in
  V2-X and V2-X+L. Throughput `X(c)` is measured in aggregate and is unaffected by who occupies a slot.
- **Rule:** reserve `r = max(1, ⌊0.25 · c⌋)` slots for the interactive tier. Interactive requests may
  use any free slot up to `c`; non-interactive requests may use at most `c − r`. Reserved slots are
  **not** lent to other tiers (strict reservation), so protection is not eroded by borrowed slots;
  the throughput cost of idle reserved slots is measured (batch + background throughput cost, §6).
- **Implementation constraint:** a flag in the data-plane admission gate, default off. A regression
  test must show that with the flag off, scheduling and admission decisions are identical to the
  current code on a recorded trace. The change must be committed and the commit hash recorded before
  E16 data, and must not alter V0 or B3 behaviour.
- **Confound addressed:** H2 is a factorial (direction × lane), so any benefit from reducing
  over-admission by probing upward is attributed to ascending probing and not to the lane.
- **Residual caveat:** when interactive demand is low, strict reservation under-uses the backend.
  This is a cost we report, not hide.

### 12.5 Saturation check for C = 13
Per §4.3. Recorded outcome, and any one-time change to the agent mix, are added to the freeze commit.

### 12.6 B4: AIMD-style limiter
Interval 1 s, start at the budget cap (as B3). Each interval: if backend round-trip time exceeds
2.0 × a decaying running minimum of the min service time (same estimator as B3), set
`cap ← max(1, ⌊0.5 · cap⌋)`; otherwise `cap ← min(32, cap + 1)`. Equal WFQ weights (payload-agnostic).
It is an AIMD limiter written for this study and is **not** HiveMind.

## 13. Risks and honest limits (recorded at freeze)

- Controlled stub only; no inference about third-party APIs.
- σ is unknown until the internal pilot; if power is below 0.80 at n = 16, the result is reported as
  underpowered and not as evidence of equivalence.
- The 0.85 bisection level, the hinge model and the bootstrap quantile are design choices; a different
  but reasonable choice could change the V1 versus V2 margin.
- The V0 prediction in §1.1 is a replay of code on an ideal station, not a measurement.
- The reserved lane may cost batch throughput; the 10% bound is a judgement call.
- Thresholds in §7 and the constants in §12 are fixed at freeze and not tuned afterwards.

## 14. Prerequisites and order of work (after freeze)

Before any E16 code is written:
1. Commit this frozen protocol and record the commit hash in the header and §10.
2. Commit the two analysis scripts (`experiments/e16/replay_v0_prediction.py`, `experiments/e16/power_calc.py`)
   that produced the §1.1 prediction and the §4.4 table.
3. Read in full, and summarise in `docs/16-novelty-audit.md`: Schroeder & Harchol-Balter (ICDE 2006),
   Moenkeberg & Weikum (VLDB 1992), and the VLDB 1994 per-class MPL feedback paper. This is required
   before any novelty claim; it does not change the design here, but it may change what is claimed.

Before the first counted run:
4. Implement the data-plane lane flag (default off) and its bit-identical regression test; commit it
   separately from the E16 harnesses and record the hash.
5. Implement V1, V2-D, V2-A and B4 in new files; V0 and B3 stay untouched.
6. Run the saturation calibration (§4.3) and the internal pilot (§4.4); fix n by the stated rule.
7. Only then start counted runs, in randomized order, writing SHA-256 manifests per batch.

## 15. Amendment 2 (APPROVED by the author, 2026-10-28; made before any E16 data was collected)

Origin: problems and ambiguities found while building the frozen design. Full rationale, tables and
the options that were *not* adopted are in [21a](21a-e16-amendment-2-draft.md). No threshold in §7 and no
constant in §12 other than those named below is changed.

**A1 — B3 repair.** `experiments/adaptive_limiter.py` sent `caps={backend: cap, "external_api": 8}`; with
`--backend external_api` the duplicate key pinned the cap at 8 forever. It now sends only `{backend: cap}`
when `backend == "external_api"` and is otherwise byte-identical (`tests/test_limiter_caps.py`). The
algorithm is unchanged. This supersedes "B3 … unchanged" in §3 to the extent of this repair.

**B1 — V1 bracket revalidation.** In §12.1, before bisecting, revalidate `hi`: while
`X(hi) < 0.85 · median X(recorded caps > hi)`, set `lo ← hi` and `hi ←` the next recorded cap above, then
bisect as specified. This also governs V2's fallback ("behave like V1"). Noise-free on the ideal station V1
now settles at 3, 5, 6, 6, 9, 12 for C = 3, 5, 6, 7, 10, 13 (frozen V1: 2, 5, 6, 6, 8, 12).

**Clarifications C1–C9 (document implemented behaviour; no thresholds change).**
1. V2 per-level observations are the estimator's smoothed per-cap throughput, sampled once per interval,
   three per level; the bootstrap therefore understates uncertainty (a stated limitation).
2. The hinge fit is profile least squares on a 0.25-slot knee grid (closed-form plateau, ties to the
   smallest knee).
3. A fit with no level below the fitted knee is unidentifiable and triggers the fallback.
4. Fallback applies QPC v1's pairwise 0.65 test to the recorded levels and bisects the bracket; if no drop is
   found it settles at the smallest recorded level within 0.85 of the plateau.
5. V2 anchors the shift detector on the first reading at the settled cap (a model-chosen cap may not be a
   visited level); detector thresholds (0.40, streak 5) are QPC v1's.
6. After a detected shift V1 and V2-D restart from `min(budget, 2 × old cap)`; V2-A restarts from cap 2.
7. A capacity increase is not detectable by this detector in any probing variant (V0 included); "not
   recovered" for the `4 → 10` shift is a reportable outcome.
8. B1 in shift runs is the static cap at the pre-shift C; B2 stays 8.
9. The lane is enabled by `QOS_LANE_FRACTION` read at gate creation (default 0 = off); strict reservation
   `r = min(max(1, ⌊0.25·c⌋), c − 1)`, `r = 0` for `c < 2`.

**Effect on the plan.** B3 is included in all plans. With B3, the stage-1 plan at n = 12 has 420 runs
(about 12 hours of machine time).

## 16. Amendment 3 (APPROVED by the author, 2026-10-28; made before the calibration and the pilot)

Origin: external review of 2026-10-28 and pre-pilot validation. Rationale and the discussion of options are in
[21b](21b-e16-amendment-3-draft.md); where 21b and this section differ, this section governs. No hypothesis, §7
threshold or §12 constant is changed. Decision D2 (extra baselines): **none**. Decision D3 (finishing the
experimental sections of the three database papers) is **not decided** and does not gate the pilot; it must be
settled before submission.

**3.1 Identification is not change detection (Stage 3).** The shared detector watches throughput at the settled
cap. A capacity cut (10 → 4) is detected by every variant; a growth (4 → 10) is invisible to an identifier that
settled at the true capacity but visible to one that over-admits (QPC v1 settles at 8 for C = 4). No new detector
is added. Rules: (a) report detection delay, post-detection convergence time and recovery time separately, with the
detected and recovered fractions; (b) `4 → 10` runs are descriptive only and are excluded from the confirmatory
families; (c) confirmatory Stage 3 statements are limited to the `10 → 4` cut and are described as recovery given a
common detector; (d) a different detector would need its own amendment and its own runs.

**3.2 Baseline validation and documented differences.** The probes are tested for staying inside `[1, 32]`,
settling on random curves (capacities 1–40, noise 0–20%), flat curves, capacities above the budget, and
termination of V1's bracket revalidation. Differences in probing time and in the lowest testable cap (V2-A starts at
cap 2) are kept and reported, not equalised. All variants share workload, run length, budget cap, dwell and control
interval. B3 is not tuned; its measured behaviour is reported as is.

**3.3 The pilot is a protocol check.**
- *Validity:* a pilot run is valid iff the stack came up with the requested stub concurrency, the attempt status is
  `ok`, `rows.csv`, `state.jsonl` and (for controller variants) `controller.jsonl` are present and non-empty, and
  the calibration for that C passed. Invalid runs are re-run once. If more than 2 of the 12 remain invalid, the pilot
  is repeated after the cause is fixed and recorded; no confirmatory run starts.
- *Readable quantities:* `python -m experiments.e16.analyze pilot` emits only validity counts, the V2-D fallback
  rate and a conservative per-run SD of absolute error. It prints no between-variant means or differences.
- *Fixing n:* σ̂ is the larger of V1's and V2-D's pooled within-cell SD of absolute error, inflated to its one-sided
  80% upper confidence bound (chi-square). n is the smallest value in {8, 12, 16} with power ≥ 0.80 to detect
  δ = 0.5 slot in the replicate-level paired test (α = 0.025 per family, Holm over two families). If none qualifies,
  n = 16, the study is labelled **underpowered**, H1 is exploratory, and claims are limited to effects at least as
  large as the smallest δ that n = 16 detects. n is written into this document with the pilot's hash before the
  first confirmatory run, pilot runs are excluded from the confirmatory analysis, and the rule is not revisited
  once confirmatory data exist.
- *If C = 13 does not saturate the stub:* double the batch agents once, for every variant and every C, re-run the
  calibration and record the change. If C = 13 still fails, drop it from the confirmatory design (reported
  descriptively; V0's predicted C = 13 behaviour becomes untested; `n_caps` in the power calculation becomes 5).

**3.4 Lane resource accounting.** Both arms of a lane comparison use the same identifier and the same rule for the
total cap `c(t)`; the lane re-allocates slots inside `c` and adds none. For every run, report entitled slots per tier
(interactive `c`; non-interactive `c − r`), completed throughput per tier and in total (steady and full run),
interactive latency, time-averaged in-flight concurrency per tier from the proxy trace (Little's law, full run),
and the cost of protection as the relative loss in non-interactive and in total throughput. The H2 rule is
unchanged (≥ 50% fewer identification-window violations; batch + background cost ≤ 10%); total-throughput cost is
reported but is not an extra gate.

**3.5 Analysis interpretations fixed in `experiments/e16/analyze.py`.** (a) H1 criterion 4 requires V2-D / B1
steady-state throughput ≥ 0.95 for every capacity in the five-capacity stratum. (b) Criterion 3 is checked over all
six capacities. (c) Criteria 1–2 and H3 use the five-capacity stratum; all six and C = 13 alone are also reported.
(d) Replicates missing a required cell are dropped and counted. (e) Holm's two families use the t-test p-value of
V2-D versus V0 (five-capacity stratum) for H1 and the smallest p among the three 2 × 2 effects for H2. (f) The
permutation test is sign-flip, exact up to 14 replicates and 10,000 draws with a fixed seed beyond. (g) Convergence
uses a ±1-slot band. (h) Recovery requires the cap within ±1 of the new capacity from that point on and interactive
SLO compliance ≥ 99% in the following 10 s. (i) Zero-variance paired differences give p = 0 or 1, not NaN.

**3.6 Analysis-script gate.** `experiments/e16/analyze.py` reads every complete run; excludes and lists the rest
with reasons; computes all §6 metrics in both windows, the registered comparisons and the pilot report; and
reproduces its report byte for byte. It is tested on synthetic records with known answers
(`tests/test_e16_analyze.py`) and has not been run on real E16 data.

## 17. Amendment 4 (APPROVED by the author, 2026-10-28; after the internal pilot, before any confirmatory run)

**Pilot (docs/21 §4.4, §16 3.3).** Calibration passed for all six capacities (`docs/21c`). The 12-run internal pilot
(V1 and V2-D, C ∈ {6, 13}, 3 runs each; plan `results/e16/plan_pilot.json`, seeds recorded there) ran at code commit
`4f5b686` with a clean tree. All 12 runs were valid on the first attempt; the V2-D fallback rate was 0.0. The
restricted report (`results/e16/pilot_report.json`) gives a conservative per-run SD of absolute error
σ̂ = 0.636 (80% one-sided upper bound; 4 degrees of freedom per variant).

**What the rule gave.** The prespecified rule (§16 3.3) selects the smallest n in {8, 12, 16} with power ≥ 0.80 for
δ = 0.5 slot: **n = 8** (power 0.814).

**Decision: n = 12 for the adaptive variants.** This deliberately departs from the rule's output, and is recorded as
such. Reason: the variance estimate rests on only 4 degrees of freedom per variant and n = 8 is borderline.
Power at δ = 0.5 slot falls from 0.81 (σ = 0.64) to 0.73 (σ = 0.70) and 0.60 (σ = 0.80) at n = 8, but stays at
0.97, 0.94 and 0.86 at n = 12. The extra replications cost about 6 hours of machine time and protect against an
underpowered study. The reasoning uses variance only: no between-variant mean or difference from the pilot has
been examined, and none will be used to choose or tune anything.

**Consequences.**
- Adaptive variants (V0, V1, V2-D, B3, B4 in stages 1 and 3; the four 2 × 2 variants in stage 2): **n = 12**.
  References B1 and B2 keep n = 5.
- Confirmatory plans (seed 16): stage 1 = 420 runs, stage 2 = 96 runs, stage 3 = 140 runs (about 12.2 + 2.8 + 6.4 =
  21.4 hours of machine time).
- Pilot runs are reported but **excluded** from the confirmatory analysis. The rule is not revisited once any
  confirmatory data exist. No hypothesis, §7 threshold, §12 constant or §16 analysis interpretation is changed.
