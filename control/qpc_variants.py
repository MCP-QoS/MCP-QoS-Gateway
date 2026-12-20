"""
Entry point for the E16 probe variants (docs/21). QPC v1 is left untouched: this module swaps the
probe class used by ``control.qpc_controller.run`` and then runs that same control loop, so every
other part of the controller (estimator, optimizer, dwell, actuation, logging) is identical.

    python -m control.qpc_variants --variant v2d --proxy http://127.0.0.1:8010 \\
        --no-warm-start --budget-cap 32 --log results/e16/qpc_log.jsonl

``--variant`` is one of: v1, v2d, v2a. All other flags are those of ``control.qpc_controller``.
Warm start is forced off: an E16 run must not inherit a previous run's identification.
"""
from __future__ import annotations

import sys

from control import qpc_controller as _v0
from control.probe_variants import BisectProbe, ModelProbe

VARIANTS = {
    "v1": lambda budget, dwell: BisectProbe(budget, dwell),
    "v2d": lambda budget, dwell: ModelProbe(budget, dwell, direction="down"),
    "v2a": lambda budget, dwell: ModelProbe(budget, dwell, direction="up"),
}


def main() -> None:
    argv = sys.argv[1:]
    if "--variant" not in argv:
        raise SystemExit(f"--variant is required: one of {sorted(VARIANTS)}")
    i = argv.index("--variant")
    name = argv[i + 1]
    if name not in VARIANTS:
        raise SystemExit(f"unknown variant {name!r}: one of {sorted(VARIANTS)}")
    rest = argv[:i] + argv[i + 2:]
    if "--no-warm-start" not in rest:
        rest.append("--no-warm-start")
    sys.argv = [sys.argv[0]] + rest
    _v0._Probe = VARIANTS[name]          # looked up at call time inside _v0.run
    _v0.main()


if __name__ == "__main__":
    main()
