"""Consolidated Multi-Model by Prompt-Framing Analysis for Study A (docs/17 Amendment 4).

Computes within-cell contrasts (A3-A2, A4-A1, A2-A1) and cross-framing interaction contrasts
(e.g., Δ_latency,P2 − Δ_latency,P1) with paired agent cluster-bootstrap confidence intervals.
"""
from __future__ import annotations

import json
import os
from collections import Counter, defaultdict

import numpy as np

from experiments.pilot import config
from experiments.pilot.analysis import (
    BOOT_SEED,
    N_BOOT,
    _pp,
    _share,
    bootstrap_ci,
    contrast,
    paired_diffs,
)
from experiments.pilot.stack import ROOT

OUT = os.path.join(ROOT, "results", "pilot")
MODELS = ["qwen3:8b", "llama3.1:8b"]
FRAMINGS = ["P1", "P2", "P3"]


def get_filepath(model: str, framing: str) -> str:
    model_slug = model.replace(":", "_").replace(".", "_")
    if model == "qwen3:8b" and framing == "P1":
        # Check standard default file
        p = os.path.join(OUT, "stage_a_decisions.jsonl")
        if os.path.isfile(p):
            return p
    p_variant = os.path.join(OUT, f"stage_a_{model_slug}_{framing}_decisions.jsonl")
    return p_variant


def load_run(model: str, framing: str) -> list[dict] | None:
    p = get_filepath(model, framing)
    if not os.path.isfile(p):
        return None
    with open(p) as f:
        return [json.loads(line) for line in f if line.strip()]


def framing_interaction_contrast(rows_fa: list[dict], rows_fb: list[dict],
                                 cell_x: str = "A4", cell_y: str = "A1",
                                 n_boot: int = N_BOOT, seed: int = BOOT_SEED) -> dict:
    """Agent-paired difference: d_i(Fa) - d_i(Fb) where d_i = share(cell_x) - share(cell_y)."""
    d_fa = paired_diffs(rows_fa, cell_x, cell_y)
    d_fb = paired_diffs(rows_fb, cell_x, cell_y)
    common_agents = sorted(set(d_fa.keys()) & set(d_fb.keys()))
    diffs = {a: d_fa[a] - d_fb[a] for a in common_agents}
    mean, lo, hi = bootstrap_ci(diffs, n_boot=n_boot, seed=seed)
    return {
        "estimate": mean,
        "ci95": [lo, hi],
        "n_agents": len(common_agents),
        "per_agent": {str(k): round(v, 4) for k, v in diffs.items()}
    }


def analyze_matrix() -> dict:
    matrix_results = {}
    interactions = {}

    for m in MODELS:
        matrix_results[m] = {}
        for f in FRAMINGS:
            rows = load_run(m, f)
            if rows is None:
                matrix_results[m][f] = None
                continue

            # Core contrasts
            sig = contrast(rows, "A3", "A2")
            lat = contrast(rows, "A4", "A1")
            placebo = contrast(rows, "A2", "A1")
            lat_primary = contrast(rows, "A4", "A1",
                                   agents={r["agent"] for r in rows if r["signaled_quality"] == "primary"})
            sig_primary = contrast(rows, "A3", "A2",
                                   agents={r["agent"] for r in rows if r["signaled_quality"] == "primary"})

            # Action breakdowns
            actions_by_cell = {}
            for cell in ["A1", "A2", "A3", "A4"]:
                rs = [r for r in rows if r["cell"] == cell]
                actions_by_cell[cell] = dict(Counter(r["action"] for r in rs))

            matrix_results[m][f] = {
                "n_decisions": len(rows),
                "delta_signal": sig,
                "delta_latency": lat,
                "delta_placebo": placebo,
                "delta_latency_primary": lat_primary,
                "delta_signal_primary": sig_primary,
                "actions": actions_by_cell,
                "median_llm_latency_s": round(float(np.median([r["latency_s"] for r in rows])), 2),
            }

        # Interaction contrasts vs P1
        interactions[m] = {}
        p1_rows = load_run(m, "P1")
        if p1_rows:
            for f in ["P2", "P3"]:
                f_rows = load_run(m, f)
                if f_rows:
                    interactions[m][f"{f}_minus_P1_latency"] = framing_interaction_contrast(
                        f_rows, p1_rows, cell_x="A4", cell_y="A1"
                    )
                    interactions[m][f"{f}_minus_P1_signal"] = framing_interaction_contrast(
                        f_rows, p1_rows, cell_x="A3", cell_y="A2"
                    )

    return {"matrix": matrix_results, "interactions": interactions}


def report_matrix_md(res: dict) -> str:
    lines = [
        "# Study A: Multi-Model by Prompt-Framing Consolidated Analysis",
        "",
        "## 1. Model-by-Framing Estimands",
        "",
        "| Model | Framing | N | Δ_signal (A3−A2) | 95% CI | Δ_latency (A4−A1) | 95% CI | Placebo (A2−A1) |",
        "|---|---|--:|--:|---|--:|---|--:|",
    ]

    for m in MODELS:
        for f in FRAMINGS:
            data = res["matrix"].get(m, {}).get(f)
            if not data:
                lines.append(f"| {m} | {f} | *pending* | - | - | - | - | - |")
                continue
            s = data["delta_signal"]
            l = data["delta_latency"]
            p = data["delta_placebo"]
            lines.append(
                f"| `{m}` | {f} | {data['n_decisions']} | "
                f"{_pp(s['estimate'])} | [{_pp(s['ci95'][0])}, {_pp(s['ci95'][1])}] | "
                f"{_pp(l['estimate'])} | [{_pp(l['ci95'][0])}, {_pp(l['ci95'][1])}] | "
                f"{_pp(p['estimate'])} |"
            )

    lines.extend([
        "",
        "## 2. Framing-by-Latency Interaction Contrasts",
        "",
        "> Contrast: $\Delta_{\mathrm{latency}, F} - \Delta_{\mathrm{latency}, P1}$ testing whether explicit framing modifies physical latency response.",
        "",
        "| Model | Framing Contrast | Estimate | 95% Agent-Cluster CI | N Agents |",
        "|---|---|--:|---|--:|",
    ])

    for m in MODELS:
        for f in ["P2", "P3"]:
            key = f"{f}_minus_P1_latency"
            c = res["interactions"].get(m, {}).get(key)
            if c:
                lines.append(
                    f"| `{m}` | {f} − P1 (Latency) | {_pp(c['estimate'])} | [{_pp(c['ci95'][0])}, {_pp(c['ci95'][1])}] | {c['n_agents']} |"
                )
            else:
                lines.append(f"| `{m}` | {f} − P1 (Latency) | *pending* | - | - |")

    lines.extend([
        "",
        "## 3. Action Distributions (Cell A3 - Busy Signal)",
        "",
        "| Model | Framing | A (Primary) | B (Replica) | Wait | Invalid |",
        "|---|---|--:|--:|--:|--:|",
    ])

    for m in MODELS:
        for f in FRAMINGS:
            data = res["matrix"].get(m, {}).get(f)
            if not data:
                continue
            act = data["actions"].get("A3", {})
            lines.append(
                f"| `{m}` | {f} | {act.get('A', 0)} | {act.get('B', 0)} | {act.get('wait', 0)} | {act.get('invalid', 0)} |"
            )

    return "\n".join(lines) + "\n"


def main() -> None:
    res = analyze_matrix()
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "study_a_matrix_analysis.json"), "w") as f:
        json.dump(res, f, indent=2)
    md = report_matrix_md(res)
    with open(os.path.join(OUT, "study_a_matrix_analysis.md"), "w") as f:
        f.write(md)
    print(md)


if __name__ == "__main__":
    main()
