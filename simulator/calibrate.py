"""
Calibration & validation for the discrete-event twin (C-E, Gate G5).

Two validation levels, both here:

1. **Engine sanity — sim vs analytical MVA** (`engine_check`). In the single-station,
   QoS-off, exponential-service regime the simulation IS the closed queueing network that
   `control/qnetwork_model.py` solves exactly (load-dependent MVA). So the DES engine must
   reproduce MVA's R(N)/X(N) within stochastic noise. This needs no backend and catches
   modeling bugs before any testbed comparison.

2. **Testbed calibration — sim vs the real rig** (`fit_service` + `validate`, Gate G5).
   Calibrate the mean service time `S` (and the service-time spread `CV`) from the
   *uncontended* operating point, then predict R(N) for a sweep and compare to what the
   real backend measured. Target: MAPE <= 20% on the held-out sweep (same bar as the
   analytical model's Gate G3). The measurements come from `experiments/e8_sim_validation.py`,
   which reuses the E6 multi-process harness against the real reference server.

Calibration protocol (plan section 6.13): fit on the uncontended point, validate on the
rest — never fit on the test set.
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass

from control import qnetwork_model
from simulator.des_model import BackendSpec, SimConfig, TierSpec, run_sim, summarize


@dataclass
class ValidationRow:
    n: int
    measured_ms: float
    sim_ms: float
    abs_pct_err: float


# ---------------------------------------------------------------------------
# Level 1 — engine sanity against analytical MVA
# ---------------------------------------------------------------------------

def engine_check(ns: list[int], c: int, service_ms: float, think_ms: float,
                 horizon_s: float = 40.0, warmup_s: float = 8.0,
                 seed: int = 0) -> tuple[list[ValidationRow], float]:
    """Sim (exponential service, single station, QoS off) vs load-dependent MVA.

    Returns (rows, MAPE). Exponential service makes the closed network product-form, so MVA
    is exact and the sim should match within stochastic noise.
    """
    rows: list[ValidationRow] = []
    for n in ns:
        cfg = SimConfig(
            backends=[BackendSpec("s", pool_size=c, service_ms=service_ms,
                                  service_cv=1.0, service_dist="exponential")],
            tiers=[TierSpec("t", n_agents=n, think_ms=think_ms, weight=1.0,
                            mix={"s": 1.0})],
            horizon_s=horizon_s, warmup_s=warmup_s, seed=seed)
        sim_r = summarize(run_sim(cfg), cfg)["per_tier"]["t"]["mean_ms"]
        mva_r = qnetwork_model.predict(n, c, service_ms, think_ms).response_ms
        err = abs(sim_r - mva_r) / mva_r * 100 if mva_r else float("nan")
        rows.append(ValidationRow(n, round(mva_r, 2), round(sim_r, 2), round(err, 2)))
    mape = sum(r.abs_pct_err for r in rows) / len(rows)
    return rows, mape


# ---------------------------------------------------------------------------
# Level 2 — testbed calibration (Gate G5)
# ---------------------------------------------------------------------------

def fit_service(uncontended_service_ms: list[float]) -> tuple[float, float]:
    """Fit (mean S, CV) from uncontended per-call service-time samples (measured at N=1,
    where response == service because nothing queues)."""
    if not uncontended_service_ms:
        return 0.0, 0.3
    mean = statistics.fmean(uncontended_service_ms)
    if len(uncontended_service_ms) > 1 and mean > 0:
        cv = statistics.pstdev(uncontended_service_ms) / mean
    else:
        cv = 0.3
    return mean, max(0.0, min(cv, 2.0))


def validate(measured_r_by_n: dict[int, float], c: int, service_ms: float,
             think_ms: float, cv: float = 0.3, service_dist: str = "lognormal",
             horizon_s: float = 40.0, warmup_s: float = 8.0,
             seed: int = 0) -> tuple[list[ValidationRow], float]:
    """Run the sim at each N in the measured sweep and compare mean response to the real
    rig. Returns (rows, MAPE). Gate G5 passes when MAPE <= 20%."""
    rows: list[ValidationRow] = []
    for n, measured in sorted(measured_r_by_n.items()):
        cfg = SimConfig(
            backends=[BackendSpec("backend", pool_size=c, service_ms=service_ms,
                                  service_cv=cv, service_dist=service_dist)],
            tiers=[TierSpec("t", n_agents=n, think_ms=think_ms, weight=1.0,
                            mix={"backend": 1.0})],
            horizon_s=horizon_s, warmup_s=warmup_s, seed=seed)
        sim_r = summarize(run_sim(cfg), cfg)["per_tier"]["t"]["mean_ms"]
        err = abs(measured - sim_r) / measured * 100 if measured else float("nan")
        rows.append(ValidationRow(n, round(measured, 2), round(sim_r, 2), round(err, 2)))
    mape = sum(r.abs_pct_err for r in rows) / len(rows)
    return rows, mape


def print_table(rows: list[ValidationRow], mape: float, left: str, right: str,
                gate: str | None = None) -> None:
    print(f"\n{'N':>5}{left:>15}{right:>15}{'abs % err':>12}")
    for r in rows:
        print(f"{r.n:>5}{r.measured_ms:>13.1f}ms{r.sim_ms:>13.1f}ms{r.abs_pct_err:>11.1f}%")
    print(f"\nMAPE = {mape:.1f}%" + (f"   {gate}" if gate else ""))


if __name__ == "__main__":
    # Engine sanity demo: sim vs MVA, pool=4, S=20ms, Z=10ms.
    rows, mape = engine_check([1, 2, 4, 8, 16, 32], c=4, service_ms=20.0, think_ms=10.0)
    print_table(rows, mape, "MVA R(N)", "sim R(N)",
                gate="ENGINE OK (<=8%)" if mape <= 8 else "ENGINE DRIFT (>8%)")
