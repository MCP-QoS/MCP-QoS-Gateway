"""
Multi-rep experiment runner — the statistical-rigor layer for the paper (P8 / Gate G7).

Systems-paper reviewers want variance, not a single lucky run. This wraps the proven
full-stack gate scripts to run each experiment N times, snapshots every rep's outputs
under results/e<NN>/reps/rep<k>/, and then aggregates the headline metrics across reps
into mean ± Student-t 95% CI tables for the paper.

Supported experiments:
  e7   — QPC vs static (cliff + mismatch regimes; randomized policy order)
  e9   — capacity shift (static vs QPC)
  e12  — blind capacity ID on real MCP Postgres (QPC blind only; no policy order)
  e15  — blind capacity ID on rate-limited API (QPC blind only; script handles reps)

E13 (ablation) has its own --reps 5 built-in; run: python -m experiments.e13_ablation --reps 5

Because it stands up Postgres + the proxy + servers, the *run* phase must execute where the
testbed runs (local PG on :5433, ports free). The *aggregate* phase is pure file-reading and
runs anywhere.

    python -m experiments.repeat --exp e7 --reps 5 --seed 42      # run + aggregate
    python -m experiments.repeat --exp e9 --reps 5
    python -m experiments.repeat --exp e12 --reps 3
    python -m experiments.repeat --exp e15 --reps 5
    python -m experiments.repeat --exp e7 --aggregate-only        # tables from existing reps
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import random
import shutil
import subprocess


from analysis import result_paths
from analysis.result_paths import result_path
from analysis.stats import mean_t_ci

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

EXP = {
    "e7": {
        "script": "scripts/run_e7.sh",
        "policies": ["baseline", "static8", "static4", "adaptive", "qpc"],
        "result_glob": "e7_*",
        "regimes": ["cliff", "mismatch"],
    },
    "e9": {
        "script": "scripts/run_e9.sh",
        "policies": ["static", "qpc"],
        "result_glob": "e9_*",
        "regimes": [None],
    },
    "e12": {
        "script": "scripts/run_e12.sh",
        "policies": ["qpc"],
        "result_glob": "e12_*",
        "regimes": [None],
        "also_snapshot": ["e11_qpc.*", "qpc_log_e11.*"],
    },
    "e15": {
        "script": "scripts/run_e15.sh",
        "policies": ["qpc"],
        "result_glob": "e15_*",
        "regimes": [None],
        "also_snapshot": ["qpc_log_e15.*"],
    },
}


def _snapshot(spec: dict, dest: str) -> int:
    """Copy this rep's result files (csv + meta.json + traces) into dest/. Returns count."""
    os.makedirs(dest, exist_ok=True)
    n = 0
    patterns = [f"{spec['result_glob']}.csv", f"{spec['result_glob']}.meta.json"]
    for extra in spec.get("also_snapshot", []):
        patterns.append(extra)
    for pat in patterns:
        for src in glob.glob(result_path(os.path.join(ROOT, "results"), pat)):
            shutil.copy2(src, os.path.join(dest, os.path.basename(src)))
            n += 1
    return n


def run(exp: str, reps: int, seed: int, out_root: str) -> None:
    spec = EXP[exp]
    script = os.path.join(ROOT, spec["script"])
    if not os.path.exists(script):
        raise SystemExit(f"missing runner script: {script}")

    # E15: the script already has an internal rep loop; call it once with REPS=N
    if exp == "e15":
        env = {**os.environ, "REPS": str(reps), "E15_SEED": str(seed)}
        print(f"\n===== {exp} — calling script with REPS={reps} =====")
        r = subprocess.run(["bash", script], cwd=ROOT, env=env)
        if r.returncode != 0:
            print(f"  E15 script FAILED (exit {r.returncode})")
        return

    rng = random.Random(seed)
    for k in range(reps):
        order = spec["policies"][:]
        rng.shuffle(order)                          # randomized policy order per rep
        env = {**os.environ, "POLICIES": " ".join(order)}
        print(f"\n===== {exp} rep {k+1}/{reps} — policy order: {' '.join(order)} =====")
        r = subprocess.run(["bash", script], cwd=ROOT, env=env)
        if r.returncode != 0:
            print(f"  rep {k+1} FAILED (exit {r.returncode}); continuing")
            continue
        dest = os.path.join(ROOT, out_root, exp, f"rep{k}")
        got = _snapshot(spec, dest)
        print(f"  snapshotted {got} files → {dest}")


# ── Aggregation across reps ─────────────────────────────────────────────────────

def _metric(meta: dict) -> dict:
    """Pull the headline scalars from one rep's meta.json (any experiment shape)."""
    m: dict[str, float] = {}
    pt = meta.get("per_tier", {}).get("interactive")
    if pt:                                           # e7 shape
        m["int_p99"] = pt.get("p99")
        m["int_compliance"] = pt.get("compliance")
    if "objective_J" in meta:
        m["objective_J"] = meta["objective_J"]
    if "phase2" in meta:                             # e9: post-shift phase is the story
        m["post_shift_p99"] = meta["phase2"].get("p99")
        m["post_shift_compliance"] = meta["phase2"].get("compliance")
    # e12 shape: blind capacity identification
    if "blind_identified_cap" in meta:
        m["blind_cap"] = meta["blind_identified_cap"]
        m["swept_knee"] = meta.get("swept_knee")
        m["ground_truth_c"] = meta.get("ground_truth_c")
    # e15 shape: blind API capacity identification
    if "interactive_p99" in meta:
        m["int_p99"] = meta["interactive_p99"]
        m["int_compliance"] = meta.get("interactive_compliance")
    if "experiment" in meta and meta["experiment"] == "e15_api_blind" and "blind_identified_cap" in meta:
        m["blind_cap"] = meta["blind_identified_cap"]
        m["swept_knee"] = meta.get("swept_knee")
        m["ground_truth_c"] = meta.get("ground_truth_c")
    return m


def _key(meta: dict, fname: str) -> str:
    rg = meta.get("regime", "")
    pol = meta.get("policy", os.path.basename(fname).split("_")[1] if "_" in fname else "?")
    exp_name = meta.get("experiment", "")
    # e12/e15: single-policy experiments; key by experiment name
    if exp_name in ("e12_blind_id", "e15_api_blind"):
        return exp_name
    return f"{rg}/{pol}" if rg else pol


def aggregate(exp: str, out_root: str, out_md: str) -> None:
    reps_dir = result_paths.reps_dir(os.path.join(ROOT, out_root), int(exp[1:]))
    rep_dirs = sorted(glob.glob(os.path.join(reps_dir, "rep*")))
    if not rep_dirs:
        print(f"no reps found under {reps_dir} — run without --aggregate-only first"); return

    # collect metric samples per condition-key across reps
    acc: dict[str, dict[str, list]] = {}
    for rd in rep_dirs:
        for meta_path in glob.glob(os.path.join(rd, "*.meta.json")):
            meta = json.load(open(meta_path))
            key = _key(meta, meta_path)
            for name, val in _metric(meta).items():
                if isinstance(val, (int, float)):
                    acc.setdefault(key, {}).setdefault(name, []).append(float(val))

    n_reps = len(rep_dirs)
    lines = [f"# {exp.upper()} — across-rep summary ({n_reps} reps, randomized order)", "",
             "_Mean ± Student-t 95% CI over reps. Generated by `experiments.repeat`._", ""]
    # union of metric names, stable order
    metric_order = ["int_p99", "int_compliance", "objective_J", "post_shift_p99", "post_shift_compliance",
                    "blind_cap", "swept_knee", "ground_truth_c"]
    present = [m for m in metric_order if any(m in v for v in acc.values())]
    lines += ["| Condition | " + " | ".join(present) + " |",
              "|" + "---|" * (len(present) + 1)]
    for key in sorted(acc):
        cells = []
        for name in present:
            xs = acc[key].get(name)
            if not xs:
                cells.append("—"); continue
            mu, lo, hi = mean_t_ci(xs)
            half = (hi - lo) / 2
            cells.append(f"{mu:.3g} ± {half:.2g}" if n_reps > 1 else f"{mu:.3g} (n=1)")
        lines.append(f"| {key} | " + " | ".join(cells) + " |")
    lines.append("")

    os.makedirs(os.path.dirname(out_md), exist_ok=True)
    with open(out_md, "w") as fh:
        fh.write("\n".join(lines))
    print(f"wrote {out_md}")
    print("\n".join(lines))


def main() -> None:
    ap = argparse.ArgumentParser(description="Multi-rep gate runner + across-rep aggregator")
    ap.add_argument("--exp", choices=list(EXP), required=True)
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out-root", default="results", help="reps go to <out-root>/e<NN>/reps")
    ap.add_argument("--aggregate-only", action="store_true", help="skip runs; aggregate existing reps")
    args = ap.parse_args()

    if not args.aggregate_only:
        run(args.exp, args.reps, args.seed, args.out_root)
    aggregate(args.exp, args.out_root, os.path.join("results/tables", f"reps_{args.exp}.md"))


if __name__ == "__main__":
    main()
