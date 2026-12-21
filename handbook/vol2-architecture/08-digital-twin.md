# Chapter 8 — The Digital Twin

> *A model is only worth trusting once it reproduces the thing it models. The twin earns the
> right to extrapolate by first matching the rig within 20%.*

The physical testbed is one machine; it cannot run 2000 agents. The **digital twin** (C-E) is a
discrete-event SimPy model of the *exact* topology that, once calibrated to the rig, answers the
questions the rig cannot — scale, federation, isolation sweeps. This is a short chapter because
Chapter 6 already taught the mechanism the twin mirrors; here we cover what makes it *faithful*.

---

## 8.1 The model mirrors the two real bottleneck stages

**File:** [`simulator/des_model.py`](../../simulator/des_model.py). The twin models the same two
stages that exist in the running system, as *separate* resources:

```
 closed-loop agents ──▶ proxy admission gate (_WFQGate) ──▶ backend pool (simpy.Resource) ──▶ record
     (think Z)              cap c_b, WFQ order                c_pool servers, service S
```

- The **admission gate** `_WFQGate` ([`des_model.py:122`](../../simulator/des_model.py)) is
  virtual-time SFQ — and it carries the *identical* start-tag invariant as the real scheduler,
  including the same comment: virtual time advances to the **start tag of the request entering
  service**, not the largest finish tag ([`des_model.py:163`](../../simulator/des_model.py)). If
  the twin got this wrong, its WFQ ordering would diverge from the real proxy's and the
  calibration would silently drift. The two implementations are kept in lock-step on purpose.
- The **backend pool** is a plain `simpy.Resource` of `c_pool` servers, FIFO among admitted —
  mirroring the bounded asyncpg pool / API-stub concurrency. When QoS is off the gate is
  unbounded and the pool is the only limit (the E1/E6 regime); when QoS is on with `c_b ≤ c_pool`
  the gate binds and WFQ orders it (the E4/E7 regime).

The agent loop is closed — call → wait → think `Z` → repeat ([`des_model.py:211`](../../simulator/des_model.py)) —
matching the load generator, which is why the QoS-off single-station case is *exactly* the closed
queueing network the analytical MVA solves. That gives two independent checks (§8.3).

## 8.2 Service-time distributions and the CV knob

Real backends are not exponential — a Postgres aggregation is fairly concentrated; the API stub
is ~Normal. Since load-dependent MVA is exact only for exponential service, the twin lets
calibration pick the distribution and coefficient of variation that best match the *measured*
per-call service spread ([`des_model.py:51`](../../simulator/des_model.py), default `lognormal`,
`cv=0.3`). This is the Chapter-4 Kingman lesson made operational: variability drives the tail, so
the twin must match the *shape*, not just the mean, of service time.

## 8.3 Calibration: two checks, one gate

**File:** `simulator/calibrate.py`. Three functions:

- **`engine_check()`** — sim vs. analytical MVA on the pure closed network. This is a *sanity
  check on the simulator engine itself*, independent of the testbed: if SimPy and the exact MVA
  disagree on a network they should both solve exactly, the model is wrong before calibration
  even starts. Measured **engine error 0.6%**.
- **`fit_service()`** — extract `S` and CV from *uncontended* (`N=1`) samples, where the observed
  latency is pure service with no queueing.
- **`validate()`** — sweep `N`, compare the twin's per-tier p99 to the measured testbed, report
  **MAPE**. Gate **G5** criterion: MAPE ≤ 20%. Measured **5.5%** (engine 0.6%).

Two independent validations — against theory (engine) and against reality (testbed) — are what
earn the twin the right to extrapolate.

⚖️ **Honest limitation (in-code).** Constant-`S` holds when the backend is the bottleneck. In an
*under-saturated* regime, or while a cache is warming, per-call service is not constant and the
twin over-predicts. The calibration note records this; the twin is trusted in the
bottleneck-dominated regime the study lives in, and its predictions outside that are flagged, not
quietly reported.

## 8.4 Sweeps: what the twin is *for*

**File:** `simulator/sweeps.py` → `results/simulation/sim_*.csv`. Once validated, the twin runs the studies
the rig can't: **scale** (to ~2000 agents), **federation** (multiple proxies/backends), and
**isolation** (tier interference). The headline sim result (Chapter 10): as agents scale to
2000, **baseline interactive compliance collapses to ~40% while QoS holds ~100%** — the cliff of
Chapter 2, now shown at a scale that only the twin can reach, on a model that matches the rig to
5.5%.

---

## Key takeaways

- The twin models the **same two stages** (WFQ gate + backend pool) as separate resources, with
  the **identical SFQ start-tag invariant** as the real scheduler — kept in lock-step so
  calibration can't silently drift.
- It matches service **shape** (distribution + CV), not just mean, because variability drives the
  tail (Kingman, Ch. 4).
- Calibration validates **twice**: `engine_check` vs. exact MVA (0.6%) and `validate` vs. the
  testbed (**MAPE 5.5%**, Gate G5 ≤ 20%). Two independent checks earn the right to extrapolate.
- The twin's purpose is **scale/federation/isolation sweeps** the rig can't run — e.g. baseline
  compliance collapsing to ~40% at 2000 agents while QoS holds ~100%.
- Constant-`S` is honestly flagged as breaking in under-saturated / cache-warming regimes.

## Design decisions

| Decision | Why | Alternative rejected |
|---|---|---|
| SimPy DES, exact topology | reproduces the rig, extrapolates cheaply | analytic-only (can't model WFQ + heterogeneity) |
| Twin SFQ mirrors real scheduler | prevents calibration drift | reuse `PriorityResource` (can't set vtime on grant) |
| Calibrate distribution + CV | tail is variability-driven | assume exponential (mis-predicts the tail) |
| Two-front validation | trust vs. theory *and* reality | testbed match only (could match for wrong reasons) |

## References

- Reiser & Lavenberg (MVA, 1980); Kingman (1961) — the engine check and the CV knob.
- SimPy documentation — discrete-event process modelling.
- Project docs: [`docs/11-simulator.md`](../../docs/11-simulator.md).

## Links to the implementation

- The SimPy twin — [`simulator/des_model.py`](../../simulator/des_model.py)
- Calibration & validation — [`simulator/calibrate.py`](../../simulator/calibrate.py)
- Scale/federation sweeps — [`simulator/sweeps.py`](../../simulator/sweeps.py)

---

*End of Volume II. Volume III is the evidence: the gates, the experiments, the results — and an
honest account of what they do and don't show.*
