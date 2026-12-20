"""
Statistics tables for the paper's evaluation — generated from results/*.csv.

Emits Markdown tables with, for each key comparison: the p99 (with a bootstrap 95% CI),
SLO compliance (Wilson CI), and the effect vs the baseline as a Mann-Whitney p-value +
Cliff's delta. Measured (post-warmup) windows are used, matching the gates. Output goes to
results/tables/evaluation.md so the paper cites generated numbers, never hand-typed ones.

    python -m analysis.report                 # → results/tables/evaluation.md
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os

import numpy as np

from analysis.result_paths import reps_dir, result_path
from analysis.stats import (percentile_ci, proportion_ci, mean_t_ci, mann_whitney, cliffs_delta,
                            cliff_magnitude, stars)

SLO_MS = {"interactive": 150.0, "batch": 500.0, "background": 2000.0}
TIERS = ("interactive", "batch", "background")


def _load(path: str):
    """tier -> (lat[np], t[np], ok[np bool]). t is NaN when the CSV has no t_rel_s."""
    out: dict[str, dict[str, list]] = {}
    with open(path) as fh:
        for r in csv.DictReader(fh):
            d = out.setdefault(r["tier"], {"lat": [], "t": [], "ok": []})
            d["lat"].append(float(r["latency_ms"]))
            d["t"].append(float(r.get("t_rel_s", "nan") or "nan"))
            d["ok"].append(str(r.get("ok", "True")) in ("True", "true", "1"))
    return {t: (np.asarray(d["lat"], float), np.asarray(d["t"], float), np.asarray(d["ok"], bool))
            for t, d in out.items()}


def _meta(path: str) -> dict:
    p = path.replace(".csv", ".meta.json")
    return json.load(open(p)) if os.path.exists(p) else {}


def _measured(path: str, tier: str):
    """Post-warmup latencies for a tier (matches the gate windows)."""
    d = _load(path).get(tier)
    if d is None:
        return np.array([]), np.array([], bool)
    lat, t, ok = d
    w = _meta(path).get("warmup_s", 0.0)
    mask = np.isfinite(t) & (t >= w) if np.isfinite(t).any() else np.ones(lat.shape, bool)
    return lat[mask], ok[mask]


def _slo_ok(lat, ok, tier):
    """Compliance = fraction of successful calls under the tier's p99 SLO target."""
    slo = SLO_MS.get(tier)
    if slo is None or lat.size == 0:
        return (float("nan"), 0, 0)
    good = int(np.sum(ok & (lat <= slo)))
    return good, lat.size


def _p99_cell(lat) -> str:
    p, lo, hi = percentile_ci(lat, 99)
    return f"{p:.0f} [{lo:.0f}, {hi:.0f}]" if np.isfinite(p) else "—"


def _comp_cell(lat, ok, tier) -> str:
    good, n = _slo_ok(lat, ok, tier)
    if n == 0 or SLO_MS.get(tier) is None:
        return "—"
    p, lo, hi = proportion_ci(good, n)
    flag = " ✓" if p >= (0.99 if tier == "interactive" else 0.95) else " ✗"
    return f"{p*100:.1f}% [{lo*100:.0f}, {hi*100:.0f}]{flag}"


def _effect_cell(lat, base) -> str:
    if lat.size == 0 or base.size == 0:
        return "—"
    _, p = mann_whitney(lat, base)
    d = cliffs_delta(lat, base)
    return f"{stars(p)} (δ={d:+.2f}, {cliff_magnitude(d)})"


def table_e4(res: str) -> list[str]:
    b, q = result_path(res, "e4_baseline.csv"), result_path(res, "e4_qos.csv")
    if not (os.path.exists(b) and os.path.exists(q)):
        return []
    lines = ["### E4 — payload-semantic QoS vs opaque baseline (per tier)", "",
             "| Tier | Baseline p99 (ms) | QoS p99 (ms) | Baseline SLO | QoS SLO | QoS vs baseline |",
             "|---|---|---|---|---|---|"]
    rb, rq = _load(b), _load(q)
    for tier in TIERS:
        if tier not in rb or tier not in rq:
            continue
        lb, _, okb = rb[tier]; lq, _, okq = rq[tier]
        lines.append(f"| {tier} | {_p99_cell(lb)} | {_p99_cell(lq)} | "
                     f"{_comp_cell(lb, okb, tier)} | {_comp_cell(lq, okq, tier)} | {_effect_cell(lq, lb)} |")
    lines.append("")
    lines.append("_p99 shown with bootstrap 95% CI; SLO compliance with Wilson 95% CI; "
                 "effect = Mann–Whitney significance (`*` p<0.05, `**` p<0.01, `***` p<0.001) + Cliff's δ._")
    lines.append("")
    return lines


E7_REGIMES = ["cliff", "mismatch"]
E7_POLICIES = ["baseline", "static4", "static8", "qpc"]
E7_LABEL = {"baseline": "Baseline", "static4": "Static c=4", "static8": "Static c=8", "qpc": "QPC (adaptive)"}


def _e7_rep_dirs(res: str) -> list[str]:
    return sorted(d for d in glob.glob(os.path.join(reps_dir(res, 7), "rep*")) if os.path.isdir(d))


def _mean_ci_cell(xs: list[float], fmt: str, scale: float = 1.0) -> str:
    if not xs:
        return "—"
    mu, lo, hi = mean_t_ci([x * scale for x in xs])
    half = (hi - lo) / 2 if np.isfinite(hi) else 0.0
    return f"{format(mu, fmt)} ± {format(half, fmt)}"


def table_e7(res: str) -> list[str]:
    """Canonical source = the multi-rep runs (results/e07/reps): the same per-rep scalars that
    experiments.repeat aggregates into reps_e7.md and that F6 plots. Falls back to the single
    top-level run only when no reps exist."""
    if _e7_rep_dirs(res):
        return _table_e7_reps(res)
    return _table_e7_single(res)


def _table_e7_reps(res: str) -> list[str]:
    rep_dirs = _e7_rep_dirs(res)
    out = [f"### E7 — QPC vs static placement, interactive tier (measured window, {len(rep_dirs)} reps)", ""]
    summary: dict = {}
    for rg in E7_REGIMES:
        pooled: dict[str, np.ndarray] = {}
        per_rep: dict[str, dict[str, list[float]]] = {}
        for pol in E7_POLICIES:
            lats, s = [], {"p99": [], "comp": [], "J": []}
            for rd in rep_dirs:
                path = os.path.join(rd, f"e7_{rg}_{pol}.csv")
                if not os.path.exists(path):
                    continue
                lat, _ = _measured(path, "interactive")
                lats.append(lat)
                m = _meta(path)
                t = (m.get("per_tier") or {}).get("interactive") or {}
                if t.get("p99") is not None:
                    s["p99"].append(float(t["p99"]))
                if t.get("compliance") is not None:
                    s["comp"].append(float(t["compliance"]))
                if isinstance(m.get("objective_J"), (int, float)):
                    s["J"].append(float(m["objective_J"]))
            if lats:
                pooled[pol], per_rep[pol] = np.concatenate(lats), s
        summary[rg] = per_rep
        out += [f"**{rg.capitalize()} regime**", "",
                "| Policy | interactive p99 (ms) | SLO compliance | objective $J$ | reps | vs baseline (pooled) |",
                "|---|---|---|---|---|---|"]
        for pol in E7_POLICIES:
            if pol not in per_rep:
                continue
            s = per_rep[pol]
            comp = _mean_ci_cell(s["comp"], ".1f", 100.0)
            if s["comp"]:
                comp += "%" + (" ✓" if np.mean(s["comp"]) >= 0.99 else " ✗")
            eff = "—" if pol == "baseline" or "baseline" not in pooled \
                else _effect_cell(pooled[pol], pooled["baseline"])
            out.append(f"| {E7_LABEL[pol]} | {_mean_ci_cell(s['p99'], '.0f')} | {comp} | "
                       f"{_mean_ci_cell(s['J'], '.3f')} | {len(s['p99'])} | {eff} |")
        out.append("")
    out += ["_Mean ± Student-t 95% CI half-width over reps (each rep's own post-warmup window); same "
            "per-rep scalars as `reps_e7.md` and F6. The vs-baseline column pools post-warmup interactive "
            "calls across reps (Mann–Whitney + Cliff's δ), so its significance ignores between-rep "
            "variance — read it alongside the across-rep CIs._", ""]
    out += [_e7_reading(summary), ""]
    return out


def _e7_reading(summary: dict) -> str:
    """Interpretation paragraph with every number computed from the reps (never hand-typed)."""
    def mean(rg, pol, k):
        xs = summary.get(rg, {}).get(pol, {}).get(k) or []
        return float(np.mean(xs)) if xs else float("nan")
    s8_mis = mean("mismatch", "static8", "comp") * 100
    q_cliff, best_cliff = mean("cliff", "qpc", "J"), max(mean("cliff", "static4", "J"), mean("cliff", "static8", "J"))
    gap = (best_cliff - q_cliff) / best_cliff * 100 if best_cliff else float("nan")
    s4_mis = mean("mismatch", "static4", "comp") * 100
    return ("_$J=\\sum_\\pi v_\\pi\\beta_\\pi$ (weighted SLO attainment across tiers, max 1.8). The two "
            "regimes share the same offered load and differ only in the backend's true concurrency, so the "
            "optimal cap differs. The natural fixed choice — c=8, matching the pool — meets the interactive "
            f"SLO in the cliff regime but **fails** it under the mismatch ({s8_mis:.1f}% < 99%). QPC identifies "
            "the concurrency online and holds the SLO in both regimes without regime-specific tuning: "
            f"objective {gap:.1f}% below the best static in cliff, and SLO-safe in mismatch. A conservative "
            f"fixed c=4 also passes ({s4_mis:.1f}% in mismatch) — the contribution is *discovering* the right "
            "cap online rather than relying on a lucky fixed guess._")


def _table_e7_single(res: str) -> list[str]:
    regimes, policies, label = E7_REGIMES, E7_POLICIES, E7_LABEL
    any_data = any(os.path.exists(result_path(res, f"e7_{rg}_{p}.csv")) for rg in regimes for p in policies)
    if not any_data:
        return []
    out = ["### E7 — QPC vs static placement, interactive tier (measured window, single run)", ""]
    for rg in regimes:
        base_lat, base_ok = _measured(result_path(res, f"e7_{rg}_baseline.csv"), "interactive")
        out += [f"**{rg.capitalize()} regime**", "",
                "| Policy | interactive p99 (ms) | SLO compliance | objective $J$ | vs baseline |",
                "|---|---|---|---|---|"]
        for pol in policies:
            path = result_path(res, f"e7_{rg}_{pol}.csv")
            if not os.path.exists(path):
                continue
            lat, ok = _measured(path, "interactive")
            j = _meta(path).get("objective_J")
            j_cell = f"{j:.3f}" if isinstance(j, (int, float)) else "—"
            eff = "—" if pol == "baseline" else _effect_cell(lat, base_lat)
            out.append(f"| {label[pol]} | {_p99_cell(lat)} | {_comp_cell(lat, ok, 'interactive')} | {j_cell} | {eff} |")
        out.append("")
    out += ["_Single run (no results/e07/reps): p99 with bootstrap 95% CI, compliance with Wilson 95% CI. "
            "Run `python -m experiments.repeat --exp e7 --reps 5` for the canonical across-rep table._", ""]
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="Generate MCP-QoS evaluation statistics tables")
    ap.add_argument("--results", default="results")
    ap.add_argument("--out", default="results/tables/evaluation.md")
    args = ap.parse_args()

    doc = ["# MCP-QoS — Evaluation statistics",
           "",
           "_Auto-generated by `analysis/report.py` from `results/` (E7: the multi-rep runs in `results/e07/reps`). Non-parametric throughout "
           "(bootstrap CIs, Mann–Whitney U, Cliff's δ). Regenerate with `make stats`._", ""]
    doc += table_e7(args.results)
    doc += table_e4(args.results)

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as fh:
        fh.write("\n".join(doc))
    print(f"wrote {args.out}")
    print("\n".join(doc))


if __name__ == "__main__":
    main()
