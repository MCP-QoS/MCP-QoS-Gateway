"""
E8 — simulator calibration & validation (C-E, Gate G5, figure F8).

Validates the discrete-event twin (`simulator/`) at two levels:

  --mode engine   (no backend)  sim vs analytical load-dependent MVA in the single-station
                                exponential regime. Confirms the DES engine reproduces the
                                closed queueing network exactly (stochastic noise only).

  --mode testbed  (real rig)    Gate G5. Measures the REAL reference server over a closed-loop
                                sweep (reusing the E6 multi-process harness), calibrates the
                                sim's service time S and spread CV from the UNCONTENDED point
                                (N=1, response == service), then predicts R(N) for the whole
                                sweep with the sim and reports MAPE vs measured. Passes at
                                MAPE <= 20% (same bar as the analytical model's Gate G3).

Calibrate on the uncontended point, validate on the rest — never fit on the test set.

    python -m experiments.e8_sim_validation --mode engine
    python -m experiments.e8_sim_validation --mode testbed --target http://127.0.0.1:8001/mcp \
        --tool db_query_complex --c 4 --think-ms 0 --ns 1,2,4,6,8,12,16,24,32
"""
from __future__ import annotations

import argparse
import statistics

from experiments.e6_model_validation import _measure, _mean
from simulator import calibrate


def _run_engine(args) -> None:
    ns = [int(x) for x in args.ns.split(",")]
    rows, mape = calibrate.engine_check(ns, c=args.c, service_ms=args.service_ms,
                                        think_ms=args.think_ms)
    print(f"\n=== E8 engine sanity: sim vs load-dependent MVA "
          f"(c={args.c}, S={args.service_ms}ms, Z={args.think_ms}ms, exponential) ===")
    calibrate.print_table(rows, mape, "MVA R(N)", "sim R(N)",
                          gate="ENGINE OK (<=8%)" if mape <= 8 else "ENGINE DRIFT (>8%)")


def _run_testbed(args) -> None:
    ns = [int(x) for x in args.ns.split(",")]

    # 1. Calibrate from the uncontended point: N=1 response == service (nothing queues).
    warm = _measure(1, args.tool, max(40, args.calls), args.think_ms, args.target)
    S, cv = calibrate.fit_service(warm)
    print(f"\n=== E8 sim validation (Gate G5): tool={args.tool} c={args.c} "
          f"Z={args.think_ms}ms dist={args.dist} ===")
    print(f"calibrated from N=1: S={S:.1f}ms  CV={cv:.2f}  "
          f"(mean {statistics.fmean(warm):.1f}ms over {len(warm)} uncontended calls)")

    # 2. Measure the real rig across the sweep.
    measured: dict[int, float] = {}
    for n in ns:
        measured[n] = _mean(_measure(n, args.tool, args.calls, args.think_ms, args.target))

    # 3. Validate the calibrated sim against the measured sweep.
    rows, mape = calibrate.validate(measured, c=args.c, service_ms=S, think_ms=args.think_ms,
                                    cv=cv, service_dist=args.dist)
    calibrate.print_table(rows, mape, "measured R(N)", "sim R(N)",
                          gate=f"GATE G5: {'PASS (<=20%)' if mape <= 20 else 'FAIL (>20%)'}")


def main() -> None:
    p = argparse.ArgumentParser(description="E8 simulator validation (Gate G5)")
    p.add_argument("--mode", choices=["engine", "testbed"], default="engine")
    p.add_argument("--ns", default="1,2,4,8,16,32")
    # engine mode
    p.add_argument("--service-ms", type=float, default=20.0, help="engine mode: S")
    # testbed mode
    p.add_argument("--target", default="http://127.0.0.1:8001/mcp")
    p.add_argument("--tool", default="db_query_complex")
    p.add_argument("--dist", default="lognormal",
                   choices=["deterministic", "exponential", "normal", "lognormal"])
    p.add_argument("--calls", type=int, default=40)
    # shared
    p.add_argument("--c", type=int, default=4, help="backend capacity / pool size")
    p.add_argument("--think-ms", type=float, default=0.0)
    args = p.parse_args()

    if args.mode == "engine":
        _run_engine(args)
    else:
        _run_testbed(args)


if __name__ == "__main__":
    main()
