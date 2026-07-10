"""
Publication figure generator for MCP-QoS — turns results/*.csv into paper/figures/*.{pdf,png}.

Every figure is regenerated from saved measurement data (no hand-drawn numbers, no
screenshots), so the paper's evidence is reproducible: `make figures` rebuilds them all.
Percentile error bars are bootstrap 95% CIs (analysis/stats.py); policy comparisons carry
Mann-Whitney significance where shown.

    python -m analysis.figures                       # all figures → paper/figures/
    python -m analysis.figures --only f6_qpc_vs_static
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import re

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from analysis.stats import percentile_ci, mann_whitney, cliffs_delta, stars

# ── House style (single-column paper figures) ───────────────────────────────────

SLO_MS = {"interactive": 150.0, "batch": 500.0, "background": 2000.0}
# Okabe-Ito colourblind-safe palette
C = {
    "baseline": "#D55E00", "static4": "#E69F00", "static8": "#56B4E9",
    "qpc": "#009E73", "qos": "#009E73", "static": "#E69F00",
    "interactive": "#0072B2", "batch": "#009E73", "background": "#999999",
    "slo": "#333333", "grid": "#DDDDDD",
}
POLICY_LABEL = {"baseline": "Baseline (No QoS)", "static4": "Static SFQ (c=4)",
                "static8": "Static SFQ (c=8)", "qpc": "QPC (adaptive)"}


def _style():
    plt.rcParams.update({
        "figure.dpi": 120, "savefig.dpi": 300, "savefig.bbox": "tight",
        "font.family": "serif", "font.size": 9,
        "axes.titlesize": 10, "axes.labelsize": 9, "legend.fontsize": 7.5,
        "xtick.labelsize": 8, "ytick.labelsize": 8,
        "axes.spines.top": False, "axes.spines.right": False,
        "axes.grid": True, "grid.color": C["grid"], "grid.linewidth": 0.6,
        "axes.axisbelow": True, "legend.frameon": False, "lines.linewidth": 1.6,
    })


def _save(fig, out_dir: str, name: str):
    os.makedirs(out_dir, exist_ok=True)
    for ext in ("pdf", "png"):
        fig.savefig(os.path.join(out_dir, f"{name}.{ext}"))
    plt.close(fig)
    print(f"  wrote {name}.pdf / .png")


# ── Data loaders ────────────────────────────────────────────────────────────────

def _requests(path: str):
    """Return dict tier -> {'lat': np.array, 't': np.array, 'ok': np.array(bool)}."""
    out: dict[str, dict[str, list]] = {}
    with open(path) as fh:
        for r in csv.DictReader(fh):
            t = r["tier"]
            d = out.setdefault(t, {"lat": [], "t": [], "ok": []})
            d["lat"].append(float(r["latency_ms"]))
            d["t"].append(float(r.get("t_rel_s", "nan") or "nan"))
            d["ok"].append(str(r.get("ok", "True")) in ("True", "true", "1"))
    return {t: {k: np.asarray(v, float if k != "ok" else bool) for k, v in d.items()} for t, d in out.items()}


def _meta(path: str) -> dict:
    p = path.replace(".csv", ".meta.json")
    return json.load(open(p)) if os.path.exists(p) else {}


def _sim(path: str) -> dict:
    cols: dict[str, list] = {}
    with open(path) as fh:
        for r in csv.DictReader(fh):
            for k, v in r.items():
                cols.setdefault(k, []).append(float(v))
    return {k: np.asarray(v, float) for k, v in cols.items()}


def _exists(*paths: str) -> bool:
    return all(os.path.exists(p) for p in paths)


# ── Figures ─────────────────────────────────────────────────────────────────────

def fig_degradation(res: str, out: str):
    """F1 — the latency cliff: p50/p95/p99 vs concurrent agents on a bounded backend."""
    rows = []
    for path in sorted(glob.glob(os.path.join(res, "e1pg_n*.csv"))):
        m = re.search(r"n(\d+)", os.path.basename(path))
        if not m:
            continue
        lat = np.concatenate([d["lat"] for d in _requests(path).values()]) if _requests(path) else np.array([])
        if lat.size:
            rows.append((int(m.group(1)), np.percentile(lat, 50), np.percentile(lat, 95), np.percentile(lat, 99)))
    if len(rows) < 2:
        print("  skip f1_degradation (need e1pg_n*.csv)"); return
    rows.sort()
    ns = [r[0] for r in rows]
    fig, ax = plt.subplots(figsize=(3.4, 2.5))
    for i, (lab, col) in enumerate([("p50", C["interactive"]), ("p95", C["static4"]), ("p99", C["baseline"])], start=1):
        ax.plot(ns, [r[i] for r in rows], marker="o", ms=4, color=col, label=lab)
    ax.axhline(SLO_MS["interactive"], ls="--", lw=1, color=C["slo"], label="interactive SLO (150 ms)")
    ax.set_xscale("log", base=2); ax.set_yscale("log")
    ax.set_xlabel("concurrent agents $N$"); ax.set_ylabel("tool-call latency (ms)")
    ax.set_title("Latency cliff on a bounded backend (E1)")
    ax.set_xticks(ns); ax.get_xaxis().set_major_formatter(matplotlib.ticker.ScalarFormatter())
    ax.legend(loc="upper left")
    _save(fig, out, "f1_degradation")


def fig_latency_cdf(res: str, out: str):
    """F2 — interactive-tier latency CDF, baseline vs QoS: QoS pulls the tail under SLO."""
    b, q = os.path.join(res, "e4_baseline.csv"), os.path.join(res, "e4_qos.csv")
    if not _exists(b, q):
        print("  skip f2_latency_cdf (need e4_baseline/qos.csv)"); return
    rb, rq = _requests(b), _requests(q)
    if "interactive" not in rb or "interactive" not in rq:
        print("  skip f2_latency_cdf (no interactive tier)"); return
    lb, lq = rb["interactive"]["lat"], rq["interactive"]["lat"]
    fig, ax = plt.subplots(figsize=(3.4, 2.5))
    for lat, lab, col in [(lb, "Baseline (No QoS)", C["baseline"]), (lq, "QoS (WFQ + admission)", C["qos"])]:
        xs = np.sort(lat); ys = np.arange(1, xs.size + 1) / xs.size
        ax.plot(xs, ys, color=col, label=lab)
    ax.axvline(SLO_MS["interactive"], ls="--", lw=1, color=C["slo"])
    ax.text(SLO_MS["interactive"] * 1.05, 0.08, "SLO\n150 ms", fontsize=6.5, color=C["slo"])
    ax.set_xscale("log")
    ax.set_xlabel("interactive latency (ms)"); ax.set_ylabel("CDF")
    ax.set_ylim(0, 1.01)
    _, p = mann_whitney(lb, lq); d = cliffs_delta(lb, lq)
    ax.set_title(f"Interactive latency CDF (E4)\nMann–Whitney {stars(p)}, Cliff's $\\delta$={d:.2f}")
    ax.legend(loc="lower right")
    _save(fig, out, "f2_latency_cdf")


def fig_qpc_vs_static(res: str, out: str):
    """F6 (headline) — interactive p99 per policy across two backend regimes, vs the SLO.

    Uses the measured (post-warmup) window from each run's meta, exactly like the G4 gate —
    otherwise the adaptive controller's initial capacity-probing transient inflates its p99.
    """
    regimes = ["cliff", "mismatch"]
    policies = ["baseline", "static4", "static8", "qpc"]
    have = {rg: {} for rg in regimes}
    for rg in regimes:
        for pol in policies:
            path = os.path.join(res, f"e7_{rg}_{pol}.csv")
            if not os.path.exists(path):
                continue
            r = _requests(path).get("interactive")
            if r is None:
                continue
            warmup = _meta(path).get("warmup_s", 0.0)
            t, lat = r["t"], r["lat"]
            mask = np.isfinite(t) & (t >= warmup) if np.isfinite(t).any() else np.ones(lat.shape, bool)
            have[rg][pol] = lat[mask]
    if not any(have[rg] for rg in regimes):
        print("  skip f6_qpc_vs_static (need e7_*.csv)"); return

    fig, ax = plt.subplots(figsize=(4.6, 2.7))
    width = 0.19
    x = np.arange(len(regimes))
    for i, pol in enumerate(policies):
        vals, los, his = [], [], []
        for rg in regimes:
            lat = have[rg].get(pol)
            if lat is None or lat.size == 0:
                vals.append(0); los.append(0); his.append(0); continue
            p99, lo, hi = percentile_ci(lat, 99)
            vals.append(p99); los.append(p99 - lo); his.append(hi - p99)
        ax.bar(x + (i - 1.5) * width, vals, width, yerr=[los, his], capsize=2,
               color=C[pol], label=POLICY_LABEL[pol], error_kw={"lw": 0.8})
    ax.axhline(SLO_MS["interactive"], ls="--", lw=1.2, color=C["slo"])
    ax.text(len(regimes) - 0.5, SLO_MS["interactive"] * 1.03, "SLO 150 ms", fontsize=7, color=C["slo"], ha="right")
    ax.set_xticks(x); ax.set_xticklabels(["Cliff regime\n(pool=8)", "Mismatch regime\n(pool=1)"])
    ax.set_ylabel("interactive p99 latency (ms)")
    ax.set_title("QPC vs static placement — interactive SLO protection (E7 / G4)")
    ax.legend(ncol=2, loc="upper left")
    _save(fig, out, "f6_qpc_vs_static")


def fig_shift_timeline(res: str, out: str):
    """F7 — interactive p99 over time under a mid-run capacity shift: QPC re-adapts, static doesn't."""
    sp, qp = os.path.join(res, "e9_static.csv"), os.path.join(res, "e9_qpc.csv")
    if not _exists(sp, qp):
        print("  skip f7_shift_timeline (need e9_static/qpc.csv)"); return
    fig, ax = plt.subplots(figsize=(4.6, 2.7))
    binw = 3.0
    for path, lab, col in [(sp, "Static (frozen optimum)", C["static"]), (qp, "QPC (adaptive)", C["qpc"])]:
        r = _requests(path).get("interactive")
        if r is None:
            continue
        t, lat = r["t"], r["lat"]
        edges = np.arange(0, np.nanmax(t) + binw, binw)
        centres, p99s = [], []
        for lo in edges:
            m = (t >= lo) & (t < lo + binw)
            if m.sum() >= 5:
                centres.append(lo + binw / 2); p99s.append(np.percentile(lat[m], 99))
        ax.plot(centres, p99s, marker="o", ms=3, color=col, label=lab)
    shift = _meta(qp).get("shift_at_s")
    if shift:
        ax.axvline(shift, ls=":", lw=1.2, color=C["baseline"])
        ax.text(shift + 0.5, ax.get_ylim()[1] * 0.9, "capacity\nshift", fontsize=7, color=C["baseline"])
    ax.axhline(SLO_MS["interactive"], ls="--", lw=1, color=C["slo"])
    ax.text(0.5, SLO_MS["interactive"] * 1.05, "SLO 150 ms", fontsize=7, color=C["slo"])
    ax.set_xlabel("time (s)"); ax.set_ylabel("interactive p99 (ms)")
    ax.set_title("Adaptation under capacity shift (E9 / G6)")
    ax.legend(loc="upper left")
    _save(fig, out, "f7_shift_timeline")


def fig_sim_scale(res: str, out: str):
    """F8/F9 — simulator scale sweep: p99 and SLO compliance vs load, baseline vs QoS."""
    b, q = os.path.join(res, "sim_scale_base.csv"), os.path.join(res, "sim_scale_qos.csv")
    if not _exists(b, q):
        print("  skip f8_sim_scale (need sim_scale_*.csv)"); return
    sb, sq = _sim(b), _sim(q)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(6.4, 2.6))
    for s, lab, col in [(sb, "Baseline", C["baseline"]), (sq, "QoS", C["qos"])]:
        ax1.plot(s["agents"], s["int_p99"], marker="o", ms=3, color=col, label=lab)
        ax2.plot(s["agents"], np.asarray(s["int_compliance"]) * 100, marker="o", ms=3, color=col, label=lab)
    ax1.axhline(SLO_MS["interactive"], ls="--", lw=1, color=C["slo"])
    ax1.set_xlabel("agents"); ax1.set_ylabel("interactive p99 (ms)"); ax1.set_title("Latency vs load")
    ax1.set_yscale("log"); ax1.legend()
    ax2.axhline(99, ls="--", lw=1, color=C["slo"])
    ax2.set_xlabel("agents"); ax2.set_ylabel("interactive SLO compliance (%)"); ax2.set_title("SLO attainment vs load")
    ax2.set_ylim(0, 103); ax2.legend()
    fig.suptitle("Digital-twin scale sweep (E8 / simulator)", y=1.02)
    _save(fig, out, "f8_sim_scale")


def fig_utilization(res: str, out: str):
    """Backend utilisation vs load — shows the saturation point that drives the cliff."""
    b, q = os.path.join(res, "sim_scale_base.csv"), os.path.join(res, "sim_scale_qos.csv")
    if not _exists(b, q):
        print("  skip f9_utilization (need sim_scale_*.csv)"); return
    sb, sq = _sim(b), _sim(q)
    fig, ax = plt.subplots(figsize=(3.4, 2.5))
    for s, lab, col in [(sb, "Baseline", C["baseline"]), (sq, "QoS", C["qos"])]:
        if "pg_util" in s:
            ax.plot(s["agents"], np.clip(s["pg_util"], 0, 1) * 100, marker="o", ms=3, color=col, label=lab)
    ax.axhline(100, ls="--", lw=1, color=C["slo"])
    ax.set_xlabel("agents"); ax.set_ylabel("PostgreSQL pool utilisation (%)")
    ax.set_title("Backend saturation vs load")
    ax.set_ylim(0, 108); ax.legend(loc="lower right")
    _save(fig, out, "f9_utilization")


def fig_real_mcp(res: str, out: str):
    """F10 (E11) — MCP-QoS in front of REAL off-the-shelf MCP servers (filesystem + postgres):
    interactive p99 per policy vs the SLO. External-validity result — the mechanism holds on
    real MCP infrastructure, and QPC restores the SLO without hand-tuning."""
    policies = ["baseline", "qos", "qpc"]
    label = {"baseline": "Baseline\n(No QoS)", "qos": "QoS\n(WFQ+admit)", "qpc": "QPC\n(adaptive)"}
    col = {"baseline": C["baseline"], "qos": C["qpc"], "qpc": C["batch"]}
    have = {}
    for pol in policies:
        path = os.path.join(res, f"e11_{pol}.csv")
        if not os.path.exists(path):
            continue
        r = _requests(path).get("interactive")
        if r is None:
            continue
        warmup = _meta(path).get("warmup_s", 0.0)
        t, lat = r["t"], r["lat"]
        mask = np.isfinite(t) & (t >= warmup) if np.isfinite(t).any() else np.ones(lat.shape, bool)
        have[pol] = lat[mask]
    xs = [p for p in policies if p in have and have[p].size]
    if not xs:
        print("  skip f10_real_mcp (need e11_*.csv)"); return
    fig, ax = plt.subplots(figsize=(3.6, 2.7))
    for i, pol in enumerate(xs):
        p99, lo, hi = percentile_ci(have[pol], 99)
        comp = float(np.mean(have[pol] <= SLO_MS["interactive"]) * 100)
        ax.bar(i, p99, 0.62, yerr=[[max(0, p99 - lo)], [max(0, hi - p99)]], capsize=3,
               color=col[pol], error_kw={"lw": 0.8})
        ax.text(i, p99 + hi - p99 + 12, f"{comp:.0f}%", ha="center", fontsize=7, color=C["slo"])
    ax.axhline(SLO_MS["interactive"], ls="--", lw=1.2, color=C["slo"])
    ax.text(len(xs) - 0.5, SLO_MS["interactive"] * 1.06, "SLO 150 ms", fontsize=7, color=C["slo"], ha="right")
    ax.set_xticks(range(len(xs)))
    ax.set_xticklabels([label[p] for p in xs], fontsize=7.5)
    ax.set_ylabel("interactive p99 latency (ms)")
    ax.set_title("Real MCP servers — interactive SLO protection (E11)\n(% = SLO compliance)")
    _save(fig, out, "f10_real_mcp")


def fig_blind_id(res: str, out: str):
    """F11 — blind capacity identification on the REAL postgres MCP server (E12).

    An independent fine-grained admission-cap sweep gives the throughput knee X(cap) = the
    real backend concurrency; the QPC probe's blind capacity_est (budget=32, pool never
    configured) is marked on the same axis. Skips if the E12 run hasn't been done."""
    meta_p = os.path.join(res, "e12_blind_id.meta.json")
    csv_p = os.path.join(res, "e12_knee.csv")
    if not (os.path.exists(meta_p) and os.path.exists(csv_p)):
        print("  skip f11_blind_id (no E12 data — run `make e12`)")
        return
    meta = json.load(open(meta_p))
    caps, xs = [], []
    with open(csv_p) as fh:
        next(fh, None)
        for ln in fh:
            if "," in ln:
                a, b = ln.split(","); caps.append(int(a)); xs.append(float(b))
    gt = meta.get("ground_truth_c")
    # Headline number = the probe's actuated *settled cap* (smallest lossless cap it enforces),
    # not estimator.capacity_est (a noisy diagnostic). Fall back to legacy keys for old meta.
    blind = (meta.get("blind_identified_cap")
             or meta.get("blind_settled_cap")
             or meta.get("blind_capacity_est"))

    fig, ax = plt.subplots(figsize=(4.8, 3.0))
    ax.plot(caps, xs, "-o", color=C["qpc"], ms=4, label="measured throughput X(cap)")
    if gt:
        ax.axvline(gt, ls="--", color=C["slo"], lw=1.2)
        ax.text(gt + 0.15, min(xs) + 0.04 * (max(xs) - min(xs)),
                f"real pool c={gt}\n(node-pg default, unconfigured)", color=C["slo"], fontsize=7)
    if blind and blind in caps:
        bx = xs[caps.index(blind)]
        ax.plot([blind], [bx], "D", color=C["baseline"], ms=9, zorder=5,
                label=f"blind probe identified c={blind}")
    ax.set_xlabel("postgres admission cap")
    ax.set_ylabel("backend throughput (rps)")
    ax.set_title("Blind capacity identification — real postgres MCP server (E12)\n"
                 "controller told only budget=32; discovers the knee from telemetry")
    # Legend upper-left: the curve rises left→right so that corner is empty, and it keeps the
    # legend clear of the "real pool c" annotation that sits low near the ground-truth line.
    ax.legend(loc="upper left", framealpha=0.9)
    _save(fig, out, "f11_blind_id")


ALL = {
    "f1_degradation": fig_degradation,
    "f2_latency_cdf": fig_latency_cdf,
    "f6_qpc_vs_static": fig_qpc_vs_static,
    "f7_shift_timeline": fig_shift_timeline,
    "f8_sim_scale": fig_sim_scale,
    "f9_utilization": fig_utilization,
    "f10_real_mcp": fig_real_mcp,
    "f11_blind_id": fig_blind_id,
}


def main() -> None:
    ap = argparse.ArgumentParser(description="Generate MCP-QoS publication figures")
    ap.add_argument("--results", default="results")
    ap.add_argument("--out", default="paper/figures")
    ap.add_argument("--only", default=None, help="generate a single figure by name")
    args = ap.parse_args()

    _style()
    figs = {args.only: ALL[args.only]} if args.only else ALL
    print(f"Generating {len(figs)} figure(s) → {args.out}/")
    for name, fn in figs.items():
        fn(args.results, args.out)
    print("done.")


if __name__ == "__main__":
    main()
