"""Summarize E20 exactly as docs/24 plans it.

    python -m experiments.agent_trace.e20_analyze results/e20/qwen
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

from experiments.agent_trace import qos_analyze as q

POLICIES, STEADY, END = ("none", "netflix_tiered", "guard_tiered"), 80., 300.
PAIRS = (("guard_tiered", "netflix_tiered"), ("guard_tiered", "none"), ("netflix_tiered", "none"))
CELLS = ((160, 5), (80, 3))
KEYS = ("light_slo", "light_p99", "heavy_p50", "heavy_done")


def main() -> None:
    d = Path(sys.argv[1])
    res: dict = {"cells": {}, "contrasts": {}, "caps": {}, "lost": {}}
    for n, reps in CELLS:
        raw = {(p, r): q.jl(d / f"{p}_n{n}_r{r}.jsonl") for p in POLICIES for r in range(reps)}
        for w, lo, hi in (("full", 0., END), ("steady", STEADY, END), ("first60", 0., 60.), ("first120", 0., 120.), ("first180", 0., 180.)):
            q.STOP = hi
            data = {k: q.measures(v, lo) for k, v in raw.items()}
            print(f"\n== {n} agents, {w} (mean ± 95% CI over {reps} runs)")
            for p in POLICIES:
                cell = {k: [data[p, r][k] for r in range(reps)] for k in data[p, 0]}
                res["cells"][f"{n}/{w}/{p}"] = cell
                print(f"{p:15s}", "  ".join("{} {:.1f}±{:.1f}".format(k, *q.ci(cell[k])) for k in KEYS),
                      " light_slo reps", [round(x, 1) for x in cell["light_slo"]])
            for a, b in PAIRS:
                for k in KEYS:
                    diff = [data[a, r][k] - data[b, r][k] for r in range(reps)]
                    m, h = q.ci(diff)
                    res["contrasts"][f"{n}/{w}/{a}-{b}/{k}"] = {"mean": m, "half": h, "reps": diff}
                    tag = "  <== PRIMARY" if (n, w, b, k) == (160, "full", "netflix_tiered", "light_slo") else ""
                    print(f"   {a} - {b:15s} {k:10s} {m:9.1f} ± {h:.1f}{'' if abs(m) < h else '  *'}{tag}")
        for p in POLICIES[1:]:
            out = []
            for r in range(reps):
                path = [(0., 32.)] + q.caps(d / f"{p}_n{n}_r{r}.controller.jsonl")
                t, c = np.array(path).T
                s = c[np.searchsorted(t, np.arange(STEADY, END), side="right") - 1]     # cap in force each second
                out.append((float(np.median(s)), float(s.min()), float(s.max())))
            res["caps"][f"{n}/{p}"] = out
            print("cap per second from 80 s, median [min, max] per run:", n, p, out)
        res["lost"].update({f"{p}_n{n}_r{r}": sum("lost" in x for x in v) for (p, r), v in raw.items()})
    print("\nlost calls:", {k: v for k, v in res["lost"].items() if v})
    (d / "summary.json").write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
