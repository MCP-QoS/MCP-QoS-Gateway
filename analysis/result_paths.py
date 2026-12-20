"""Where each saved result lives: one folder per experiment below results/ (see results/README.md)."""
from __future__ import annotations

import os
import re

_LOGS = {"cliff": "e07", "mismatch": "e07", "shift": "e09", "e11": "e11", "e14": "e14", "e15": "e15"}


def result_path(root: str, name: str) -> str:
    """Full path of a result file (or glob) from its name, e.g. ("results", "e7_cliff_qpc.csv")."""
    if m := re.match(r"(?:trace_)?e(\d+)(?:pg)?[_.]", name):
        folder = f"e{int(m[1]):02d}"
    elif m := re.match(r"(?:qpc|adaptive)_log_([a-z0-9]+)\.", name):
        folder = _LOGS[m[1]]
    elif name.startswith("sim_"):
        folder = "simulation"
    else:
        raise ValueError(f"no result folder is defined for {name!r}")
    return os.path.join(root, folder, name)


def reps_dir(root: str, experiment: int) -> str:
    return os.path.join(root, f"e{experiment:02d}", "reps")
