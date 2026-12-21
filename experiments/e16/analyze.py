"""
E16 analysis (docs/21 §6-§9, §15): raw run files -> per-run metrics -> pre-registered comparisons.

    python -m experiments.e16.analyze runs   --root results/e16 --out results/e16/metrics.json
    python -m experiments.e16.analyze report --root results/e16 --out results/e16/report.md

Everything is computed from the raw files written by ``experiments.e16.run`` (``rows.csv``, ``state.jsonl``,
``probe_events.jsonl``, ``meta.json``) and is deterministic: re-running on the same files gives the same
report byte for byte (the permutation test uses a fixed seed). The per-run functions are pure so they can be
tested against synthetic records with known answers (``tests/test_e16_analyze.py``).

Windows: *steady state* is ``t >= entry["steady_from_s"]``; *full run* is ``0 <= t <= duration`` and is never
mixed with the steady-state window. ``t`` is seconds since the first request (``meta["t_load_start"]``).
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
from pathlib import Path

import numpy as np
from scipy import stats

SLO_MS = 300.0
TARGET = 0.99
RECOVERY_WINDOW_S = 10.0
CAPS_ALL = [3, 5, 6, 7, 10, 13]
CAPS_MAIN = [3, 5, 6, 7, 10]                  # the five-capacity stratum (C = 13 reported separately)
N_PERM = 10_000
PERM_SEED = 16

# decision thresholds, docs/21 §7
H1_VS_V0, H1_VS_V1 = 0.30, 0.15
H1_SLOT_BOUND, H1_THROUGHPUT = 1.0, 0.95
H3_MARGIN = 0.10
H2_REDUCTION, H2_COST = 0.50, 0.10


# ── per-run metrics (pure) ───────────────────────────────────────────────────────────────

def _window(rows, lo, hi):
    return [r for r in rows if lo <= r["t"] < hi]


def _compliance(rows) -> float | None:
    if not rows:
        return None
    return sum(1 for r in rows if r["ok"] and r["lat"] <= SLO_MS) / len(rows)


def _p99(rows) -> float | None:
    lat = [r["lat"] for r in rows if r["ok"]]
    return float(np.percentile(lat, 99)) if lat else None


def _rate(rows, lo, hi) -> float:
    n = sum(1 for r in rows if r["ok"] and lo <= r["t"] < hi)
    return n / (hi - lo) if hi > lo else 0.0


def _cap_series(state, t0):
    return [(s["t"] - t0, s["gate"]["capacity"]) for s in state if s.get("gate")]


def _convergence(series, final, tol=1):
    """First sample time after which the cap stays within ``tol`` of its final value."""
    for i, (t, _c) in enumerate(series):
        if all(abs(c - final) <= tol for _t, c in series[i:]):
            return t
    return None


def _reversals(series, after):
    caps = [c for t, c in series if t >= after]
    d = [b - a for a, b in zip(caps, caps[1:]) if b != a]
    return sum(1 for x, y in zip(d, d[1:]) if (x > 0) != (y > 0))


def lane_reserved(cap: int, fraction: float) -> int:
    """Slots reserved for the interactive tier inside a total cap (mirrors dataplane.scheduler)."""
    if fraction <= 0 or cap < 2:
        return 0
    return min(max(1, int(fraction * cap)), cap - 1)


def compute_metrics(meta: dict, rows: list[dict], state: list[dict], events: list[dict],
                    trace: list[dict] | None = None) -> dict:
    """All §6 metrics for one run. ``rows`` have keys tier, t (rel s), lat (ms), ok (bool).

    ``trace`` (the proxy's per-request trace, optional) adds the resource-accounting fields used for the
    lane comparison: time-averaged in-flight concurrency per tier (Little's law, full run) and the slots
    each tier is *entitled* to use under the cap trajectory.
    """
    e = meta["entry"]
    t0 = meta["t_load_start"]
    dur, steady = e["duration_s"], e["steady_from_s"]
    c_end = e["C1"] if e["C1"] is not None else e["C0"]
    series = _cap_series(state, t0)
    out: dict = {"run_id": e["run_id"], "stage": e["stage"], "variant": e["variant"], "C0": e["C0"],
                 "C1": e["C1"], "rep": e["rep"], "C_end": c_end, "n_rows": len(rows)}
    if not series:
        out["malformed"] = "no gate samples"
        return out
    final = series[-1][1]
    conv = _convergence(series, final)
    out.update(final_cap=final, abs_err=abs(final - c_end), signed_err=final - c_end,
               overshoot=final > c_end, undershoot=final < c_end, convergence_s=conv,
               reversals=_reversals(series, conv or 0.0))

    inter = [r for r in rows if r["tier"] == "interactive"]
    out["compliance_steady"] = _compliance(_window(inter, steady, dur + 1))
    out["compliance_full"] = _compliance(_window(inter, 0.0, dur + 1))
    out["p99_steady_ms"] = _p99(_window(inter, steady, dur + 1))
    out["p99_full_ms"] = _p99(_window(inter, 0.0, dur + 1))
    idw = _window(inter, 0.0, conv) if conv else []
    comp = _compliance(idw)
    out["id_window_calls"] = len(idw)
    out["id_viol_frac"] = None if comp is None else 1.0 - comp

    nonint = [r for r in rows if r["tier"] != "interactive"]
    out["tput_total_steady"] = _rate(rows, steady, dur)
    out["tput_total_full"] = _rate(rows, 0.0, dur)
    out["tput_inter_steady"] = _rate(inter, steady, dur)
    out["tput_nonint_steady"] = _rate(nonint, steady, dur)
    out["tput_batch_steady"] = _rate([r for r in rows if r["tier"] == "batch"], steady, dur)
    out["tput_background_steady"] = _rate([r for r in rows if r["tier"] == "background"], steady, dur)
    x_final = out["tput_total_steady"]
    x_probe = _rate(rows, 0.0, conv) if conv else None
    out["tput_lost_probing"] = (1.0 - x_probe / x_final) if (x_probe is not None and x_final) else None

    below = [t for t, c in series if c < final]
    out["probing_seconds"] = float(len(below))
    out["probing_requests"] = sum(1 for r in rows if any(abs(r["t"] - t) < 0.5 for t in below)) if below else 0

    lane = float(e.get("lane_fraction") or 0.0)
    ss = [(t, c) for t, c in series if t >= steady]
    if ss:
        out["entitled_interactive"] = statistics.fmean(c for _t, c in ss)
        out["entitled_nonint"] = statistics.fmean(c - lane_reserved(c, lane) for _t, c in ss)
    if trace:
        busy: dict[str, float] = {}
        for r in trace:
            busy[r.get("tier", "?")] = busy.get(r.get("tier", "?"), 0.0) + float(r.get("exec_ms", 0.0))
        for tier, ms in busy.items():
            out[f"inflight_{tier}_full"] = ms / 1000.0 / dur
        out["inflight_total_full"] = sum(busy.values()) / 1000.0 / dur

    settles = [x for x in events if x.get("event") == "settle"]
    out["fallback_used"] = any(x.get("fallback") for x in settles)
    out["n_settles"] = len(settles)

    shift = meta.get("shift")
    if e["C1"] is not None:
        if not shift:
            out["shift_missing"] = True
        else:
            ts = shift["t_wall"] - t0
            detected = [x["t"] - t0 for x in events
                        if x.get("event") == "shift_detected" and x["t"] - t0 >= ts]
            out["detection_delay_s"] = (min(detected) - ts) if detected else None
            out["recovery_s"] = _recovery(series, inter, ts, e["C1"], dur)
    return out


def _recovery(series, inter, ts, c1, dur):
    after = [(t, c) for t, c in series if t >= ts]
    for i, (t, _c) in enumerate(after):
        if not all(abs(c - c1) <= 1 for _t, c in after[i:]):
            continue
        comp = _compliance(_window(inter, t, min(t + RECOVERY_WINDOW_S, dur + 1)))
        if comp is not None and comp >= TARGET:
            return t - ts
    return None


# ── loading and exclusions ───────────────────────────────────────────────────────────────

def _read_jsonl(p: Path) -> list[dict]:
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]


def load_attempt(path: Path) -> tuple[dict, list[dict], list[dict], list[dict], list[dict]]:
    meta = json.loads((path / "meta.json").read_text())
    t0 = meta.get("t_load_start", 0.0)
    rows = []
    with open(path / "rows.csv") as fh:
        for r in csv.DictReader(fh):
            rows.append({"tier": r["tier"], "t": float(r["t_abs"]) - t0, "lat": float(r["latency_ms"]),
                         "ok": r["ok"] == "1"})
    trace = _read_jsonl(path / "trace.jsonl")
    summary = path / "trace_summary.json"
    if not trace and summary.exists():          # the full proxy trace is not versioned; its summary is
        trace = [{"tier": t, "exec_ms": ms}
                 for t, ms in json.loads(summary.read_text()).get("exec_ms_by_tier", {}).items()]
    return (meta, rows, _read_jsonl(path / "state.jsonl"), _read_jsonl(path / "probe_events.jsonl"), trace)


def collect(root: Path, saturation: dict[int, bool] | None = None) -> tuple[list[dict], list[dict]]:
    """Metrics for every complete run, and an exclusion record for every other run directory."""
    metrics, excluded = [], []
    runs = root / "runs"
    for d in sorted(p for p in runs.iterdir() if p.is_dir()) if runs.exists() else []:
        marker = d / "COMPLETE"
        if not marker.exists():
            excluded.append({"run_id": d.name, "reason": "no COMPLETE marker (run did not finish)"})
            continue
        attempt = d / marker.read_text().strip()
        try:
            meta, rows, state, events, trace = load_attempt(attempt)
        except (OSError, KeyError, ValueError, TypeError, json.JSONDecodeError) as exc:
            excluded.append({"run_id": d.name, "reason": f"malformed record: {type(exc).__name__}"})
            continue
        if meta.get("status") != "ok":
            excluded.append({"run_id": d.name, "reason": f"status {meta.get('status')}"})
            continue
        c = meta["entry"]["C0"]
        if saturation is not None and saturation.get(c) is False:
            excluded.append({"run_id": d.name, "reason": f"saturation check failed at C={c}"})
            continue
        m = compute_metrics(meta, rows, state, events, trace)
        if "malformed" in m:
            excluded.append({"run_id": d.name, "reason": m["malformed"]})
            continue
        m["attempt"] = marker.read_text().strip()
        metrics.append(m)
    return metrics, excluded


# ── statistics ───────────────────────────────────────────────────────────────────────────

def t_ci(values: list[float], level: float = 0.95) -> dict:
    v = [x for x in values if x is not None and not math.isnan(x)]
    n = len(v)
    if n == 0:
        return {"n": 0, "mean": None, "lo": None, "hi": None}
    m = statistics.fmean(v)
    if n == 1:
        return {"n": 1, "mean": m, "lo": None, "hi": None}
    se = statistics.stdev(v) / math.sqrt(n)
    h = float(stats.t.ppf(0.5 + level / 2, n - 1)) * se
    return {"n": n, "mean": m, "lo": m - h, "hi": m + h}


def t_p(d: list[float]) -> float | None:
    """Two-sided one-sample t-test p-value for a paired difference; None if undefined."""
    v = [x for x in d if x is not None]
    if len(v) < 2:
        return None
    if statistics.pstdev(v) == 0:
        return 0.0 if v[0] != 0 else 1.0          # zero-variance differences: exact, not nan
    return float(stats.ttest_1samp(v, 0.0).pvalue)


def perm_p(d: list[float]) -> float | None:
    """Two-sided sign-flip permutation test for a paired mean difference (fixed seed)."""
    d = np.asarray([x for x in d if x is not None], float)
    n = len(d)
    if n < 2:
        return None
    obs = abs(d.mean())
    if n <= 14:
        signs = np.array([[1 if (k >> i) & 1 else -1 for i in range(n)] for k in range(2 ** n)])
    else:
        signs = np.random.default_rng(PERM_SEED).choice([-1, 1], size=(N_PERM, n))
    return float(((np.abs((signs * d).mean(axis=1)) >= obs - 1e-12).mean()))


def holm(pvals: dict[str, float | None], alpha: float = 0.05) -> dict[str, dict]:
    items = sorted(((k, v) for k, v in pvals.items() if v is not None), key=lambda kv: kv[1])
    out, m, still = {}, len(items), True
    for i, (k, p) in enumerate(items):
        thr = alpha / (m - i)
        still = still and p <= thr
        out[k] = {"p": p, "threshold": thr, "significant": still}
    for k, v in pvals.items():
        out.setdefault(k, {"p": v, "threshold": None, "significant": False})
    return out


def _index(metrics, stage):
    idx: dict[tuple, dict] = {}
    for m in metrics:
        if m["stage"] == stage and m["C1"] is None:
            idx[(m["variant"], m["C0"], m["rep"])] = m
    return idx


def replicate_diffs(idx, a, b, metric, caps) -> tuple[list[float], list[int]]:
    """Per-replicate mean over ``caps`` of (a - b); replicates missing any cell are dropped."""
    reps = sorted({k[2] for k in idx})
    d, used = [], []
    for r in reps:
        per = []
        for c in caps:
            ma, mb = idx.get((a, c, r)), idx.get((b, c, r))
            if ma is None or mb is None or ma.get(metric) is None or mb.get(metric) is None:
                per = None
                break
            per.append(ma[metric] - mb[metric])
        if per:
            d.append(statistics.fmean(per))
            used.append(r)
    return d, used


def _mean_metric(idx, v, metric, caps):
    vals = [m[metric] for (vv, c, _r), m in idx.items() if vv == v and c in caps and m.get(metric) is not None]
    return statistics.fmean(vals) if vals else None


def h1_report(metrics) -> dict:
    idx = _index(metrics, "s1")
    out: dict = {"strata": {}}
    for name, caps in (("all_six", CAPS_ALL), ("excl_13", CAPS_MAIN), ("c13_only", [13])):
        row = {}
        for other in ("V0", "V1"):
            d, used = replicate_diffs(idx, other, "V2D", "abs_err", caps)
            e_other = _mean_metric(idx, other, "abs_err", caps)
            e_v2 = _mean_metric(idx, "V2D", "abs_err", caps)
            row[f"vs_{other}"] = {
                "n_replicates": len(d), "mean_abs_err_other": e_other, "mean_abs_err_V2D": e_v2,
                "relative_reduction": (1 - e_v2 / e_other) if (e_other and e_v2 is not None) else None,
                "diff_ci": t_ci(d), "p_perm": perm_p(d),
                "p_t": t_p(d)}
        out["strata"][name] = row
    s = out["strata"]["excl_13"]
    per_cap = {c: (_mean_metric(idx, "V2D", "abs_err", [c]), _mean_metric(idx, "V0", "abs_err", [c]))
               for c in CAPS_ALL}
    ratios = {}
    for c in CAPS_MAIN:
        a, b = _mean_metric(idx, "V2D", "tput_total_steady", [c]), _mean_metric(idx, "B1", "tput_total_steady", [c])
        ratios[c] = (a / b) if (a is not None and b) else None
    c1 = _crit(s["vs_V0"], H1_VS_V0)
    c2 = _crit(s["vs_V1"], H1_VS_V1)
    c3 = all(v2 is not None and v0 is not None and v2 <= v0 + H1_SLOT_BOUND for v2, v0 in per_cap.values())
    c4 = all(r is not None and r >= H1_THROUGHPUT for r in ratios.values())
    rel_v1 = s["vs_V1"]["mean_abs_err_other"], s["vs_V1"]["mean_abs_err_V2D"]
    within = (rel_v1[0] is not None and rel_v1[1] is not None and rel_v1[0] > 0
              and (rel_v1[0] - rel_v1[1]) / rel_v1[0] <= H3_MARGIN) or (
        rel_v1[0] == 0 and rel_v1[1] == 0)
    out["criteria"] = {"1_vs_V0": c1, "2_vs_V1": c2, "3_no_cap_worse_than_V0_by_1": c3,
                       "4_throughput_within_5pct_of_B1": c4}
    out["per_capacity_abs_err"] = {c: {"V2D": a, "V0": b} for c, (a, b) in per_cap.items()}
    out["throughput_ratio_V2D_over_B1"] = ratios
    out["H1_supported"] = c1 and c2 and c3 and c4
    out["H3_reject_V2"] = bool(within or not c3 or not c4)
    out["holm_p"] = s["vs_V0"]["p_t"]
    return out


def _crit(row, need) -> bool:
    ci, red = row["diff_ci"], row["relative_reduction"]
    return bool(red is not None and red >= need and ci["lo"] is not None and ci["lo"] > 0)


def h2_report(metrics) -> dict:
    idx = _index(metrics, "s2")
    caps = [6, 10]

    def eff(treated, ref, metric):
        d, used = replicate_diffs(idx, ref, treated, metric, caps)      # reference - treated
        ref_mean, tr_mean = _mean_metric(idx, ref, metric, caps), _mean_metric(idx, treated, metric, caps)
        return {"n_replicates": len(d), "reference": ref_mean, "treated": tr_mean,
                "relative_reduction": (1 - tr_mean / ref_mean) if (ref_mean and tr_mean is not None) else None,
                "diff_ci": t_ci(d), "p_t": t_p(d),
                "p_perm": perm_p(d)}

    out = {"effects": {}}
    pairs = {"ascending_vs_descending_nolane": ("V2A", "V2D"), "lane_vs_nolane_descending": ("V2DL", "V2D"),
             "lane_vs_nolane_ascending": ("V2AL", "V2A")}
    for name, (treated, ref) in pairs.items():
        v = eff(treated, ref, "id_viol_frac")
        cost = eff(treated, ref, "tput_nonint_steady")        # reduction here means a throughput LOSS
        v["batch_background_cost"] = cost["relative_reduction"]
        v["supported"] = bool(v["relative_reduction"] is not None and v["relative_reduction"] >= H2_REDUCTION
                              and v["diff_ci"]["lo"] is not None and v["diff_ci"]["lo"] > 0
                              and (cost["relative_reduction"] is None or cost["relative_reduction"] <= H2_COST))
        out["effects"][name] = v
    out["holm_p"] = min((v["p_t"] for v in out["effects"].values() if v["p_t"] is not None), default=None)
    return out


def cell_table(metrics) -> list[dict]:
    keys = ("abs_err", "signed_err", "convergence_s", "compliance_steady", "compliance_full",
            "p99_steady_ms", "p99_full_ms", "id_viol_frac", "tput_total_steady", "tput_nonint_steady",
            "tput_lost_probing", "reversals")
    cells: dict[tuple, list[dict]] = {}
    for m in metrics:
        cells.setdefault((m["stage"], m["variant"], m["C0"], m["C1"]), []).append(m)
    rows = []
    for (stage, v, c0, c1), ms in sorted(cells.items(), key=lambda kv: tuple(str(x) for x in kv[0])):
        row = {"stage": stage, "variant": v, "C0": c0, "C1": c1, "n": len(ms),
               "overshoot_rate": statistics.fmean(1.0 if m["overshoot"] else 0.0 for m in ms),
               "undershoot_rate": statistics.fmean(1.0 if m["undershoot"] else 0.0 for m in ms),
               "fallback_rate": statistics.fmean(1.0 if m.get("fallback_used") else 0.0 for m in ms)}
        for k in keys:
            row[k] = t_ci([m.get(k) for m in ms])
        if c1 is not None:
            rec = [m.get("recovery_s") for m in ms]
            det = [m.get("detection_delay_s") for m in ms]
            row["recovered_fraction"] = sum(1 for x in rec if x is not None) / len(ms)
            row["recovery_s"] = t_ci(rec)
            row["detected_fraction"] = sum(1 for x in det if x is not None) / len(ms)
            row["detection_delay_s"] = t_ci(det)
        rows.append(row)
    return rows


def build_report(metrics, excluded) -> dict:
    return {"n_runs": len(metrics), "excluded": excluded, "cells": cell_table(metrics),
            "H1": h1_report(metrics), "H2": h2_report(metrics),
            "holm": holm({"H1": h1_report(metrics)["holm_p"], "H2": h2_report(metrics)["holm_p"]})}


def _fmt(x, nd=2):
    return "—" if x is None else f"{x:.{nd}f}"


def render(report: dict) -> str:
    L = ["# E16 report (generated; do not edit)", "",
         f"Runs analysed: {report['n_runs']}; excluded: {len(report['excluded'])}", ""]
    for ex in report["excluded"]:
        L.append(f"- excluded `{ex['run_id']}`: {ex['reason']}")
    L += ["", "## Cells", "", "| stage | variant | C0→C1 | n | abs err (mean [95% CI]) | overshoot | steady compliance | id-window viol. |",
          "|---|---|---|--:|---|--:|--:|--:|"]
    for r in report["cells"]:
        ae, sc, iv = r["abs_err"], r["compliance_steady"], r["id_viol_frac"]
        L.append(f"| {r['stage']} | {r['variant']} | {r['C0']}→{r['C1'] or '—'} | {r['n']} | {_fmt(ae['mean'])} "
                 f"[{_fmt(ae['lo'])}, {_fmt(ae['hi'])}] | {_fmt(r['overshoot_rate'])} | {_fmt(sc['mean'], 3)} | "
                 f"{_fmt(iv['mean'], 3)} |")
    h1 = report["H1"]
    L += ["", "## H1 (identification accuracy)", "", f"Criteria (five-capacity stratum): `{json.dumps(h1['criteria'])}`",
          f"H1 supported: **{h1['H1_supported']}**; H3 (reject V2 as unnecessary complexity): **{h1['H3_reject_V2']}**", ""]
    for name, row in h1["strata"].items():
        for other, v in row.items():
            L.append(f"- {name} {other}: relative reduction {_fmt(v['relative_reduction'])}, "
                     f"diff CI [{_fmt(v['diff_ci']['lo'])}, {_fmt(v['diff_ci']['hi'])}], p_perm {_fmt(v['p_perm'], 4)}")
    L += ["", "## H2 (probing safety, 2×2)", ""]
    for name, v in report["H2"]["effects"].items():
        L.append(f"- {name}: relative reduction {_fmt(v['relative_reduction'])}, batch/background cost "
                 f"{_fmt(v['batch_background_cost'])}, supported: **{v['supported']}**")
    L += ["", "## Holm-corrected primary families", "", "```", json.dumps(report["holm"], indent=1), "```", ""]
    return "\n".join(L)


# ── pilot: the only quantities that may be used to fix n (docs/21b) ──────────────────────

def power_paired(n: int, delta: float, sigma: float, alpha: float = 0.025, n_caps: int = 6) -> float:
    """Power of the replicate-level paired t-test (SD of d_r = sqrt(2) * sigma / sqrt(n_caps))."""
    sd = math.sqrt(2.0) * sigma / math.sqrt(n_caps)
    df = n - 1
    nc = delta / (sd / math.sqrt(n))
    tcrit = float(stats.t.ppf(1 - alpha / 2, df))
    return float(1 - stats.nct.cdf(tcrit, df, nc) + stats.nct.cdf(-tcrit, df, nc))


def choose_n(sigma: float, delta: float = 0.5, candidates=(8, 12, 16), target: float = 0.80) -> dict:
    for n in candidates:
        if power_paired(n, delta, sigma) >= target:
            return {"n": n, "power": power_paired(n, delta, sigma), "underpowered": False}
    n = candidates[-1]
    return {"n": n, "power": power_paired(n, delta, sigma), "underpowered": True}


def pilot_report(metrics, excluded, confidence: float = 0.80) -> dict:
    """Validity counts and a conservative per-run SD of absolute error. Deliberately emits NO
    between-variant means or differences: the pilot may not be used to look at effects."""
    pil = [m for m in metrics if m["stage"] == "pilot"]
    ss = 0.0
    df = 0
    per_variant = {}
    for v in sorted({m["variant"] for m in pil}):
        v_ss, v_df = 0.0, 0
        for c in sorted({m["C0"] for m in pil if m["variant"] == v}):
            xs = [m["abs_err"] for m in pil if m["variant"] == v and m["C0"] == c]
            if len(xs) > 1:
                mu = statistics.fmean(xs)
                v_ss += sum((x - mu) ** 2 for x in xs)
                v_df += len(xs) - 1
        if v_df:
            s2 = v_ss / v_df
            ub = math.sqrt(v_df * s2 / float(stats.chi2.ppf(1 - confidence, v_df)))
            per_variant[v] = {"df": v_df, "sd_pooled": math.sqrt(s2), "sd_upper_bound": ub}
        ss, df = ss + v_ss, df + v_df
    sigma = max((p["sd_upper_bound"] for p in per_variant.values()), default=None)
    out = {"valid_runs": len(pil), "excluded": [e for e in excluded if e["run_id"].startswith("pilot_")],
           "fallback_rate_V2D": (statistics.fmean(1.0 if m.get("fallback_used") else 0.0
                                                  for m in pil if m["variant"] == "V2D")
                                 if any(m["variant"] == "V2D" for m in pil) else None),
           "sigma_per_variant": per_variant, "sigma_used": sigma}
    out["n_rule"] = choose_n(sigma) if sigma is not None else None
    return out


# ── CLI ──────────────────────────────────────────────────────────────────────────────────

def _saturation(root: Path) -> dict[int, bool] | None:
    p = root / "calibration" / "calibration.json"
    if not p.exists():
        return None
    return {int(c): bool(v["saturated"]) for c, v in json.loads(p.read_text()).items()}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("runs", "report", "pilot"):
        p = sub.add_parser(name)
        p.add_argument("--root", default="results/e16")
        p.add_argument("--out", required=True)
    a = ap.parse_args()
    root = Path(a.root)
    metrics, excluded = collect(root, _saturation(root))
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if a.cmd == "runs":
        out.write_text(json.dumps({"metrics": metrics, "excluded": excluded}, indent=1, sort_keys=True))
    elif a.cmd == "pilot":
        out.write_text(json.dumps(pilot_report(metrics, excluded), indent=1, sort_keys=True))
    else:
        out.write_text(render(build_report(metrics, excluded)))
    print(f"wrote {out}: {len(metrics)} runs, {len(excluded)} excluded")


if __name__ == "__main__":
    main()
