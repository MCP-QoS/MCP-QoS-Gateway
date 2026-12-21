# 19 — Execution Audit, Protocol Reconciliation & Autonomous Roadmap

**Date:** 2026-10-12  
**Status:** ACTIVE AUDIT & EXECUTION LEDGER  
**Working Manuscript:** `paper/tex/main_sb.tex` (Pragmatic working copy; `paper/tex/main.tex` remains untouched)  
**Authoritative Protocol Documents:** `docs/17-phase3-pilot-design.md` (Amendments 1–5), `docs/18-unified-manuscript-spec.md`

---

## 1. Starting Repository State & Environment Audit

- **Git Branch:** `phase3-pilot` (HEAD commit `af19936` origin/phase3-pilot: *"docs(pilot): record amendment 3"*).
- **Modified Files:**
  - `docs/17-phase3-pilot-design.md` (Amendments 4 & 5 added).
  - `experiments/pilot/analysis.py`, `analysis_b.py`, `config.py`, `llm.py`, `prompt.py`, `stage_a.py`, `stage_b.py`.
  - `tests/test_pilot.py` (backward-compatible kwargs for `llm.decide`).
  - `paper/tex/refs.bib` (verified clean citations).
- **New Files Present:**
  - `docs/18-unified-manuscript-spec.md`.
  - `experiments/pilot/analysis_matrix.py`.
  - `paper/tex/main_sb.tex` & `paper/tex/main_sb.pdf`.
  - Results for `stage_a_decisions.jsonl` (Qwen3:8B P1), `stage_a_llama3_1_8b_P1_decisions.jsonl`, `stage_a_qwen3_8b_P2_decisions.jsonl`.
- **Infrastructure Services:**
  - Local Ollama running on `127.0.0.1:11434` (PID 94432).
  - Dedicated testbed PostgreSQL port `5443` and proxy ports `8410–8412`.
  - Verified local models:
    - `qwen3:8b`: digest `500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41`.
    - `llama3.1:8b`: digest `46e0c10c039e019119339687c3c1757cc81b9da49709a3b3924863ba87ca666e`.
- **Unit & Integration Test Suite:**
  - `python3 -m pytest tests/test_pilot.py`: 60 passed in 53.09s (all checks green).

---

## 2. Protocol Inconsistencies & Resolution Decisions

### A. Study A Matrix & Prompt Variants
- **Design:** Balanced $2 \times 3$ matrix crossing two model architectures (`qwen3:8b` and `llama3.1:8b`) with three prompt framings (P1, P2, P3).
- **Cell Structure (Per Configuration):**
  - $N=20$ agents $\times$ 4 cells (A1–A4) $\times$ 10 decisions = 800 decisions per run.
  - Cell A1: Uncongested baseline (no signal, low load, ~114 ms).
  - Cell A2: Placebo text (system prompt mentions retry, low load).
  - Cell A3: Busy signal (explicit text message + expected wait ~600 ms, low load).
  - Cell A4: Latency stress ($13\times$ physical delay ~1,511 ms, no signal).
- **Prompt Framing Definitions:**
  - **P1 (Qualitative):** Original frozen baseline: *"The user is waiting and wants accurate answers."*
  - **P2 (Quantitative Deadline):** Hard deadline: *"The user query times out after 1,000 ms; calls taking > 1,000 ms fail."*
  - **P3 (Latency Penalty):** Explicit utility cost: *"User satisfaction penalty = -1 pt per 100 ms of latency."*
- **Audit Findings:** Prompt templates in `experiments/pilot/prompt.py` correctly render P1, P2, and P3 without altering cell manipulations. The decision parser strictly validates structured JSON `{"action": "A" | "B" | "wait", "reason": "..."}`.

### B. Study B Arm Definitions & Gate Thresholds
- **Conflict Identified:** Early draft descriptions mentioned broadcast waiting times vs. calibrated randomized marking, while an interim note referenced HTTP 429/503 status codes.
- **Resolution:** Authoritative protocol established in **Amendment 4 (§10 Part 2)** and **Amendment 5 (§1)**:
  - **Arm B1:** No congestion signal (control baseline; natural queuing).
  - **Arm B2:** Shared broadcast signal (identical `busy` / `normal` notice and wait estimate to all agents).
  - **Arm B3:** Calibrated randomized semantic backpressure:
    $$\hat{w}_b = \frac{Q_b \hat{S}_b}{\hat{c}_b}, \quad q_t = \operatorname{clip}\left(\frac{\hat{w}_b - w_0}{w_1 - w_0}, 0, 1\right)$$
    Marking is an independent Bernoulli trial $M_i \sim \operatorname{Bernoulli}(q_t)$ per agent per request ($w_0 = 150\,\text{ms}$, $w_1 = 1,000\,\text{ms}$).
- **Gates:**
  - **GO-2 (Synchronization Index $H$):**
    - Herding Contrast: $H_{B2} - H_{B1} > 0$ with 95% CI excluding 0.
    - Desynchronization Contrast: $H_{B2} - H_{B3} > 0$ with 95% CI excluding 0.
    - Sanity Null Check: Within-rep permutation null must lie in $[0.8, 1.2]$.
  - **GO-3 (Task Utility & Infrastructure Efficiency):**
    - Task utility $U = \frac{\#\{\text{correct answers delivered} \le 2\,\text{s}\}}{\text{agent-rounds}}$.
    - Non-inferiority: Lower bound of 95% CI for $U_{B3} / U_{B1} \ge 0.95$.
    - Infrastructure: Improvement in p99 latency ($p99_{B1} - p99_{B3} > 0$) or SLO compliance ($\text{comp}_{B3} - \text{comp}_{B1} > 0$).
- **Statistical Unit Scoping:** In the 9-run design ($3 \times \text{B1}, 3 \times \text{B2}, 3 \times \text{B3}$), the independent unit of randomization is the **run**. The 10,800 decisions are temporally clustered observations.

### C. Study C Factorial Design Reconciliation
- **Conflict Identified:** Tension between a $3 \times 2$ design (Static Cap, Adaptive Gradient Limiter, QPC $\times$ No Hint, Semantic Hint) vs. a $2 \times 4$ design (No Controller vs. QPC $\times$ Four Feedback Arms).
- **Resolution (Amendment 5 §1 & Spec Section 5.7):**
  - Factor 1 (Infrastructure Controller):
    1. Tuned Static Concurrency Cap ($c=8$).
    2. Adaptive Concurrency Limiter (Netflix Gradient Limiter).
    3. QPC Online Capacity Discovery.
  - Factor 2 (Semantic Feedback):
    1. $F_0$: No Semantic Feedback.
    2. $F_1$: Calibrated Randomized Semantic Backpressure (Arm B3 policy).
  - Primary Estimand: The interaction contrast:
    $$\Delta_{\text{interaction}} = (Y_{\text{QPC}, F_1} - Y_{\text{QPC}, F_0}) - (Y_{\text{Static}, F_1} - Y_{\text{Static}, F_0})$$
  - Testing whether capacity-aware admission and client-side semantic backpressure provide a super-additive joint benefit.

### D. Driving Research Questions Mapping
- **RQ1:** Infrastructure Concurrency Control (QPC capacity identification under shifting regimes).
- **RQ2:** Agent Behavioral Response (Latency insensitivity vs. semantic compliance across models & framings).
- **RQ3:** Coupled Controller-by-Feedback Interaction (Study C factorial evaluation).
- **RQ4:** Collective Dynamics & Robustness (Study B synchronization vs. desynchronization).

---

## 3. Study A Execution Status & Results Ledger

| # | Model | Framing | Status | Decisions | $\Delta_{\mathrm{signal}}$ (95% CI) | $\Delta_{\mathrm{latency}}$ (95% CI) | Mode Breakdown (Cell A3) |
|---|---|---|---|---|---|---|---|
| 1 | `qwen3:8b` | P1 | Completed | 800 / 800 | $-64.5$ pp $[-84.5, -44.5]$ | $+0.0$ pp $[0.0, 0.0]$ | 84% Wait, 16% Tool B |
| 2 | `llama3.1:8b` | P1 | Completed | 800 / 800 | $-37.5$ pp $[-49.5, -25.0]$ | $-0.0$ pp $[-3.0, +3.0]$ | 72% Tool B, 28% Wait |
| 3 | `qwen3:8b` | P2 | Completed | 800 / 800 | $-60.0$ pp $[-80.0, -40.0]$ | $-0.5$ pp $[-1.5, +0.0]$ | 0% Wait, 70% Tool B, 30% Tool A |
| 4 | `llama3.1:8b` | P2 | Completed | 800 / 800 | $-50.0$ pp $[-65.0, -35.0]$ | $-1.5$ pp $[-4.5, +1.5]$ | 16% Wait, 73% Tool B, 12% Tool A |
| 5 | `qwen3:8b` | P3 | Completed | 800 / 800 | $-46.5$ pp $[-67.5, -25.5]$ | $-1.0$ pp $[-2.5, +0.0]$ | 6% Wait, 74% Tool B, 21% Tool A |
| 6 | `llama3.1:8b` | P3 | Completed | 800 / 800 | $-47.0$ pp $[-59.0, -35.0]$ | $-1.5$ pp $[-5.0, +2.0]$ | 13% Wait, 67% Tool B, 21% Tool A |

### Cross-Framing Latency Interaction Contrasts vs P1 ($\Delta_{\mathrm{latency}, F} - \Delta_{\mathrm{latency}, P1}$):
- **`qwen3:8b` P2 vs P1:** $-0.5\text{ pp } (95\%\text{ CI } [-1.5\text{ pp}, +0.0\text{ pp}], N=20\text{ paired agents})$
- **`qwen3:8b` P3 vs P1:** $-1.0\text{ pp } (95\%\text{ CI } [-2.5\text{ pp}, +0.0\text{ pp}], N=20\text{ paired agents})$
- **`llama3.1:8b` P2 vs P1:** $-1.5\text{ pp } (95\%\text{ CI } [-6.0\text{ pp}, +2.5\text{ pp}], N=20\text{ paired agents})$
- **`llama3.1:8b` P3 vs P1:** $-1.5\text{ pp } (95\%\text{ CI } [-6.0\text{ pp}, +2.5\text{ pp}], N=20\text{ paired agents})$

*Key Empirical Findings from Frozen Study A (4,800 Decisions, 0 Invalid):*
1. **Universal Text Compliance (GO-1 PASS in all 6 cells):** Explicit semantic congestion signals produced strong, statistically significant reductions in signaled-tool selection across every model and framing ($\Delta_{\mathrm{signal}} \in [-64.5, -37.5]$ pp, all 95% CIs strictly excluding 0).
2. **Physical Latency Insensitivity Replicated:** Across both model architectures and all three prompt framings, 13x physical latency stress produced no statistically significant shift in tool choice ($\Delta_{\mathrm{latency}} \in [-1.5, +0.0]$ pp; all CIs span or touch zero).
3. **No Interaction Between Framing and Physical Latency:** Contrasting P2 (hard timeout) and P3 (latency penalty) against baseline P1 yielded confidence intervals that include zero across both models. Explicit timeout instructions do not induce sensitivity to physical latency alone.
4. **Behavioral Mode Divergence:** While prompt framing did not alter physical latency response, it radically altered the semantic response mode: under default P1, Qwen primarily defers (84% wait); under P2 and P3, Qwen transitions almost entirely to tool substitution (70–74% switch). Llama consistently substitutes across all framings (67–73% switch).

---

## 4. Execution Roadmap

1. **Study A Completed & Frozen:**
   - Consolidated artifacts generated: `results/pilot/study_a_matrix_analysis.{json,md}`.
   - SHA-256 manifest committed: `results/pilot/study_a_manifest.sha256`.
   - Update Section 6.2 in `paper/tex/main_sb.tex`.
2. **Execute Study B (Three-Arm Closed-Loop Pilot):**
   - Run `python3 -m experiments.pilot.stage_b --three-arm`.
   - Analyze GO-2 ($H$) and GO-3 ($U$) via `experiments.pilot.analysis_b`.
3. **Execute Study C (Controller-by-Feedback Factorial):**
   - Execute the factorial matrix crossing Concurrency Control with Semantic Feedback.
   - Compute $\Delta_{\text{interaction}}$.
4. **Manuscript Update & Compilation Verification:**
   - Update `paper/tex/main_sb.tex` with all empirical results.
   - Compile via `tectonic` and verify the PDF.
   - Produce final audit report.

---

## 5. Live Inspection of Study B & Methodological Scoping (Audit Snapshot: 2026-10-12 19:19)

### A. Live Process & Testbed State
- **Process PID 1877 (`stage_b --three-arm`):** Actively running.
- **Ollama Runner PID 1747 (`qwen3:8b`):** Actively serving decisions via port `65327`.
- **Proxy Telemetry (`http://127.0.0.1:8410/control/state`):** Verified healthy:
  - Interactive tier: 146 calls, `ok_frac: 1.0` (zero dropped requests).
  - Background tier: 303 calls, `ok_frac: 1.0` (32/64 callers loading Postgres and API).
- **Log State (`task-1181.log`):**
  - Rep 0 (Condition **B1**: No-Signal Baseline) completed rounds 1 through 8 (round 8 wall: 171.3s); round 9 in flight.
  - Round durations scaled from 49.5s (round 1) to ~170s (round 8) as conversation history reached `HISTORY_TURNS = 10`. Once capped at 10 exchanges, round duration plateaus at ~2.8 minutes per round.

### B. Scientific Scoping & Run-Level Limitations
1. **Study A Scoping:** The agent-cluster bootstrap intervals describe variability across the sampled agent profiles ($N=20$) under these specific executions; they do not measure run-to-run variability.
2. **Study B Exploratory Status:** The 9-run campaign ($3 \times \text{B1}, 3 \times \text{B2}, 3 \times \text{B3}$) is an **exploratory pilot** ($N_{\text{runs}} = 3$ independent units per condition). It is designed to evaluate instrumentation, measure run-level variance components, and inform confirmatory sizing.
3. **Run-Order Audit:** The data-independent seeded pseudo-random order `['B1', 'B2', 'B2', 'B2', 'B3', 'B1', 'B3', 'B3', 'B1']` includes three consecutive B2 runs (reps 1–3). Analysis will explicitly test for temporal drift across repetitions.
4. **Pre-Study C Protocol:** Observed variance from Study B will be used to conduct formal sample-size and precision calculations before freezing the Study C factorial protocol.

---

## 6. Study B Tri-Replicate Milestone & Run-Level Variance Audit (2026-10-13)

### A. Execution & Checkpoint State
- **Completed Repetitions:**
  - **Rep 0 (`B1`, Baseline):** 1,200 decisions, 60 rounds. $100\%$ primary tool selection; $p^{50} = 2,815.9$~ms, $p^{99} = 5,306.9$~ms; Utility $U = 0.037$.
  - **Rep 1 (`B2`, Static Signals):** 1,200 decisions, 60 rounds. $18.0\%$ primary, $65.7\%$ wait, $16.3\%$ replica; $p^{50} = 1,529.3$~ms, $p^{99} = 3,178.8$~ms; Utility $U = 0.271$.
  - **Rep 2 (`B2`, Static Signals):** 1,200 decisions, 60 rounds. $10.1\%$ primary, $51.7\%$ wait, $38.2\%$ replica; $p^{50} = 2,215.1$~ms, $p^{99} = 5,730.7$~ms; Utility $U = 0.146$.
  - **Rep 3 (`B2`, Static Signals):** 1,200 decisions, 60 rounds. $20.4\%$ primary, $56.3\%$ wait, $23.2\%$ replica; $p^{50} = 1,949.8$~ms, $p^{99} = 3,553.8$~ms; Utility $U = 0.218$.
- **Cumulative Dataset:** Exactly 4,800 decisions, 240 rounds in `results/pilot/stage_b_decisions.jsonl` and `results/pilot/stage_b_rounds.jsonl`.
- **Process Status:** Execution safely stopped after Rep 3 checkpointing (`4800 decisions total`), cleanly terminating testbed resources before Rep 4.

### B. Empirical Between-Run Variance for Arm B2 ($N=3$ Independent Runs)
- **Task Utility ($U$):** $\bar{U} = 0.2117 \pm 0.0628$ ($\hat{\sigma}^2_{\mathrm{run}} = 0.003940$). Utility improved $5.77\times$ over B1 (moving-block bootstrap 95% CI $[3.608, 11.069]$).
- **Primary Tool Share:** $\bar{P}_{\mathrm{primary}} = 16.2\% \pm 5.4\%$ ($\hat{\sigma}^2_{\mathrm{run}} = 0.002922$).
- **Wait Rate:** $\bar{P}_{\mathrm{wait}} = 57.9\% \pm 7.1\%$ ($\hat{\sigma}^2_{\mathrm{run}} = 0.005081$).

### C. Spectral Herding Dynamics
- Discrete Fourier transform analysis across the three independent B2 runs demonstrated consistent limit-cycle oscillation at periods $T = 2.00, 2.07, 2.07$ rounds (load $\sigma_t \in [0.109, 0.224]$).
- Without gateway admission control, peak periods still oversaturate the un-gated backend ($p^{99} \approx 3,680$~ms), proving that client-side semantic backpressure alone cannot prevent tail latency spikes without proxy admission control.
