"""Summarize E19 exactly as docs/23 plans it; anything beyond the plan is printed as post hoc.

    python -m experiments.agent_trace.qos_analyze results/e19
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from scipy import stats

from experiments.agent_trace.qos_replay import MAIN, SIDE
from experiments.agent_trace.replay import SLO_MS, pct

WARM, STOP, TIMEOUT_MS = 18.0, 60.0, 29_900.0
CELLS = [(80, SIDE, 3), (160, MAIN, 5), (320, SIDE, 3)]


def jl(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text().splitlines()]


def ci(v: list[float]) -> tuple[float, float]:
    a = np.asarray(v, float)
    return float(a.mean()), float(stats.t.ppf(.975, len(a) - 1) * a.std(ddof=1) / len(a) ** .5)


def measures(rows: list[dict], lo: float) -> dict[str, float]:
    out: dict[str, float] = {}
    for kind in ("light", "heavy"):
        db = [r for r in rows if r["kind"] == kind and r["backend"] == "postgres"]
        v = [r["latency_ms"] for r in db if lo <= r["t"] < STOP]
        out[f"{kind}_slo"] = 100 * sum(x <= SLO_MS for x in v) / len(v)
        out[f"{kind}_p50"], out[f"{kind}_p99"], out[f"{kind}_n"] = pct(v, .5), pct(v, .99), len(v)
        done = [r for r in db if lo <= r["t"] + r["latency_ms"] / 1000 < STOP
                and not (r["error"] and r["latency_ms"] >= TIMEOUT_MS)]
        out[f"{kind}_done"] = len(done) / (STOP - lo)
        out[f"{kind}_timeouts"] = sum(r["error"] and r["latency_ms"] >= TIMEOUT_MS for r in db)
    return out


def caps(path: Path) -> list[tuple[float, float]]:
    """(seconds since the controller's first record, enforced PostgreSQL cap)."""
    t0, out = None, []
    for d in jl(path):
        t = d.get("ts", d.get("t"))
        t0 = t if t0 is None else t0
        c = d["applied"]["caps"].get("postgres") if "applied" in d else d.get("cap")
        if c is not None:
            out.append((t - t0, float(c)))
    return out


def main() -> None:
    d = Path(sys.argv[1])
    data = {(p, n, r): {w: measures(jl(d / f"{p}_n{n}_r{r}.jsonl"), lo) for w, lo in (("steady", WARM), ("full", 0.))}
            for n, ps, reps in CELLS for p in ps for r in range(reps)}
    res: dict = {"cells": {}, "contrasts": {}, "caps": {}}
    for n, ps, reps in CELLS:
        for w in ("steady", "full"):
            print(f"\n== {n} agents, {w} (mean ± 95% CI over {reps} runs)")
            for p in ps:
                cell = {k: [data[p, n, r][w][k] for r in range(reps)] for k in data[p, n, 0][w]}
                res["cells"][f"{n}/{w}/{p}"] = cell
                print(f"{p:12s}", "  ".join(f"{k} {ci(v)[0]:.1f}±{ci(v)[1]:.1f}" for k, v in cell.items()),
                      " light_slo reps", [round(x, 1) for x in cell["light_slo"]])
            for q in ps:
                if q == "qpc_tiered":
                    continue
                for k in ("light_slo", "light_p99", "heavy_p50", "heavy_p99", "heavy_done"):
                    diff = [data["qpc_tiered", n, r][w][k] - data[q, n, r][w][k] for r in range(reps)]
                    m, h = ci(diff)
                    res["contrasts"][f"{n}/{w}/{q}/{k}"] = {"mean": m, "half": h, "reps": diff}
                    tag = "  <== PRIMARY" if (n, w, q, k) == (160, "steady", "none", "light_slo") else ""
                    print(f"   QPC - {q:12s} {k:10s} {m:9.1f} ± {h:.1f}{'' if abs(m) < h else '  *'}{tag}")
    print("\n== caps in the steady window: median [min, max] per run")
    for n, ps, reps in CELLS:
        for p in ("grad_tiered", "qpc_tiered"):
            out = []
            for r in range(reps):
                path = caps(d / f"{p}_n{n}_r{r}.controller.jsonl")
                s = [c for t, c in path if WARM <= t < STOP]
                out.append((float(np.median(s)), min(s), max(s)))
            res["caps"][f"{n}/{p}"] = out
            print(n, p, out)
    (d / "summary.json").write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
