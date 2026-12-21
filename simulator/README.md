# simulator/ — Calibrated discrete-event twin (C-E, Phase 5)

A SimPy model of the exact topology (closed-loop agents → proxy WFQ + per-backend
admission → backend pool). Plan section 6.13 (C-E). The simulator's job (Gate G5) is to
**reproduce the physical rig within a bounded error** and then **extrapolate** to regimes
the single-node rig can't reach.

- `des_model.py` — the discrete-event model. Two real bottleneck stages modeled as
  separate resources: the proxy **WFQ admission gate** (virtual-time SFQ, capacity = the
  controller-set cap) and the **backend pool** (bounded concurrency, FIFO among admitted).
  Configurable service-time distribution. Closed-loop agents with think time.
- `calibrate.py` — two validation levels:
  - `engine_check` — sim vs analytical load-dependent MVA (`control/qnetwork_model.py`) in
    the single-station exponential regime. Confirms the DES engine reproduces the closed
    queueing network exactly (**MAPE ≈ 1%**). No backend needed.
  - `fit_service` + `validate` — calibrate S and CV from the uncontended point, validate
    sim R(N) vs the real rig on the held-out sweep. **Gate G5: MAPE ≤ 20%.**
- `sweeps.py` — large-scale sweeps with the validated twin: `scale` (interactive SLO vs
  10s–1000s of agents), `federation` (bottleneck migration across two backends), `isolation`
  (noisy-neighbour blast-radius containment).

## Run

```bash
make e8                                   # engine sanity + Gate G5 against the real backend
# or:
python -m experiments.e8_sim_validation --mode engine     # sim vs MVA, no backend
python -m simulator.sweeps all            # scale / federation / isolation sweeps → results/simulation/sim_*.csv
```

## Status

Validated. Engine matches MVA at ~1%; sim matches the real backend at **MAPE ≈ 5.5%** (light
query, the G5 regime) — **Gate G5 PASS**. The mixed-tier WFQ behavior reproduces the E4
testbed result (interactive protected, volume tiers absorb the delay). See
[`../docs/11-simulator.md`](../docs/11-simulator.md) for the full write-up.
