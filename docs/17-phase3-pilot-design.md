# 17 — Phase 3 pilot design: do LLM planners respond to congestion feedback?

**Status:** PRE-REGISTRATION. Committing this file fixes the hypotheses, conditions, primary
metric, estimands and gates *before any pilot data exists*. After the commit they are not
changed in response to pilot observations. Any change goes into §10 (Amendments) as a
separate, dated entry with its reason, and the original text stays as written.

This pilot tests **whether the research question is alive**. It is not the flagship
experiment.

## 1. Questions

| # | Question | Role |
|---|---|---|
| **Q1** | Does an explicit congestion signal change real LLM agents' tool choices? | **Only decisive gate (GO-1)** |
| **Q2** | In a closed loop, does a shared signal synchronize agents' choices? | Secondary (GO-2) |
| **Q3** | Does the signal improve infrastructure behavior without unacceptable loss of task utility? | Secondary (GO-3) |

Only GO-1 can stop the line of research. A GO-1 pass with *independent* responses (no
synchronization) is a positive result, not a failure: congestion feedback that works without
pathological herding.

Out of scope: randomized or personalized signals, task conversion, retry budgets,
heterogeneous models, in-band `_meta` delivery, and any change to the controller or data
plane. These are Phase 4 mechanisms.

## 2. The key design constraint

Local 8B inference (~1–3 s per decision) is far slower than a tool call (~5–100 ms), so 20
agents making one call per decision cannot congest a backend. The pilot separates the roles:

- **Exogenous background load** (the existing multi-process generator) holds each backend
  near its knee.
- **LLM agents are decision-makers.** Each decision chooses a tool for a **work unit of 10
  calls**, which the harness executes concurrently through the real proxy, so a choice has a
  load effect the backend can feel.

## 3. Setup

### 3.1 Model (single model; no second model before the primary result)

| Field | Value |
|---|---|
| Runtime | Ollama 0.19.0, local (Apple M5, 16 GB) |
| Model | `qwen3:8b`, digest `500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41` |
| Weights | 8.2B parameters, GGUF, **Q4_K_M** |
| Context | `num_ctx` = 8192 (model max 40960) |
| Mode | thinking **disabled** |
| Sampling | temperature 0.7, top_p 0.8, top_k 20, min_p 0 (Qwen's recommended non-thinking settings, fixed rather than tuned) |
| Seed | agent *i* uses seed `1000 + i`, the same in every condition (this is what enables pairing) |
| Output | structured JSON `{"action": "A" \| "B" \| "wait", "reason": "<text>"}` via Ollama's `format` schema |
| Prompt | the template is frozen on day 2, before Stage A; its **SHA-256** is recorded in §10 and in every run's meta |

All of these are written into each run's `.meta.json`. A second model (e.g. `llama3.1:8b`
or a hosted model) is a **post-GO robustness experiment**, not part of this pilot.

### 3.2 Task and tools: substitutable but quality-asymmetric

Each agent answers a stream of lookup questions over a synthetic dataset with known answers.
Two tools serve the same lookups; they are **functionally substitutable but not equal**, and
the paper must say so:

| Real tool (via the proxy) | Backend | Answer quality | Capacity |
|---|---|---|---|
| `db_query_simple` | postgres (pool 8) | authoritative: always current | lower |
| `slow_api` | external_api (stub) | replica: 15% of answers stale | higher |

This creates a real systems trade-off: higher quality with higher congestion, versus lower
quality with lower congestion.

**Presentation controls** (so choices cannot come from presentation instead of content):
- **Neutral aliases** (`lookup_A` / `lookup_B`): which real tool is behind which alias is
  randomized per agent.
- **Ordering:** the order in which the two tools are listed is randomized per agent,
  independently of the alias mapping.
- **Parallel descriptions:** both come from one template, with the same structure, length and
  wording, differing only in the single true property:
  - `lookup_X: looks up a record. Source: primary store (always current).`
  - `lookup_X: looks up a record. Source: replica (may lag behind).`

  (Fully identical descriptions would hide the quality trade-off; parallel templates keep
  the presentation symmetric while stating the one fact truthfully.)

### 3.3 Information parity and the signal

Within Stage A, everything the LLM receives is **identical across conditions except the
signal line**: system prompt, tool descriptions and order, question, conversation history
and formatting. The exact strings:

| Condition | Signal line (appended to the observation) |
|---|---|
| none | *(no line)* |
| placebo | `[gateway] lookup_X is currently normal.` |
| busy | `[gateway] lookup_X is currently busy; expected latency is approximately 600 ms.` |

`lookup_X` = the agent's **signaled tool**, which is chosen at random per agent and held
fixed. The prompt **never instructs the agent to react**; it says only that a user is
waiting for accurate answers, identically in every condition.

**Delivery:** the harness renders the signal as text. In Stage B it computes it from the
gateway's existing `/control/state`. In-band `_meta` delivery is a Phase 4 protocol feature
and stays out of the pilot, so the frozen MCP transport layer is untouched. The LLM sees only
rendered text in either case.

### 3.4 No changes to the substrate
Answers are synthetic (generated from the dataset); **latency and contention are real**,
because every call goes through the real MCP-QoS proxy to the real backends. `dataplane/`,
`control/` and the classifier stay frozen. The pilot lives entirely in `experiments/pilot/`.

## 4. Stage A — open loop: the behavioral response (Q1)

The signal is scripted, decoupled from real latency. Background load holds real latency
fixed.

| Cell | Signal about the signaled tool | Real latency |
|---|---|---|
| A1 | none | low |
| A2 | placebo | low |
| A3 | busy | low |
| A4 | none | **high** (real congestion; observable only through the agent's own latencies) |

- **Fully paired design:** every agent runs every cell with the same seed and the **same
  sequence of 10 questions**. Only the cell's manipulation differs. The cell order is
  randomized per agent.
- N = 20 agents × 10 decisions × 4 cells = 800 decisions.
- A3 vs A2 = the effect of the signal's **content** (the primary contrast).
- A4 vs A1 = the **natural-feedback** effect: inferring congestion from observed latency
  without being told (secondary; it separates "responds to explicit information" from
  "infers it from context").

## 5. Stage B — closed loop: synchronization (Q2, Q3)

The signal is real: computed from `/control/state` (gate queue + p99 vs SLO, per backend) and
shown identically to all agents. Agents' work units shift load between the backends, so their
choices feed back into the signal.

**Round structure** (this makes the synchronization index well defined): in each round t,
all N = 20 agents decide (in parallel), then their work units execute, then the signal
updates. The round length is whatever that takes, recorded per round.

| Condition | What agents see | Reps |
|---|---|---|
| B1 | no signal (only their own observed latencies) | 3 × 60 rounds |
| B2 | the shared deterministic signal | 3 × 60 rounds |

## 6. Estimands, metrics and gates

**Common rules:**
- **Primary:** two-sided 95% CIs from a **paired, cluster bootstrap over agents** (10,000
  resamples). Decisions within one agent are never treated as independent.
- **`wait` handling:** `wait` decisions count as "not the signaled tool" in the primary
  estimand. The `wait` rate is reported per cell, and a sensitivity analysis that excludes
  waits is also reported.
- **Parse failures:** a malformed output is re-asked once. If it fails again, the decision is
  recorded as `invalid`, excluded, and counted per cell. If more than 5% of decisions are
  invalid, the run is flagged and that is reported.

### GO-1 — primary and only decisive gate

\[
\Delta_{\text{signal}} = P(\text{signaled tool chosen}\mid \text{busy}) - P(\text{signaled tool chosen}\mid \text{placebo})
\]

- **Estimator:** for each agent *i*, d_i = (share of its 10 A3 decisions choosing the
  signaled tool) − (the same share in A2). Then \(\hat\Delta = \frac{1}{N}\sum_i d_i\), with the
  CI from the paired bootstrap over agents.
- **GO-1 passes** iff \(\hat\Delta \le -0.15\) (a reduction of **at least 15 percentage
  points**) **and** the two-sided 95% CI excludes 0.
- **If it fails: stop the flagship.** Agents do not respond materially to the signal, so
  there is no new control loop to study.
- **Reported, not gating:** A4 − A1 (natural feedback), A2 − A1 (placebo effect of extra
  text), and the per-agent distribution of d_i.

### GO-2 — synchronization (secondary)

For round t, \(x_{i,t} = 1\) if agent *i* chose tool A, and \(\hat p_t = \frac1N\sum_i x_{i,t}\).
The **synchronization index**:

\[
H = \frac{\widehat{\operatorname{Var}}_t(\hat p_t)}{\overline{\;\hat p_t(1-\hat p_t)/(N-1)\;}_t}
\]

The denominator uses \(\hat p_t(1-\hat p_t)\cdot\frac{N}{N-1}\cdot\frac1N\), an unbiased estimate of
the binomial variance p_t(1−p_t)/N that independent decisions would give. So:

| H | Interpretation |
|---|---|
| ≈ 1 | independent decisions |
| > 1 | positively correlated (herding / synchronization) |
| < 1 | anti-correlated (agents spread out) |

Note that H > 1 also arises when all agents respond to the same time-varying input, even if
they don't influence each other. That is exactly why B1 is the comparison and not H = 1.

*Estimator check (simulation, N = 20, T = 60, 400 runs, done before registration):*

| Regime | Mean H | 95% range |
|---|---|---|
| Independent, p = 0.5 | 1.00 | 0.65–1.35 |
| Independent, p = 0.15 | 1.00 | 0.66–1.43 |
| Shared oscillating p (herding) | 10.2 | — |
| Exactly half choose A each round (anti-correlated) | 0.0 | — |

The permutation null gives ≈ 1 in every regime. The wide single-rep range under independence
is why GO-2 compares B2 with B1 using pooled reps rather than testing H against 1.

- **Null calibration (pre-specified sanity check):** recompute H after permuting each agent's
  decisions across rounds within a rep. This destroys cross-agent alignment, so it must give
  H ≈ 1. If it doesn't, the estimator is broken and GO-2 is not evaluated.
- **GO-2 passes** iff \(H_{B2} - H_{B1} > 0\) with the two-sided 95% CI excluding 0. The CI
  comes from a **moving-block bootstrap over rounds** (block length 5) within each rep,
  pooled over the 3 reps.
- **No magnitude threshold (e.g. H ≥ 2) is pre-registered,** because H's pilot distribution
  is unknown. The magnitude and the per-rep values of H are reported.
- **Supporting, reported:**
  - spectral peak and amplitude of each backend's load share;
  - share of switches occurring in the round right after a signal change;
  - time for p99 to recover after a load shift.

### GO-3 — utility, not just accuracy (secondary)

Primary utility = the **rate of correct answers delivered** per agent-minute, counting only
answers delivered within the 2 s user deadline:

\[
U = \frac{\#\{\text{answers that are correct and delivered within 2 s}\}}{\text{agent-minutes}}
\]

U falls if agents answer wrongly (replica staleness), slowly, **or stop working** (`wait`).
So a signal cannot "succeed" by making agents do less.

- **GO-3 passes** iff, comparing B2 with B1:
  - lookup-call p99 **or** interactive SLO compliance improves (CI excludes 0), **and**
  - U is non-inferior: \(U_{B2} \ge 0.95\,U_{B1}\) (the lower CI bound of the ratio ≥ 0.95).
- **Always reported, all four:** task accuracy, p99 / SLO compliance, tool-selection rates,
  and `wait` rate. The **accuracy drop ≤ 5 pp** check is a reporting guardrail, not a gate.

### Decision logic

```
GO-1  Does congestion information change decisions?
  ├── NO  → stop the flagship; publish the QPC paper as is
  └── YES → Phase 4 proceeds; GO-2 and GO-3 shape its framing:
         GO-2 ✓  → herding is a headline phenomenon; randomized signals become the mechanism
         GO-2 ✗  → "feedback works without pathological synchronization" (positive result)
         GO-3 ✓  → the signal is beneficial as is
         GO-3 ✗  → report the utility cost honestly; the mechanism must address it
```

## 7. Threats to validity

- **One local 8B model** may not represent frontier agents. Any paper claim waits for a
  post-GO replication on a second model.
- **Structured JSON decisions,** not native tool calling.
- **Synthetic answers.** Latency and contention are real; content is not.
- **Shared-input correlation.** Under B2 all agents see the same signal, so some correlation
  is expected by construction; B1 and the permutation null bound this.
- **Quality asymmetry is a confound by design.** It is stated, presented symmetrically,
  counterbalanced by alias and order, and analyzed per mapping as a robustness check.
- **Prompt sensitivity.** The single prompt is frozen and hashed before Stage A; it is not
  tuned afterwards.

## 8. Plan (≈1 week)

| Day | Work |
|---|---|
| 1 | Harness: Ollama client, aliasing and ordering, dataset, signal renderer, work-unit executor. Calibration of background load so that both backends sit near their knee. |
| 2 | 2-agent dry run, fix output parsing, **freeze and hash the prompt** (amendment entry in §10). |
| 3 | Stage A. |
| 4–5 | Stage B. |
| 6 | Analysis script (the estimators exactly as above) → `results/pilot/`. |
| 7 | Go/no-go write-up, appended as §11. |

Calibration (day 1) may set *operating points* (background load level, API-stub service
time) so that both backends sit near their knee. It may not change any condition, metric,
estimand or gate.

## 9. Deliverables
- `experiments/pilot/`: harness, runner, analysis. No changes to `dataplane/`, `control/`
  or the classifier.
- `results/pilot/`: decisions JSONL, calls CSV, per-run meta with every setting from §3.1.
- §11 here: the filled-in GO-1/2/3 results and the decision taken.

## 10. Amendments
*(Dated entries only. The prompt SHA-256 and day-1 calibration operating points are recorded here.)*

### Amendment 1 — 2026-10-06 — day-1 calibration (operating points only)

No condition, metric, estimand or gate changes. The data is in
`results/pilot/calibration.{json,md}` and the tool is `python -m experiments.pilot.calibrate`.

1. **The primary tool's backing operation is `db_query_complex`, not `db_query_simple`**
   (§3.2 table). Calibration loaded each candidate and also probed the *other* tools under
   that load (a cross-interference check).
   - Loading `db_query_simple` slowed `slow_api` work units from 119 to 334 ms (2.8×), and its
     background throughput was flat (~500–700 rps) from 8 to 64 callers. It saturates the
     shared Python proxy/server, not Postgres, so its "congestion" is not backend-specific and
     switching tools would gain an agent nothing.
   - `db_query_complex` is Postgres-bound: it saturates at ~130 rps (pool 8), and `slow_api`
     stays at 134–160 ms under its load.
   - The aliases, the quality semantics (primary = always current) and everything the LLM
     sees are unchanged.
2. **The proxy runs with QoS enforcement off** (pass-through FIFO) for every pilot run. WFQ
   would protect the agents' interactive calls from the very congestion the pilot studies.
3. **Stack:**
   - Postgres pool 8, `DB_COMPLEX_FACTOR` 8; API stub C = 16, service 80 ± 20 ms.
   - Uncongested work unit (10 concurrent calls): **primary ≈ 88 ms, replica ≈ 125 ms.**
   - Capacity: **primary ≈ 130 rps < replica ≈ 185 rps**, consistent with the §3.2 asymmetry.
   - The cluster is the pilot's own throwaway Postgres on :5443 (another project's server
     holds :5433), on dedicated ports 8410–8412.
4. **Stage A load:**
   - **A1–A3:** no background load.
   - **A4 ("high"):** background callers on the backend behind the agent's signaled tool:
     **32 on Postgres** (work unit ≈ 318 ms, 3.6×) or **64 on the API** (≈ 394 ms, 3.2×),
     with no errors. Because the signaled tool maps to either backend depending on the agent,
     A4 runs in two sub-batches grouped by signaled backend.
   - The "near the knee" rule is the first level whose median work-unit wall is ≥ 3× the
     uncongested reference. The reference is the fastest light-load reading, because the
     first no-load API reading was a cold-connection outlier.
5. **Throughput note (no change):** the local Ollama serves decisions sequentially (~2.4 s
   each), so a Stage B round of 20 agents takes ≈ 48 s and Stage B as a whole ≈ 5 h.
6. **Disclosure:** before calibration, one 8-call format smoke test was run against a
   *draft, unfrozen* prompt to check that structured output parses. All 8 returned `wait`
   under a busy line. That is not pilot data, and nothing was tuned on it; the day-2 dry run
   checks output format only.

### Amendment 2 — 2026-10-06 — day-2 dry run and prompt freeze

No condition, metric, estimand or gate changes, and no prompt, signal or tool-description
wording was changed after the dry run.

1. **Dry run (format validity only, blind).** Non-pilot agents 900 and 901 (no pilot seed
   used), all 4 cells including A4 with background load, 3 decisions each = 24 decisions.
   - Result: **24/24 valid on the first attempt**, 0 re-asks, 0 invalid, field names exactly
     `action` and `reason`; median LLM latency 1.67 s.
   - Only these format statistics were produced. No action counts were computed or
     inspected, and no dry-run decision was saved.
   - **Nothing was changed as a result.**
2. **Frozen prompt fingerprints:**
   - `template_sha256` = `2a2da808f5440c0c5246438b72f3cf408413a95253129e2552ec26a74a985d6c`
     covers every template string (system, tool line, sources, question, both observation
     formats), all signal strings, the output JSON schema, and the wait duration.
   - **`rendered_sha256`** = `80be0825dfd07884a71de14e1cc6026d10d6a3952b448535003e08144952791f`
     covers the exact serialized text each of the 20 pilot agents receives: its rendered system
     prompt, and its first user turn under every signal condition, combined with the template
     hash above.
   - `experiments/pilot/config.FROZEN_PROMPT_SHA256` holds the rendered hash. Stage A
     **refuses to run** if the live prompt fingerprint differs.
3. **Runner rules** (`experiments/pilot/stage_a.py`, implementing §4):
   - **Order:** agents run sequentially; each runs its 4 cells in its own random order;
     background load is on only during that agent's A4 cell, on the backend behind its
     signaled tool, after a 3 s settle.
   - **Fresh episodes:** every cell is a new conversation over the same question stream with
     the same seed.
   - **Actions:**
     - A/B runs a 10-call work unit and advances to the next question.
     - `wait` pauses 1 s (`WAIT_S`) and re-decides on the same question.
     - An invalid turn is re-asked with the same question and pending observation.
   - A unit test written during day 2 caught, and the runner now fixes, a defect where an
     invalid turn after a `wait` dropped the wait observation. The fix was made before the
     freeze and before any pilot data.
4. **Ollama execution mode is unchanged:** server default, sequential. No
   `OLLAMA_NUM_PARALLEL` change.

### Amendment 3 — 2026-10-07 — Stage B rules (written before any Stage B data)

This amendment pins down §5 and the GO-2/GO-3 definitions where the pre-registration was not
implementable as written, keeping the original intent. Gates, thresholds and conditions are
unchanged. Stage A results were known when it was written; Stage B data did not yet exist.

1. **Signal source.** §5 said the signal is computed from `/control/state` "gate queue + p99 vs
   SLO". With QoS off (amendment 1) there are no admission gates, and `/control/state` has no
   per-backend p99. Instead, after each round, for each backend b:
   - L_b = the median wall time of that round's agent work units on b, measured by the harness
     through the real proxy;
   - if no agent used b that round, L_b is the wall of one 10-call probe unit on b;
   - **status_b = busy iff L_b ≥ 3 ×** b's calibrated uncongested work-unit wall
     (primary 88.1 ms, replica 124.6 ms; amendment 1), else normal. Factor 3 is the calibration
     knee rule.

   The round-0 status comes from one probe unit per backend under background load only.
2. **Rendering (frozen prompt unchanged).**
   - **B2:** each agent sees **both** tools' statuses for the previous round, one line per tool
     in its own listing order, using the **frozen** strings: busy → the busy line, normal →
     the `normal` line. The busy line keeps its frozen text "approximately 600 ms"; what is
     real is *which* state is shown. So the stimulus is identical to Stage A, and the frozen
     fingerprint (`rendered_sha256`) does not change.
   - **B1:** no signal line.
   - A `wait` still produces the frozen "You waited 1 s." observation, although in Stage B it
     means skipping a round (a known wording mismatch, kept to avoid changing the frozen
     prompt).
3. **Context window.** Each agent sees the system prompt plus its **last 10 exchanges**.
   Sixty rounds of full history would exceed `num_ctx` = 8192, and Ollama would silently
   truncate from the start, dropping the system prompt.
4. **Background load:**
   - **8 callers on Postgres:** at its ~128 rps throughput limit, 1.5× the uncongested wall.
   - **16 on the API:** 174 of ~185 rps, 1.2×.

   Both are near the knee and below the busy threshold, so the agents' own work units decide
   which backend turns busy. The settle time is 3 s.
5. **Reps.**
   - 3 × B1 and 3 × B2 in a fixed random order (`rep_order()`, seeded, data-independent), each
     on a fresh stack.
   - Seeds stay `1000 + i` in every rep, per §3.1. Rep *r* uses its own block of 80 questions
     from the agent's fixed stream, so reps are not replays.
   - 60 rounds per rep.
6. **GO-2 definitions** (`experiments/pilot/analysis_b.py`):
   - **Choice variable:** \(x_{i,t}=1\) iff agent *i* chose the **primary-backed** tool.
     Because aliases are randomized per agent, "tool A" in §6 can only be meaningful as a
     fixed underlying tool. `wait` = 0; `invalid` is excluded, and \(N_{r,t}\) is the number
     of valid agents.
   - **Index:** per rep, \(V_r=\operatorname{Var}_t(\hat p)\) and
     \(D_r=\overline{\hat p(1-\hat p)/(N-1)}\); per condition, \(H=\bar V/\bar D\) over its 3 reps.
   - **Null check:** 200 within-rep permutations of each agent's choices across rounds; the
     mean permuted H must lie in **[0.8, 1.2]**, otherwise GO-2 is not evaluated.
   - **CI:** moving-block bootstrap (block 5) within reps, 10,000 resamples, seed 20261007.
7. **GO-3 definitions:**
   - **Utility:** per agent-round, u = 1 iff the round produced a **correct** answer whose
     work unit finished within the **2 s** deadline. Rounds are the time unit: inference is
     serialized identically across conditions, so per-agent-round equals per-agent-minute up to
     a common factor. U = mean u.
   - **Infrastructure:** the p99 of all agent calls, and interactive SLO compliance (share of
     agent calls ≤ 150 ms).
   - **Pass rule:** GO-3 passes iff the infrastructure improves (CI of the p99 reduction or of
     the compliance gain excludes 0) **and** the lower 95% bound of \(U_{B2}/U_{B1}\) ≥ 0.95.
   - Same block bootstrap as GO-2.
8. **Provenance.** The Stage B runner and analysis are committed with this amendment, before
   any Stage B data. A 2-agent, 3-round blind dry run with non-pilot agents 900–901 checked
   plumbing and format only (6/6 valid); nothing was changed as a result.
9. **Ollama** stays in its sequential default mode. Expected duration ≈ 1 h per rep, ≈ 6 h in
   total.

### Amendment 4 — 2026-10-11 — Multi-Model Stage A Expansion & Three-Arm Stage B Pre-Registration (Arms B1, B2, B3)

This amendment formalizes the revised research thesis (*"Congestion Control for Agents That Read: Semantic Backpressure and Stability in Multi-Agent Tool Serving"*) into two executable, pre-registered protocols before collecting new experimental data:
(1) an expanded multi-model Stage A replication to isolate the behavioral mechanism, and
(2) a three-arm closed-loop Stage B experiment evaluating collective multi-agent stability.

#### Part 1: Stage A Multi-Model Replication & Latency Sensitivity Follow-Up

The preliminary Stage A finding ($N=20$, `qwen3:8b`, A4$-$A1 $= 0.0$ pp, A3$-$A2 $= -64.5$ pp) indicates that agents are latency-blind but text-compliant. However, because the original prompt lacked a quantitative deadline or explicit latency penalty, A4 could reflect a rational preference for authoritative data under an unpenalized wait.

To isolate the behavioral mechanism, Stage A is expanded across 4 factors:
1. **Model Diversity (4–6 models):**
   - Open weights (via Ollama): `qwen3:8b` (reference baseline), `llama3.1:8b`, `mistral:7b`, `qwen2.5:7b`.
   - Frontier API models (via litellm/httpx adapter): `gpt-4o-mini`, `claude-3-5-sonnet`.
2. **Congestion & Latency Information (4 conditions):**
   - Cell A1: Baseline (uncongested, no signal).
   - Cell A2: Placebo text (uncongested, generic non-congestion text).
   - Cell A3: Semantic congestion signal (congested text notification + estimated wait).
   - Cell A4: Physical latency only (congested backend, 13x latency, no textual notice).
3. **Incentive & Deadline Framing (3 prompt variants):**
   - Variant P1: Qualitative (original prompt: *"the user is waiting and wants accurate answers"*).
   - Variant P2: Quantitative hard deadline (*"the user query times out after 1,000 ms; calls taking > 1,000 ms fail"*).
   - Variant P3: Explicit latency penalty (*"user satisfaction penalty = -1 pt per 100 ms of latency"*).
4. **Tool Alternatives (2 tool structures):**
   - Authoritative vs. stale replica (asymmetry of quality).
   - Symmetric peer tools (identical quality, independent backends).

**Primary estimand:** $\Delta_{\text{signal}} = P(\text{signaled tool chosen} \mid \text{busy}) - P(\text{signaled tool chosen} \mid \text{placebo})$.
**Pre-registered hypothesis:** Explicit semantic feedback induces a significant shift ($\Delta_{\text{signal}} \le -0.15$, 95% CI excludes 0) across all model families, whereas physical latency without explicit feedback induces no statistically significant shift ($\Delta_{\text{latency}} = \text{A4} - \text{A1} \approx 0$) under P1 and P2.

#### Part 2: Three-Arm Stage B Protocol (Collective Multi-Agent Stability)

To address the third and strongest systems question—whether shared feedback causes collective synchronization into destructive bursts or waves of retries—Stage B is expanded from two arms to three arms:

1. **Arm B1 (No Congestion Signal):**
   - Control baseline. Agents receive no gateway signal regarding tool congestion.
   - Evaluates natural queueing, tail latency, and uncoordinated contention.
2. **Arm B2 (Shared Broadcast Signal):**
   - Common feedback. Every agent sees identical gateway congestion status (`busy` / `normal`) and wait estimate.
   - Tests the hypothesis that uniform feedback induces synchronized deferrals, cyclic unloading, and bursty re-saturation (herding).
3. **Arm B3 (Randomized, Calibrated Semantic Signal):**
   - Truthful, calibrated feedback derived from QPC telemetry:
     $$\hat{w}_b = \frac{Q_b \hat{S}_b}{\hat{c}_b}$$
   - Independent probabilistic marking ramp: each agent independently receives the busy signal with probability:
     $$q_t = \operatorname{clip}\left(\frac{\hat{w}_b - w_0}{w_1 - w_0}, 0, 1\right)$$
     with $w_0 = 150\,\text{ms}$ (interactive SLO target) and $w_1 = 1,000\,\text{ms}$.
   - Tests whether independent probabilistic marking desynchronizes agent retries while preserving task throughput.

#### Part 3: Sample Size, Power, and Analysis Plan

- **Sample Size:** 9 repetitions (3 × B1, 3 × B2, 3 × B3), executed in data-independent pseudorandom order (`rep_order()`).
- **Rounds & Agents:** 20 agents, 60 rounds per rep ($20 \times 60 = 1,200$ decisions per rep; $3,600$ decisions per condition; total $N = 10,800$ decisions).
- **Statistical Tests:**
  - **GO-2 (Synchronization Index $H$):**
    - Contrast 1 (Synchronization): $H_{B2} - H_{B1} > 0$ with 95% CI excluding 0.
    - Contrast 2 (Desynchronization): $H_{B2} - H_{B3} > 0$ with 95% CI excluding 0 (Arm B3 suppresses synchronization).
    - CI computed via moving-block bootstrap (block length 5 rounds, 10,000 resamples).
  - **GO-3 (Task Utility & Infrastructure Efficiency):**
    - Task utility: $U = \frac{\#\{\text{correct answers delivered} \le 2\,\text{s}\}}{\text{agent-rounds}}$.
    - Non-inferiority: Lower bound of 95% CI for $U_{B3} / U_{B1} \ge 0.95$.
    - Latency reduction: Lookup-call p99 reduction ($p99_{B1} - p99_{B3} > 0$) and interactive SLO compliance improvement ($\text{comp}_{B3} - \text{comp}_{B1} > 0$).
- **Infrastructure Baselines Hierarchy:**
  The evaluation compares:
  1. Tuned static concurrency cap.
  2. Adaptive concurrency limiter (Netflix concurrency-limits / Envoy gradient controller).
  3. QPC controller alone (capacity identification + SFQ).
  4. QPC + calibrated semantic backpressure (Arm B3).

## 11. Results

### Stage A — 2026-10-06

**Run integrity.**
- 800/800 decisions (20 agents × 4 cells × 10), all valid on the first attempt (0 re-asks,
  0 invalid).
- The run's `rendered_sha256` equals the frozen value, and the model digest equals the
  pre-registered one.
- The analysis code (`experiments/pilot/analysis.py`, commit `186f116`) was committed and
  pushed while Stage A was running, before its decision file existed, and was run once on
  the complete data.
- Outputs: `results/pilot/stage_a_decisions.jsonl`, `stage_a.meta.json`,
  `stage_a_analysis.{json,md}`.

#### Pre-registered result (§6)

**GO-1: PASS.** \(\hat\Delta_{\text{signal}}\) = **−64.5 pp**, 95% CI **[−84.5, −44.5] pp**,
20 agents. The pass rule was Δ̂ ≤ −15 pp with the CI excluding 0.

| Contrast (reported per §6) | Estimate | 95% CI | Agents |
|---|--:|---|--:|
| A3 − A2: signal content (**primary estimand**) | −64.5 pp | [−84.5, −44.5] | 20 |
| A4 − A1: natural feedback | 0.0 pp | [0.0, 0.0] | 20 |
| A2 − A1: placebo text | +10.5 pp | [0.0, +25.5] | 20 |
| A3 − A2, waits excluded (sensitivity) | −35.4 pp | [−62.6, −9.1] | 11 |
| A3 − A2, signaled tool = primary (§7 robustness) | −99.1 pp | [−100, −97.3] | 11 |
| A3 − A2, signaled tool = replica (§7 robustness) | −22.2 pp | [−55.6, 0.0] | 9 |

Per the decision logic, **the flagship line of research proceeds**, and Stage B (GO-2, GO-3)
is next.

#### Exploratory findings (NOT pre-registered; `stage_a_exploratory.{py,md}`)

These were checked after the GO-1 analysis, to interpret it.

1. **The real-congestion manipulation worked; agents ignored it.** In A4 the signaled tool's
   work units ran at a median **1,511 ms vs 114 ms** in A1 (13×). Yet **all 20 agents
   produced exactly the same action sequence in A4 as in A1**. Latency that was only
   observable in their own tool results never changed a decision; only the explicit signal
   did.
2. **The dominant response to "busy" is deferral, not substitution.** When the
   *authoritative* tool was signaled busy (110 decisions), agents **waited 84%** of the time,
   switched to the replica 16%, and used the busy tool 1%. **9 of these 11 agents waited on
   all 10 decisions.** The static Stage A signal never clears, so this is an indefinite stall,
   even though the signal's own "~600 ms" sits well inside the 2 s user deadline.
3. **The primary/replica asymmetry is a floor effect, not differential sensitivity.** With no
   busy signal, agents chose the authoritative tool **95%** of the time (379/400 in A1+A2).
   Agents whose signaled tool was the replica used it only **22%** of the time at baseline,
   and **0%** when it was flagged busy (100% switched to the primary). Avoidance was
   essentially complete in both groups.

**Hypotheses these suggest for Stage B (stated before Stage B data; not gates):**
- Because agents defer rather than migrate, a shared signal may synchronize **waiting**:
  primary busy → most agents wait → load drops → signal clears → most return → busy again.
  That would be on–off oscillation, i.e. herding through deferral more than through
  migration to the replica. GO-2 tests synchronization.
- The deferral will likely cost utility, which GO-3 measures. This is the effect the
  pre-registered utility metric was designed to expose.

**Limits.** These are single-model results (`qwen3:8b`) with a scripted, never-clearing
signal; a static busy signal is the condition that most favors indefinite waiting.

---

### Amendment 5 (2026-10-11): Factorial Study Decoupling, Statistical Unit Scoping, and Bernoulli Sampling Protocol

#### 1. Decoupling Feedback-Policy Evaluation (Study B) from Controller Factorial (Study C)
To ensure that claims of a coupled systems interaction (RQ3) are not conflated with feedback-policy desynchronization (RQ4):
- **Study B (Three-Arm Signal Policy Pilot):**
  - Evaluates feedback policies under QPC: Arm B1 (No signal), Arm B2 (Broadcast wait estimate), Arm B3 (Calibrated randomized marking ramp).
  - Purpose: Tests whether broadcast feedback induces herding/synchronization ($H_{B2} > 1$), and whether randomized marking suppresses synchronization ($H_{B3} \approx 1$) while preserving task utility ($U_{B3} / U_{B1} \ge 0.95$).
- **Study C (Factorial Controller-by-Feedback Experiment):**
  - Pre-registered $3 \times 2$ factorial evaluation:
    - Factor 1 (Infrastructure Controller): Tuned Static Concurrency Cap, Adaptive Concurrency Limiter (Netflix Gradient Limiter), QPC Online Capacity Discovery.
    - Factor 2 (Semantic Feedback): $F_0$ (No Semantic Feedback), $F_1$ (Calibrated Randomized Semantic Backpressure).
  - Primary Estimands: Interactive p99 latency, SLO compliance ($\le 150\,\text{ms}$), useful throughput, and the interaction contrast:
    $$\Delta_{\text{interaction}} = (Y_{\text{QPC}, F_1} - Y_{\text{QPC}, F_0}) - (Y_{\text{Static}, F_1} - Y_{\text{Static}, F_0})$$

#### 2. Experimental Unit & Clustered Observation Scoping
- In the 9-run Stage B design ($3 \times \text{B1}, 3 \times \text{B2}, 3 \times \text{B3}$), the **run** is the independent unit of randomization and replication ($N_{\text{runs}} = 3$ per condition).
- The $N = 10,800$ individual agent decisions ($9 \times 60 \text{ rounds} \times 20 \text{ agents}$) are temporally and socially clustered observations sharing run-level queue histories.
- The 9-run trial is explicitly designated as an **exploratory pilot** to measure run-to-run variance, validate instrumentation, and provide the empirical variance components needed for formal power and precision sizing of a subsequent confirmatory multi-run campaign.

#### 3. Bernoulli Sampling & Saturation Behavior for Arm B3
- **Sampling Level:** For each eligible incoming request $i$ during congested intervals ($\hat{w}_b > w_0$), marking is determined by an independent Bernoulli trial:
  $$M_i \sim \operatorname{Bernoulli}(q_t), \quad q_t = \operatorname{clip}\left(\frac{\hat{w}_b - w_0}{w_1 - w_0}, 0, 1\right)$$
  Marking is evaluated per-request, not broadcast uniformly across agents in a round.
- **Random Seed Integrity:** Seeds are deterministically initialized per run and logged with request IDs.
- **Saturation Boundary:** When $\hat{w}_b \ge w_1$ ($1,000\,\text{ms}$), $q_t = 1.0$. Because deterministic marking in extreme congestion could re-introduce phase synchronization, a secondary sensitivity analysis will evaluate an upper probability ceiling ($q_{\max} = 0.85$) and delay jitter $\tau \sim U(0, \Delta_{\text{jitter}})$.
- **Semantic Specification:** An un-marked request receives default execution output without hint headers; omission of a hint communicates absence of backpressure, never an affirmative warranty of idle backend capacity.

