"""Pre-registered Stage A analysis (docs/17 §6, GO-1). Written and committed before the Stage A
data was read; run once on the finished dataset.

Estimand:  Δ_signal = P(signaled tool chosen | busy) − P(signaled tool chosen | placebo)
Estimator: for agent i, d_i = (share of its valid A3 decisions choosing the signaled tool)
           − (the same share in A2);  Δ̂ = mean_i d_i
CI:        paired cluster bootstrap over agents, 10,000 resamples, two-sided 95% percentile
GO-1:      passes iff Δ̂ ≤ −0.15 AND the 95% CI excludes 0

Rules fixed in docs/17 §6:
  * `wait` counts as "not the signaled tool" (primary). Sensitivity: waits excluded.
  * `invalid` decisions are excluded and counted per cell; > 5% invalid flags the run.
  * An agent with no valid decision in either cell of a contrast drops out of that contrast
    (reported).
Reported, not gating: A4 − A1 (natural feedback), A2 − A1 (placebo text), per-agent d_i,
per-cell wait / invalid rates, and the contrast split by the signaled tool's quality
(primary vs replica) as the §7 robustness check.

    python -m experiments.pilot.analysis       # -> results/pilot/stage_a_analysis.{json,md}
"""
from __future__ import annotations

import json
import os
from collections import defaultdict

import numpy as np

from experiments.pilot.stack import ROOT

OUT = os.path.join(ROOT, "results", "pilot")
N_BOOT = 10_000
BOOT_SEED = 20261006
GO1_THRESHOLD = -0.15
INVALID_FLAG = 0.05


def load(path: str | None = None) -> list[dict]:
    with open(path or os.path.join(OUT, "stage_a_decisions.jsonl")) as fh:
        return [json.loads(line) for line in fh if line.strip()]


def _share(rows: list[dict], exclude_waits: bool) -> float | None:
    """Share of valid decisions that chose the signaled tool."""
    valid = [r for r in rows if r["action"] != "invalid"
             and not (exclude_waits and r["action"] == "wait")]
    if not valid:
        return None
    return sum(bool(r["chose_signaled"]) for r in valid) / len(valid)


def paired_diffs(rows: list[dict], cell_x: str, cell_y: str, exclude_waits: bool = False,
                 agents: set | None = None) -> dict[int, float]:
    """agent -> share(cell_x) − share(cell_y), for agents with valid decisions in both."""
    by = defaultdict(list)
    for r in rows:
        by[(r["agent"], r["cell"])].append(r)
    out = {}
    for a in sorted({r["agent"] for r in rows}):
        if agents is not None and a not in agents:
            continue
        sx, sy = _share(by[(a, cell_x)], exclude_waits), _share(by[(a, cell_y)], exclude_waits)
        if sx is not None and sy is not None:
            out[a] = sx - sy
    return out


def bootstrap_ci(d: dict[int, float], n_boot: int = N_BOOT, seed: int = BOOT_SEED) -> tuple[float, float, float]:
    """(mean, lo, hi): percentile CI from resampling agents (each agent's d_i is one cluster)."""
    x = np.array(list(d.values()), dtype=float)
    if x.size == 0:
        return float("nan"), float("nan"), float("nan")
    rng = np.random.default_rng(seed)
    means = x[rng.integers(0, x.size, size=(n_boot, x.size))].mean(axis=1)
    lo, hi = np.percentile(means, [2.5, 97.5])
    return float(x.mean()), float(lo), float(hi)


def contrast(rows, cell_x, cell_y, **kw) -> dict:
    d = paired_diffs(rows, cell_x, cell_y, **kw)
    mean, lo, hi = bootstrap_ci(d)
    return {"contrast": f"{cell_x} - {cell_y}", "estimate": mean, "ci95": [lo, hi],
            "n_agents": len(d), "per_agent": {str(k): round(v, 4) for k, v in d.items()}}


def cell_rates(rows) -> dict:
    out = {}
    for cell in sorted({r["cell"] for r in rows}):
        rs = [r for r in rows if r["cell"] == cell]
        out[cell] = {"decisions": len(rs),
                     "invalid": sum(r["action"] == "invalid" for r in rs),
                     "wait": sum(r["action"] == "wait" for r in rs),
                     "chose_signaled": sum(bool(r.get("chose_signaled")) for r in rs)}
    return out


def analyze(rows: list[dict]) -> dict:
    primary = contrast(rows, "A3", "A2")
    go1 = (primary["n_agents"] > 0 and primary["estimate"] <= GO1_THRESHOLD
           and (primary["ci95"][1] < 0 or primary["ci95"][0] > 0))
    invalid_frac = sum(r["action"] == "invalid" for r in rows) / len(rows)
    by_quality = {}
    for q in ("primary", "replica"):
        agents = {r["agent"] for r in rows if r["signaled_quality"] == q}
        by_quality[q] = contrast(rows, "A3", "A2", agents=agents)
    return {
        "go1": {"pass": bool(go1), "threshold": GO1_THRESHOLD, **primary},
        "secondary": {"natural_feedback_A4_minus_A1": contrast(rows, "A4", "A1"),
                      "placebo_text_A2_minus_A1": contrast(rows, "A2", "A1")},
        "sensitivity_waits_excluded": contrast(rows, "A3", "A2", exclude_waits=True),
        "robustness_by_signaled_quality": by_quality,
        "cells": cell_rates(rows),
        "invalid_frac": round(invalid_frac, 4), "invalid_flag": invalid_frac > INVALID_FLAG,
        "n_decisions": len(rows), "n_agents": len({r["agent"] for r in rows}),
        "bootstrap": {"resamples": N_BOOT, "seed": BOOT_SEED, "method": "paired cluster (agents), percentile"},
    }


def _pp(x: float) -> str:
    return f"{x * 100:+.1f} pp"


def report_md(res: dict) -> str:
    g = res["go1"]
    lines = ["# Stage A — pre-registered GO-1 analysis (docs/17 §6)", "",
             f"**GO-1: {'PASS' if g['pass'] else 'FAIL'}** — Δ̂ = {_pp(g['estimate'])}, "
             f"95% CI [{_pp(g['ci95'][0])}, {_pp(g['ci95'][1])}], {g['n_agents']} agents "
             f"(pass iff Δ̂ ≤ −15 pp and CI excludes 0).", "",
             "| Contrast | Estimate | 95% CI | Agents |", "|---|--:|---|--:|"]
    rows = [("A3 − A2 (signal content, primary)", g),
            ("A4 − A1 (natural feedback)", res["secondary"]["natural_feedback_A4_minus_A1"]),
            ("A2 − A1 (placebo text)", res["secondary"]["placebo_text_A2_minus_A1"]),
            ("A3 − A2, waits excluded (sensitivity)", res["sensitivity_waits_excluded"]),
            ("A3 − A2, signaled tool = primary", res["robustness_by_signaled_quality"]["primary"]),
            ("A3 − A2, signaled tool = replica", res["robustness_by_signaled_quality"]["replica"])]
    for name, c in rows:
        lines.append(f"| {name} | {_pp(c['estimate'])} | [{_pp(c['ci95'][0])}, {_pp(c['ci95'][1])}] "
                     f"| {c['n_agents']} |")
    lines += ["", "| Cell | Decisions | Chose signaled | Wait | Invalid |", "|---|--:|--:|--:|--:|"]
    for cell, c in res["cells"].items():
        lines.append(f"| {cell} | {c['decisions']} | {c['chose_signaled']} | {c['wait']} | {c['invalid']} |")
    lines += ["", f"Invalid fraction: {res['invalid_frac']:.2%}"
              + (" — **flagged (> 5%)**" if res["invalid_flag"] else "") + ".",
              f"Bootstrap: {res['bootstrap']['resamples']} resamples, seed {res['bootstrap']['seed']}, "
              f"{res['bootstrap']['method']}."]
    return "\n".join(lines) + "\n"


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser(description="Stage A GO-1 analysis across models and framings")
    ap.add_argument("--input", type=str, default=None,
                    help="Input decisions JSONL file (default: stage_a_decisions.jsonl)")
    a = ap.parse_args()

    in_path = a.input or os.path.join(OUT, "stage_a_decisions.jsonl")
    res = analyze(load(in_path))

    if a.input:
        base, _ = os.path.splitext(a.input)
        out_json = f"{base}_analysis.json"
        out_md = f"{base}_analysis.md"
    else:
        out_json = os.path.join(OUT, "stage_a_analysis.json")
        out_md = os.path.join(OUT, "stage_a_analysis.md")

    with open(out_json, "w") as fh:
        json.dump(res, fh, indent=2)
    md = report_md(res)
    with open(out_md, "w") as fh:
        fh.write(md)
    print(md)


if __name__ == "__main__":
    main()
