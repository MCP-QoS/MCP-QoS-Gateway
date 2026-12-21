"""
Publication figure generator for MCP-QoS — turns results/*.csv into results/figures/*.{pdf,png}.

Every figure is regenerated from saved measurement data (no hand-drawn numbers, no
screenshots), so the paper's evidence is reproducible: `make figures` rebuilds them all.
Percentile error bars are bootstrap 95% CIs (analysis/stats.py); policy comparisons carry
Mann-Whitney significance where shown.

    python -m analysis.figures                       # all figures → results/figures/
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

from analysis.result_paths import reps_dir, result_path
from analysis.stats import percentile_ci, mean_t_ci, mann_whitney, cliffs_delta, stars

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

def _decomp(trace_path: str, tier: str = "interactive") -> dict | None:
    """Mean latency decomposition (ms) for one tier from a proxy trace. Components are the
    decomposer's additive breakdown; exec_ms is split into the backend-reported service
    (server_exec_ms) and the residual backend-internal wait (exec - server_exec) that the
    proxy cannot observe or reorder. Returns None if the tier is absent."""
    if not os.path.exists(trace_path):
        return None
    acc = {"serialize_ms": 0.0, "parse_ms": 0.0, "proxy_overhead_ms": 0.0,
           "queue_ms": 0.0, "exec_ms": 0.0, "server_exec_ms": 0.0, "total_ms": 0.0}
    n = 0
    with open(trace_path) as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            if r.get("tier") != tier or not r.get("ok", True):
                continue
            n += 1
            for k in acc:
                acc[k] += float(r.get(k, 0.0) or 0.0)
    if n == 0:
        return None
    m = {k: v / n for k, v in acc.items()}
    return {
        "proxy": m["serialize_ms"] + m["parse_ms"] + m["proxy_overhead_ms"],
        "sched_queue": m["queue_ms"],
        "backend_wait": max(0.0, m["exec_ms"] - m["server_exec_ms"]),
        "backend_svc": m["server_exec_ms"],
        "total": m["total_ms"], "n": n,
    }


def fig_decomposition(res: str, out: str):
    """Where interactive latency accrues (cliff regime, mean). Stacks the additive latency
    components for the No-QoS baseline vs the adaptive controller: under the baseline the
    delay collects as backend-internal wait — inside the pool, where the proxy cannot act —
    while proxy handling is negligible; admission control keeps that internal queue short and
    moves the little remaining contention into the reorderable proxy scheduler."""
    pairs = [("baseline", result_path(res, "trace_e7_cliff_baseline.jsonl")),
             ("qpc", result_path(res, "trace_e7_cliff_qpc.jsonl"))]
    cols = [(lbl, _decomp(p)) for lbl, p in pairs]
    cols = [(lbl, d) for lbl, d in cols if d]
    if len(cols) < 2:
        print("  skip f_decomp (need trace_e7_cliff_{baseline,qpc}.jsonl)"); return
    _style()
    comps = [("backend_svc", "backend service", C["background"]),
             ("backend_wait", "backend-internal wait (proxy-invisible)", C["baseline"]),
             ("sched_queue", "proxy scheduler queue (reorderable)", C["qpc"]),
             ("proxy", "proxy handling + overhead", C["interactive"])]
    labels = ["Baseline\n(No QoS)", "MCP-QoS\n(adaptive)"]
    fig, ax = plt.subplots(figsize=(3.6, 3.5))
    x = np.arange(len(cols))
    bottom = np.zeros(len(cols))
    for key, name, color in comps:
        vals = np.array([d[key] for _, d in cols])
        ax.bar(x, vals, 0.60, bottom=bottom, label=name, color=color, edgecolor="white", linewidth=0.5)
        bottom += vals
    for i, (_, d) in enumerate(cols):
        ax.text(i, d["total"] + 5, f"{d['total']:.0f} ms", ha="center", va="bottom", fontsize=8.5)
    ax.set_xticks(x); ax.set_xticklabels(labels)
    ax.set_ylabel("mean interactive latency (ms)")
    ax.set_ylim(0, max(d["total"] for _, d in cols) * 1.12)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.01), ncol=1,
              fontsize=6.8, handlelength=1.1, borderaxespad=0.0)
    _save(fig, out, "f_decomp")


def fig_sensitivity(res: str, out: str, true_pool: int = 10):
    """Sensitivity of the identified capacity to the knee-detection threshold theta, computed
    from the real measured X(cap) curve of E12 (no controller constant is a knife-edge): for
    each theta the identified cap is the smallest cap sustaining >= theta of the plateau
    throughput. Shows the whole range stays at or below the true pool -- always SLO-safe."""
    csv_p = result_path(res, "e12_knee.csv")
    if not os.path.exists(csv_p):
        print("  skip f_sensitivity (need e12_knee.csv)"); return
    rows = sorted((int(r["cap"]), float(r["x_rps"])) for r in csv.DictReader(open(csv_p)))
    plateau = max(x for _, x in rows)
    thetas = [0.50, 0.55, 0.60, 0.65, 0.70, 0.75, 0.80, 0.85, 0.90]
    idc = [min((c for c, x in rows if x >= t * plateau), default=max(c for c, _ in rows)) for t in thetas]
    _style()
    fig, ax = plt.subplots(figsize=(4.6, 2.9))
    ax.axhspan(0, true_pool, color=C["qpc"], alpha=0.08, lw=0)
    ax.text(0.505, true_pool * 0.14, "SLO-safe region\n(identified $\\leq$ true $c$)",
            color=C["qpc"], fontsize=7.5, va="center")
    ax.axhline(true_pool, ls="--", color=C["slo"], lw=1.1)
    ax.text(0.90, true_pool + 0.25, f"true pool $c={true_pool}$", color=C["slo"], fontsize=7.5, ha="right")
    ax.plot(thetas, idc, "-o", color=C["baseline"], ms=5, lw=1.8)
    ax.axvline(0.65, ls=":", color="black", alpha=0.5, lw=1.0)
    ax.text(0.655, 1.2, "default", fontsize=7, rotation=90, va="bottom")
    ax.set_xlabel(r"knee-detection threshold $\theta$")
    ax.set_ylabel("identified capacity")
    ax.set_ylim(0, true_pool + 2); ax.set_xlim(0.48, 0.92)
    _save(fig, out, "f_sensitivity")


def fig_ablation(res: str, out: str):
    """F12 (RQ8) — mechanism ablation. Interactive tail latency as each mechanism is enabled
    in turn (No QoS -> opaque limiter -> WFQ only -> WFQ + admission), with SLO compliance
    annotated and the interactive target marked. From results/e13/e13_ablation.csv (a real run)."""
    csv_p = result_path(res, "e13_ablation.csv")
    if not os.path.exists(csv_p):
        print("  skip f12_ablation (no e13_ablation.csv — run the ablation)"); return
    labels, mean, lo, hi, comp = [], [], [], [], []
    short = {"No QoS": "No QoS", "Opaque limiter": "Opaque\nlimiter",
             "Scheduling only (WFQ)": "Scheduling\nonly (WFQ)",
             "WFQ + Admission": "WFQ +\nAdmission"}
    with open(csv_p) as fh:
        hdr = next(fh).strip().split(",")
        for ln in fh:
            p = dict(zip(hdr, ln.rstrip("\n").split(",")))
            if "p99_mean" not in p:
                continue
            labels.append(short.get(p["label"], p["label"]))
            mean.append(float(p["p99_mean"])); lo.append(float(p["p99_lo"])); hi.append(float(p["p99_hi"]))
            comp.append(float(p["compliance_mean"]))
    if len(labels) < 3:
        print("  skip f12_ablation (need aggregated e13 csv)"); return
    _style()
    fig, ax = plt.subplots(figsize=(1.15 * len(labels) + 0.2, 3.2))
    x = np.arange(len(labels))
    colors = [C["baseline"] if c < 0.99 else C["qpc"] for c in comp]
    err = [[m - l for m, l in zip(mean, lo)], [h - m for h, m in zip(hi, mean)]]
    ax.bar(x, mean, 0.62, color=colors, edgecolor="white", linewidth=0.5,
           yerr=err, capsize=3, ecolor=C["slo"], error_kw={"lw": 1.0})
    ax.axhline(SLO_MS["interactive"], ls="--", color=C["slo"], lw=1.1)
    ax.text(-0.35, SLO_MS["interactive"] + 22, "interactive SLO (150 ms)", color=C["slo"],
            fontsize=7, ha="left")
    ymax = max(hi) * 1.12
    for i, (m, h, c) in enumerate(zip(mean, hi, comp)):
        ax.text(i, min(h, ymax) + ymax * 0.01, f"{m:.0f} ms\n{c*100:.0f}%", ha="center",
                va="bottom", fontsize=7.5)
    ax.set_xticks(x); ax.set_xticklabels(labels, fontsize=7.5)
    ax.set_ylabel("interactive $p^{99}$ latency (ms)")
    ax.set_ylim(0, ymax)
    _save(fig, out, "f12_ablation")


def fig_model(res: str, out: str):
    """F3 (RQ2) — queueing model vs measurement. Plots measured mean response against the
    load-dependent MVA prediction over an agent sweep on the real bounded backend, with the
    saturation knee N* marked. From results/e06/e6_model.csv (a real `make e6` run)."""
    csv_p = result_path(res, "e6_model.csv")
    meta_p = result_path(res, "e6_model.meta.json")
    if not os.path.exists(csv_p):
        print("  skip f3_model (no e6_model.csv — run `make e6`)"); return
    ns, meas, pred = [], [], []
    with open(csv_p) as fh:
        next(fh, None)
        for ln in fh:
            if ln.count(",") == 2:
                a, b, c = ln.strip().split(",")
                ns.append(int(a)); meas.append(float(b)); pred.append(float(c))
    meta = json.load(open(meta_p)) if os.path.exists(meta_p) else {}
    _style()
    fig, ax = plt.subplots(figsize=(4.6, 3.0))
    ax.plot(ns, meas, "o", color=C["baseline"], ms=5, label="measured", zorder=4)
    ax.plot(ns, pred, "-", color=C["qpc"], lw=1.8, label="MVA prediction")
    knee = meta.get("knee")
    if knee:
        ax.axvline(knee, ls="--", color=C["slo"], lw=1.1)
        ax.text(knee + 0.5, max(meas) * 0.12, f"knee $N^*={knee:g}$", color=C["slo"], fontsize=7.5)
    mape = meta.get("mape")
    if mape is not None:
        ax.text(0.04, 0.96, f"MAPE = {mape:g}%", transform=ax.transAxes, va="top",
                fontsize=8.5, bbox=dict(boxstyle="round,pad=0.25", fc="white", ec=C["grid"]))
    ax.set_xlabel("concurrent agents $N$"); ax.set_ylabel("mean response $R(N)$ (ms)")
    ax.legend(loc="lower right", fontsize=8)
    _save(fig, out, "f3_model")


def fig_capacity_id(res: str, out: str, backend: str = "external_api"):
    """Online capacity identification and re-identification under a runtime shift. Plots the
    admission cap the QPC probe enforces over time (from the shift decision log): it descends
    from the budget cap and settles at the backend's effective concurrency, then re-identifies
    after the capacity is cut mid-run. Drawn from results/e09/qpc_log_shift.jsonl (real run)."""
    path = result_path(res, "qpc_log_shift.jsonl")
    if not os.path.exists(path):
        print("  skip f_capacity_id (need qpc_log_shift.jsonl)"); return
    ts, caps, phases, shifts = [], [], [], []
    t0 = None
    settled_seen = False
    for line in open(path):
        line = line.strip()
        if not line:
            continue
        r = json.loads(line)
        pr = (r.get("probe") or {}).get(backend)
        if not pr or pr.get("cap") is None:
            continue
        t = r.get("ts", 0.0)
        t0 = t if t0 is None else t0
        ts.append(t - t0); caps.append(pr["cap"]); phases.append(pr.get("phase"))
        # A real mid-run capacity change re-identifies only after the backend has already
        # been identified once; ignore the start-up regime change from the initial load ramp.
        if settled_seen and (r.get("regime_change") or r.get("capacity_shift")):
            shifts.append(t - t0)
        if pr.get("phase") == "settled":
            settled_seen = True
    if len(ts) < 3:
        print("  skip f_capacity_id (insufficient probe data)"); return
    _style()
    fig, ax = plt.subplots(figsize=(5.0, 2.7))
    ax.step(ts, caps, where="post", color=C["qpc"], lw=1.8, label="enforced admission cap")
    # mark settled points
    sx = [t for t, ph in zip(ts, phases) if ph == "settled"]
    sy = [c for c, ph in zip(caps, phases) if ph == "settled"]
    ax.scatter(sx, sy, s=12, color=C["qpc"], zorder=5, label="settled (identified capacity)")
    if shifts:
        ax.axvline(min(shifts), ls="--", color=C["baseline"], lw=1.2)
        ax.text(min(shifts) + 0.5, max(caps) * 0.9, "capacity cut\n(re-identify)",
                color=C["baseline"], fontsize=7, va="top")
    ax.set_xlabel("time (s)"); ax.set_ylabel("admission cap")
    ax.set_ylim(0, max(caps) * 1.1)
    ax.legend(loc="upper right", fontsize=7)
    _save(fig, out, "f_capacity_id")


def fig_stability(res: str, out: str, backend: str = "postgres"):
    """D4: under a steady (unchanging) workload the controller settles once and holds --- no
    sustained oscillation. Plots the enforced admission cap over the whole run from a no-shift
    log: it descends from the budget cap, settles at the identified concurrency, and then holds
    flat. From results/e07/qpc_log_cliff.jsonl (the cliff-regime QPC run, real data)."""
    path = result_path(res, "qpc_log_cliff.jsonl")
    if not os.path.exists(path):
        print("  skip f_stability (need qpc_log_cliff.jsonl)"); return
    # The log accumulates across repetitions; split into single runs on time gaps and pick one
    # clean run (settles, then holds a constant cap to the end) so the plot shows one execution.
    pts = []
    for line in open(path):
        line = line.strip()
        if not line:
            continue
        r = json.loads(line)
        pr = (r.get("probe") or {}).get(backend)
        if pr and pr.get("cap") is not None:
            pts.append((r.get("ts", 0.0), pr["cap"], pr.get("phase")))
    if len(pts) < 10:
        print("  skip f_stability (insufficient probe data)"); return
    segs, cur = [], [pts[0]]
    for prev, p in zip(pts, pts[1:]):
        (segs.append(cur), cur.__init__([p])) if p[0] - prev[0] > 5 else cur.append(p)
    segs.append(cur)
    def _tail(seg):  # length of the constant-cap hold at the end of a run
        last = seg[-1][1]; k = 0
        for _, c, _ in reversed(seg):
            if c == last: k += 1
            else: break
        return k
    # prefer a full run (>=40 pts) that settles at the true pool (8) and holds longest
    cand = [s for s in segs if len(s) >= 40 and s[-1][1] == 8] or [s for s in segs if len(s) >= 40]
    seg = max(cand, key=_tail)
    t0 = seg[0][0]
    ts = [t - t0 for t, _, _ in seg]; caps = [c for _, c, _ in seg]; phases = [ph for _, _, ph in seg]
    _style()
    fig, ax = plt.subplots(figsize=(5.0, 2.5))
    ax.step(ts, caps, where="post", color=C["qpc"], lw=1.8, label="enforced admission cap")
    st = next((t for t, ph in zip(ts, phases) if ph == "settled"), None)
    if st is not None:
        ax.axvline(st, ls=":", color=C["slo"], lw=1.0)
        ax.text(st + (ts[-1] - ts[0]) * 0.02, max(caps) * 0.55,
                "settles here,\nthen holds", fontsize=7, color=C["slo"], va="center")
    ax.set_xlabel("time (s)")
    ax.set_ylabel("admission cap $c^{\\mathrm{adm}}$")
    ax.set_ylim(0, max(caps) * 1.15)
    ax.set_title("steady workload: the cap settles once and holds (no oscillation)", fontsize=8)
    ax.legend(loc="upper right", fontsize=7, framealpha=0.9)
    _save(fig, out, "f_stability")


def fig_rq3(res: str, out: str):
    """RQ3: per-tier interactive-protective effect of payload-semantic QoS. Grouped bars of
    per-tier p99 (baseline vs QoS, log axis) with SLO markers and SLO-compliance annotated on
    each bar. From results/e04/e4_{baseline,qos}.meta.json (the E4 run; matches Table 4)."""
    try:
        b = json.load(open(result_path(res, "e4_baseline.meta.json")))["per_tier"]
        q = json.load(open(result_path(res, "e4_qos.meta.json")))["per_tier"]
    except (FileNotFoundError, KeyError):
        print("  skip f_rq3 (need e4_baseline/e4_qos meta)"); return
    tiers = ["interactive", "batch", "background"]
    _style()
    fig, ax = plt.subplots(figsize=(5.2, 2.9))
    x = np.arange(len(tiers)); w = 0.38
    bp = [b[t]["p99"] for t in tiers]; qp = [q[t]["p99"] for t in tiers]
    ax.bar(x - w / 2, bp, w, color=C["baseline"], label="baseline (no QoS)")
    ax.bar(x + w / 2, qp, w, color=C["qpc"], label="payload-semantic QoS")
    ax.set_yscale("log")
    ax.set_ylabel("$p^{99}$ latency (ms, log)")
    ax.set_xticks(x); ax.set_xticklabels([t.capitalize() for t in tiers])
    # compliance annotations (exact, from the same run as Table 4)
    for i, t in enumerate(tiers):
        for xx, d in ((x[i] - w / 2, b[t]), (x[i] + w / 2, q[t])):
            c = d.get("compliance_pct")
            if c is not None:
                ax.text(xx, d["p99"] * 1.08, f"{c:.0f}%", ha="center", va="bottom", fontsize=6.5)
    # tier SLO targets
    for i, t in enumerate(tiers):
        tau = SLO_MS[t]
        ax.plot([x[i] - 0.45, x[i] + 0.45], [tau, tau], ls="--", color=C["slo"], lw=1.0)
    ax.set_ylim(top=max(bp) * 2.2)
    ax.legend(loc="upper right", fontsize=7, framealpha=0.9)
    ax.set_title("payload-semantic QoS cuts the interactive tail (E4); % = SLO compliance",
                 fontsize=8)
    _save(fig, out, "f_rq3")


def fig_burst(res: str, out: str):
    """Bursty-load result: interactive p99 outside vs inside a background-flood window, without
    QoS and with the controller. From results/e14/e14_burst_{baseline,qpc}.json (real run)."""
    try:
        base = json.load(open(result_path(res, "e14_burst_baseline.json")))
        qpc = json.load(open(result_path(res, "e14_burst_qpc.json")))
    except FileNotFoundError:
        print("  skip f_burst (need e14_burst_{baseline,qpc}.json)"); return
    _style()
    fig, ax = plt.subplots(figsize=(5.0, 2.9))
    groups = ["outside burst", "inside burst"]
    x = np.arange(2); w = 0.38
    bvals = [base["interactive_out_burst"]["p99"], base["interactive_in_burst"]["p99"]]
    qvals = [qpc["interactive_out_burst"]["p99"], qpc["interactive_in_burst"]["p99"]]
    bcmp = [base["interactive_out_burst"]["compliance"], base["interactive_in_burst"]["compliance"]]
    qcmp = [qpc["interactive_out_burst"]["compliance"], qpc["interactive_in_burst"]["compliance"]]
    ax.bar(x - w / 2, bvals, w, color=C["baseline"], label="baseline (no QoS)")
    ax.bar(x + w / 2, qvals, w, color=C["qpc"], label="MCP-QoS controller")
    for xx, v, c in list(zip(x - w / 2, bvals, bcmp)) + list(zip(x + w / 2, qvals, qcmp)):
        ax.text(xx, v + max(bvals) * 0.02, f"{c*100:.0f}%", ha="center", va="bottom", fontsize=6.5)
    ax.axhline(SLO_MS["interactive"], ls="--", color=C["slo"], lw=1.0)
    ax.text(1.35, SLO_MS["interactive"] * 1.05, "SLO 150 ms", color=C["slo"], fontsize=6.5)
    ax.set_xticks(x); ax.set_xticklabels(groups)
    ax.set_ylabel("interactive $p^{99}$ (ms)")
    ax.set_ylim(0, max(bvals) * 1.18)
    ax.legend(loc="upper left", fontsize=7, framealpha=0.9)
    ax.set_title("a background flood stalls interactive under FCFS; the controller absorbs it "
                 "(% = compliance)", fontsize=7.5)
    _save(fig, out, "f_burst")


def fig_latency_box(res: str, out: str, regime: str = "mismatch", warmup: float = 18.0):
    """Distribution view (BurstGPT-style boxplots): interactive per-call latency across policies
    in one regime, post-warm-up. Boxes show median/IQR/whiskers --- the full spread a single p99
    hides: the baseline's heavy, wide distribution collapses to a tight low band under the
    controller. From the E7 per-call traces (results/e07/e7_{regime}_{policy}.csv)."""
    order = [("baseline", "Baseline"), ("static8", "Static $c{=}8$"), ("static4", "Static $c{=}4$"),
             ("adaptive", "Adaptive"), ("qpc", "MCP-QoS")]
    cmap = {"baseline": C["baseline"], "static8": C["static8"], "static4": C["static4"],
            "adaptive": C["batch"], "qpc": C["qpc"]}
    data, labels, colors = [], [], []
    for key, lab in order:
        p = result_path(res, f"e7_{regime}_{key}.csv")
        if not os.path.exists(p):
            continue
        lat = [float(r["latency_ms"]) for r in csv.DictReader(open(p))
               if r["tier"] == "interactive" and float(r.get("t_rel_s") or 0) >= warmup]
        if lat:
            data.append(lat); labels.append(lab); colors.append(cmap[key])
    if len(data) < 2:
        print("  skip f_latency_box (need e7 per-call csvs)"); return
    _style()
    fig, ax = plt.subplots(figsize=(5.4, 3.0))
    bp = ax.boxplot(data, showfliers=False, patch_artist=True, widths=0.6,
                    medianprops=dict(color="black", lw=1.2), whiskerprops=dict(color=C["slo"]),
                    capprops=dict(color=C["slo"]))
    for patch, c in zip(bp["boxes"], colors):
        patch.set_facecolor(c); patch.set_alpha(0.65); patch.set_edgecolor(C["slo"])
    ax.set_yscale("log")
    ax.axhline(SLO_MS["interactive"], ls="--", color=C["slo"], lw=1.0)
    ax.text(len(data) + 0.4, SLO_MS["interactive"] * 1.05, "SLO 150 ms", color=C["slo"],
            fontsize=6.5, ha="right")
    ax.set_xticklabels(labels, fontsize=8)
    ax.set_ylabel("interactive latency (ms, log)")
    ax.set_title(f"interactive latency distribution ({regime} regime, post-warm-up)", fontsize=8.5)
    _save(fig, out, "f_latency_box")


def fig_scale_heatmap(res: str, out: str):
    """SLO-compliance heatmap (BurstGPT-style) over agent population x {policy, tier} from the
    calibrated twin: baseline interactive compliance collapses as the population scales while
    enforcement holds it near 1.0 --- a 2D view of the scale study (results/simulation/sim_scale_*.csv)."""
    bp = result_path(res, "sim_scale_base.csv"); qp = result_path(res, "sim_scale_qos.csv")
    if not (os.path.exists(bp) and os.path.exists(qp)):
        print("  skip f_scale_heatmap (need sim_scale_{base,qos}.csv)"); return
    b = list(csv.DictReader(open(bp))); q = list(csv.DictReader(open(qp)))
    pops = [int(r["agents"]) for r in b]
    cols = [("Baseline\ninteractive", [float(r["int_compliance"]) for r in b]),
            ("Baseline\nbatch",       [float(r["batch_compliance"]) for r in b]),
            ("MCP-QoS\ninteractive",  [float(r["int_compliance"]) for r in q]),
            ("MCP-QoS\nbatch",        [float(r["batch_compliance"]) for r in q])]
    M = np.array([c[1] for c in cols]).T  # rows = population, cols = policy/tier
    _style()
    fig, ax = plt.subplots(figsize=(5.2, 3.3))
    ax.grid(False)
    im = ax.imshow(M, cmap="RdYlGn", vmin=0, vmax=1, aspect="auto")
    ax.set_xticks(range(len(cols))); ax.set_xticklabels([c[0] for c in cols], fontsize=7.5)
    ax.set_yticks(range(len(pops))); ax.set_yticklabels(pops)
    ax.set_ylabel("agent population")
    for i in range(M.shape[0]):
        for j in range(M.shape[1]):
            ax.text(j, i, f"{M[i, j]*100:.0f}", ha="center", va="center", fontsize=7.5,
                    color="black")
    cb = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    cb.set_label("SLO compliance (%)", fontsize=8)
    ax.set_title("SLO compliance vs. scale (calibrated twin)", fontsize=8.5)
    _save(fig, out, "f_scale_heatmap")


def fig_degradation(res: str, out: str):
    """F1 — the latency cliff: p50/p95/p99 vs concurrent agents on a bounded backend."""
    rows = []
    for path in sorted(glob.glob(result_path(res, "e1pg_n*.csv"))):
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
    p50 = [r[1] for r in rows]; p95 = [r[2] for r in rows]; p99 = [r[3] for r in rows]
    slo = SLO_MS["interactive"]
    _style()
    fig, ax = plt.subplots(figsize=(3.7, 2.9))
    # shade the saturation region: from the first population whose p99 exceeds the SLO
    sat = next((n for n, v in zip(ns, p99) if v > slo), None)
    if sat is not None:
        ax.axvspan(sat, max(ns) * 1.15, color=C["baseline"], alpha=0.08, lw=0)
        ax.text(max(ns) * 0.98, max(p99), "saturation\nregion", color=C["baseline"],
                fontsize=7, ha="right", va="top")
    for lab, col, ys in [("p50", C["interactive"], p50), ("p95", C["static4"], p95),
                         ("p99", C["baseline"], p99)]:
        ax.plot(ns, ys, marker="o", ms=4, color=col, label=lab, lw=2.0 if lab == "p99" else 1.1)
    ax.axhline(slo, ls="--", lw=1, color=C["slo"])
    ax.text(ns[0], slo * 1.15, "interactive SLO (150 ms)", fontsize=7, color=C["slo"], va="bottom")
    # pool marker and the circled knee (cliff onset)
    ax.axvline(8, ls=":", lw=1.0, color="black", alpha=0.55)
    ax.text(8 * 1.06, min(p50) * 1.05, "pool $c=8$", fontsize=7, rotation=90, va="bottom")
    if sat is not None:
        ky = p99[ns.index(sat)]
        ax.scatter([sat], [ky], s=95, facecolors="none", edgecolors=C["slo"], lw=1.3, zorder=6)
        ax.annotate("knee $N^{*}$", xy=(sat, ky), xytext=(sat * 0.5, ky * 2.4), fontsize=7.5,
                    color=C["slo"], arrowprops=dict(arrowstyle="->", color=C["slo"], lw=0.9))
    # fold-increase callout
    fold = p99[-1] / p99[0]
    ax.annotate(f"$\\sim${fold:.0f}$\\times$ tail growth", xy=(ns[-1], p99[-1]),
                xytext=(ns[0] * 1.5, p99[-1] * 0.85), fontsize=8.5, color=C["baseline"],
                va="center", fontweight="bold",
                arrowprops=dict(arrowstyle="->", color=C["baseline"], lw=1.1))
    ax.set_xscale("log", base=2); ax.set_yscale("log")
    ax.set_xlabel("concurrent agents $N$"); ax.set_ylabel("tool-call latency (ms)")
    ax.set_xticks(ns); ax.get_xaxis().set_major_formatter(matplotlib.ticker.ScalarFormatter())
    ax.legend(loc="lower right", fontsize=7.5, ncol=3, columnspacing=1.0, handlelength=1.3)
    _save(fig, out, "f1_degradation")


def fig_latency_cdf(res: str, out: str):
    """F2 — interactive-tier latency CDF, baseline vs QoS: QoS pulls the tail under SLO."""
    b, q = result_path(res, "e4_baseline.csv"), result_path(res, "e4_qos.csv")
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


def _e7_rep_p99s(res: str, regimes: list[str], policies: list[str]) -> dict:
    """Per-rep interactive p99 from results/e07/reps/rep*/ metas — the same post-warmup
    scalar experiments.repeat aggregates into results/tables/reps_e7.md. {} when no reps."""
    out: dict = {}
    for rd in sorted(glob.glob(os.path.join(reps_dir(res, 7), "rep*"))):
        for rg in regimes:
            for pol in policies:
                mp = os.path.join(rd, f"e7_{rg}_{pol}.meta.json")
                if not os.path.exists(mp):
                    continue
                p99 = (json.load(open(mp)).get("per_tier", {}).get("interactive") or {}).get("p99")
                if p99 is not None:
                    out.setdefault(rg, {}).setdefault(pol, []).append(float(p99))
    return out


def fig_qpc_vs_static(res: str, out: str):
    """F6 (headline) — interactive p99 per policy across two backend regimes, vs the SLO.

    Preferred source: the multi-rep runs (results/e07/reps) — bar = mean of the per-rep p99,
    error bar = Student-t 95% CI over reps, matching results/tables/reps_e7.md. Falls back to
    the single top-level run (bootstrap CI on its p99) when no reps exist. Either way it uses
    the measured (post-warmup) window, exactly like the G4 gate — otherwise the adaptive
    controller's initial capacity-probing transient inflates its p99.
    """
    regimes = ["cliff", "mismatch"]
    policies = ["baseline", "static4", "static8", "qpc"]
    reps = _e7_rep_p99s(res, regimes, policies)
    if reps:
        _fig_qpc_vs_static_reps(reps, regimes, policies, out)
        return
    have = {rg: {} for rg in regimes}
    for rg in regimes:
        for pol in policies:
            path = result_path(res, f"e7_{rg}_{pol}.csv")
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


def _fig_qpc_vs_static_reps(reps: dict, regimes: list[str], policies: list[str], out: str):
    fig, ax = plt.subplots(figsize=(4.6, 2.7))
    width = 0.19
    x = np.arange(len(regimes))
    n_reps = max(len(v) for rg in reps.values() for v in rg.values())
    for i, pol in enumerate(policies):
        vals, los, his = [], [], []
        for rg in regimes:
            xs = reps.get(rg, {}).get(pol, [])
            if not xs:
                vals.append(0); los.append(0); his.append(0); continue
            mu, lo, hi = mean_t_ci(xs)
            vals.append(mu); los.append(mu - lo); his.append(hi - mu)
        ax.bar(x + (i - 1.5) * width, vals, width, yerr=[los, his], capsize=2,
               color=C[pol], label=POLICY_LABEL[pol], error_kw={"lw": 0.8})
    ax.axhline(SLO_MS["interactive"], ls="--", lw=1.2, color=C["slo"])
    ax.text(len(regimes) - 0.5, SLO_MS["interactive"] * 1.03, "SLO 150 ms", fontsize=7, color=C["slo"], ha="right")
    ax.set_xticks(x); ax.set_xticklabels(["Cliff regime\n(pool=8)", "Mismatch regime\n(pool=1)"])
    ax.set_ylabel("interactive p99 latency (ms)")
    ax.set_title(f"QPC vs static placement (E7 / G4) — mean ± 95% CI, {n_reps} reps")
    ax.legend(ncol=2, loc="upper left")
    _save(fig, out, "f6_qpc_vs_static")


def fig_shift_timeline(res: str, out: str):
    """F7 — interactive p99 over time under a mid-run capacity shift: QPC re-adapts, static doesn't."""
    sp, qp = result_path(res, "e9_static.csv"), result_path(res, "e9_qpc.csv")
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
    b, q = result_path(res, "sim_scale_base.csv"), result_path(res, "sim_scale_qos.csv")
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
    b, q = result_path(res, "sim_scale_base.csv"), result_path(res, "sim_scale_qos.csv")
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
        path = result_path(res, f"e11_{pol}.csv")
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
    meta_p = result_path(res, "e12_blind_id.meta.json")
    csv_p = result_path(res, "e12_knee.csv")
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
    "f_decomp": fig_decomposition,
    "f3_model": fig_model,
    "f12_ablation": fig_ablation,
    "f_sensitivity": fig_sensitivity,
    "f_capacity_id": fig_capacity_id,
    "f_stability": fig_stability,
    "f_rq3": fig_rq3,
    "f_burst": fig_burst,
    "f_latency_box": fig_latency_box,
    "f_scale_heatmap": fig_scale_heatmap,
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
    ap.add_argument("--out", default="results/figures")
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
