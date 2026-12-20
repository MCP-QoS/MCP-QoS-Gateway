"""Summarize E21 exactly as docs/25 plans it.

    python -m experiments.agent_trace.e21_analyze results/e21/qwen [results/e21/scripted]
"""
from __future__ import annotations

import argparse
import glob
import json
from pathlib import Path

import numpy as np

from experiments.agent_trace import qos_analyze as q

KEYS = ("light_slo", "light_p99", "heavy_p50", "heavy_p99", "heavy_done")


def fmt(v: list[float]) -> str:
    m, h = q.ci(v)
    return f"{m:.1f} ± {h:.1f}"


def recorded(d: Path, focus: str) -> dict:
    plan = json.loads((d / "plan.json").read_text())
    warm, q.STOP = plan["warmup"], plan["warmup"] + plan["duration"]
    runs = {(p, n, r) for r, n, p in plan["plan"]}
    data = {(p, n, r): {w: q.measures(q.jl(d / f"{p}_n{n}_r{r}.jsonl"), lo) for w, lo in (("steady", warm), ("full", 0.))}
            for p, n, r in runs}
    res: dict = {"cells": {}, "contrasts": {}, "caps": {}}
    for n in sorted({n for _, n, _ in runs}):
        reps = sorted({r for _, m, r in runs if m == n})
        policies = [p for p in q.MAIN + ["guard_tiered"] if (p, n, 0) in runs]
        for w in ("steady", "full"):
            print(f"\n== {n} agents, {w} (mean ± 95% CI over {len(reps)} runs)")
            for p in policies:
                cell = {k: [data[p, n, r][w][k] for r in reps] for k in data[p, n, 0][w]}
                res["cells"][f"{n}/{w}/{p}"] = cell
                print(f"{p:13s}", "  ".join(f"{k} {fmt(v)}" for k, v in cell.items()))
            for other in policies:
                if other == focus:
                    continue
                for k in KEYS:
                    diff = [data[focus, n, r][w][k] - data[other, n, r][w][k] for r in reps]
                    m, h = q.ci(diff)
                    res["contrasts"][f"{n}/{w}/{other}/{k}"] = {"mean": m, "half": h, "reps": diff}
                    tag = "  <== PRIMARY" if (n, w, other, k) == (160, "steady", "none", "light_slo") else ""
                    print(f"   {focus} - {other:12s} {k:10s} {m:9.1f} ± {h:.1f}{'' if abs(m) < h else '  *'}{tag}")
        for p in policies:
            if p in ("grad_tiered", "qpc_tiered", "guard_tiered"):
                out = []
                for r in reps:
                    c = [c for t, c in q.caps(d / f"{p}_n{n}_r{r}.controller.jsonl") if warm <= t < q.STOP]
                    out.append((float(np.median(c)), min(c), max(c)))
                res["caps"][f"{n}/{p}"] = out
                print("caps, median [min, max] per run:", n, p, out)
    return res


def scripted(d: Path) -> dict:
    res: dict = {}
    print("\n== scripted workload, urgent tier (mean ± 95% CI)")
    for g in ("cliff", "mismatch"):
        for p in ("qpc_tiered", "guard_tiered"):
            metas = [json.loads(Path(f).read_text()) for f in sorted(glob.glob(str(d / f"rep*/e17_{g}_{p}.meta.json")))]
            for w in ("steady", "full"):
                v = {"slo": [100 * m[w]["interactive"]["compliance"] for m in metas],
                     "p99": [m[w]["interactive"]["p99"] for m in metas]}
                res[f"{g}/{w}/{p}"] = v
                print(f"{g} {w} {p}: within 150 ms {fmt(v['slo'])} %, p99 {fmt(v['p99'])} ms, runs {len(metas)}")
    return res


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("recorded", type=Path)
    a.add_argument("scripted", type=Path, nargs="?")
    a.add_argument("--focus", default="guard_tiered")
    a.add_argument("--out", type=Path, help="summary file; default <recorded>/summary.json")
    o = a.parse_args()
    res = recorded(o.recorded, o.focus)
    if o.scripted:
        res["scripted"] = scripted(o.scripted)
    (o.out or o.recorded / "summary.json").write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
