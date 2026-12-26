"""Draw every figure of the MCP-QoS research paper from the saved measurements in results/.

    python -m analysis.paper_figures [OUT_DIR]     (run from the repository root)

Figures are written as PDF to OUT_DIR (default: results/figures/paper, which git ignores).
Every input is read from results/; nothing is re-run. Needs numpy, scipy and matplotlib.
"""
from __future__ import annotations

import csv
import glob
import json
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import ListedColormap, LogNorm
from matplotlib.patches import Ellipse, FancyArrowPatch, Patch, Polygon, Rectangle
from scipy import stats
from scipy.cluster.hierarchy import cophenet, dendrogram, linkage
from scipy.spatial.distance import pdist

R = Path("results")
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else R / "figures" / "paper"
E17P = ["qpc_tiered", "qpc_equal", "grad_tiered", "grad_equal", "oracle_tiered"]
NAME = {"qpc_tiered": "QPC, tiered", "qpc_equal": "QPC, equal", "grad_tiered": "Gradient, tiered",
        "grad_equal": "Gradient, equal", "oracle_tiered": "True limit"}
TRUE = {"cliff": 8, "mismatch": 1}
DB = {"db_query_simple", "db_query_complex", "write_record"}
BLUE, RED, GREEN, PURPLE, ORANGE, GREY, INK = ("#1f6fb4", "#d62728", "#2ca02c", "#7b3fa0", "#ff7f0e", "#808080", "#222222")
W1, W2 = 3.5, 7.16
plt.rcParams.update({
    "font.family": "sans-serif", "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"], "font.size": 7,
    "axes.titlesize": 8, "axes.titleweight": "bold", "axes.labelsize": 7.5, "xtick.labelsize": 6.5,
    "ytick.labelsize": 6.5, "legend.fontsize": 6, "axes.linewidth": .9, "axes.axisbelow": True,
    "grid.color": "#cccccc", "grid.linestyle": ":", "grid.linewidth": .6, "pdf.fonttype": 42,
    "lines.linewidth": 1.1, "legend.framealpha": .95, "legend.edgecolor": "#aaaaaa", "savefig.dpi": 600})
BOX = dict(boxstyle="round,pad=0.35", fc="white", ec="#999999", lw=.6)


def save(fig, name):
    fig.savefig(OUT / f"{name}.pdf", bbox_inches="tight", pad_inches=.03, metadata={"CreationDate": None})
    plt.close(fig)


def letter(fig, x, s, y=.985):
    fig.text(x, y, s, fontsize=11, fontweight="bold", va="top")


def rows(path):
    with open(path) as f:
        return list(csv.DictReader(f))


def jl(path):
    return [json.loads(x) for x in Path(path).read_text().splitlines()]


def density(x, y):
    """Rank-scaled local density (0 to 1)."""
    xy = np.vstack([x, y])
    if len(x) > 4000:
        pick = np.random.default_rng(0).choice(len(x), 4000, replace=False)
        d = stats.gaussian_kde(xy[:, pick])(xy)
    else:
        d = stats.gaussian_kde(xy)(xy)
    return stats.rankdata(d) / len(d)


def ci(v):
    v = np.asarray(v, float)
    return v.mean(), stats.t.ppf(.975, len(v) - 1) * v.std(ddof=1) / len(v) ** .5


def e17(r, g, p, ext):
    return R / f"e17/rep{r}/e17_{g}_{p}.{ext}"


META = {(r, g, p): json.loads(e17(r, g, p, "meta.json").read_text())
        for r in range(5) for g in TRUE for p in E17P}


def cap_path(r, g, p):
    """(seconds since the controller started, enforced PostgreSQL cap)."""
    if p.startswith("oracle"):
        return np.array([0., 43.]), np.array([TRUE[g]] * 2, float)
    t, c, t0 = [], [], None
    for d in jl(e17(r, g, p, "controller.jsonl")):
        v = d["applied"]["caps"].get("postgres") if "applied" in d else d.get("cap")
        if t0 is None:
            t0 = d.get("ts", d.get("t"))
        if v is not None:
            t.append(d.get("ts", d.get("t")) - t0)
            c.append(v)
    return np.array(t), np.array(c, float)


def settled(r, g, p):
    return float(np.median(cap_path(r, g, p)[1][-24:-1])) if not p.startswith("oracle") else float(TRUE[g])


# ------------------------------------------------------------------ Fig. 1
def fig1():
    """System (top) and study (bottom). Greyscale, one serif face, 1 unit = 0.0716 in both ways."""
    LIGHT, MID, DARK, NOTE = "#e3e3e3", "#a8a8a8", "#4d4d4d", "#444444"
    with plt.rc_context({"font.family": "serif", "font.serif": ["Times New Roman", "STIXGeneral"], "font.size": 8}):
        H = 55.5
        fig, ax = plt.subplots(figsize=(W2, W2 * H / 100))
        fig.subplots_adjust(0, 0, 1, 1)
        ax.set(xlim=(0, 100), ylim=(0, H))
        ax.axis("off")

        def txt(x, y, s, fs=7.4, va="center", **k):
            """Place every line on its own baseline, so descenders never shift a label."""
            k = {"ha": "center", "color": "black", "zorder": 6, **k}
            u, lines = 100 / (72 * W2), s.split("\n")
            lh, cap = 1.16 * fs * u, .66 * fs * u
            full = (len(lines) - 1) * lh + cap
            top = {"center": y + full / 2, "top": y, "bottom": y + full}[va]
            for n, line in enumerate(lines):
                ax.text(x, top - cap - n * lh, line, fontsize=fs, va="baseline", **k)

        def box(x, y, w, h, s, bold=False, dash=False, fs=7.6):
            ax.add_patch(Rectangle((x, y), w, h, fc="white", ec="black", lw=.9, ls="--" if dash else "-", zorder=3))
            txt(x + w / 2, y + h / 2, s, fs, fontweight="bold" if bold else "normal")

        def group(x, y, w, h, title, sub=None):
            ax.add_patch(Rectangle((x, y), w, h, fc="white", ec="#777777", lw=.9, zorder=1))
            txt(x + w / 2, y + h - 1.6, title, 8.2, fontweight="bold")
            if sub:
                txt(x + w / 2, y + h - 3.9, sub, 7, style="italic", color=NOTE)

        def cyl(x, y, w, h, s, sub):
            e, g = 2.1, h * .42
            ax.add_patch(Ellipse((x + w / 2, y), w, e, fc=LIGHT, ec="black", lw=.8, zorder=2))
            ax.add_patch(Rectangle((x, y), w, h, fc="white", ec="none", zorder=3))
            ax.add_patch(Rectangle((x, y - .02), w, g, fc=LIGHT, ec="none", zorder=3))
            for v in (x, x + w):
                ax.plot([v, v], [y, y + h], color="black", lw=.8, zorder=4)
            ax.add_patch(Ellipse((x + w / 2, y + h), w, e, fc="white", ec="black", lw=.8, zorder=4))
            txt(x + w / 2, y + (g + h - e / 2) / 2, s, 7.2)
            txt(x + w / 2, y + g / 2 - .35, sub, 7.2, fontweight="bold")

        def sheets(x, y, w, h, s, dash=False, fs=7.2):
            for k in (2, 1, 0):
                ox, oy, u = x + k * .65, y + k * .65, np.linspace(0, 1, 40)
                pts = [(ox, oy + h), (ox + w, oy + h), *zip(ox + w * (1 - u), oy + .55 * np.sin(2 * np.pi * u))]
                ax.add_patch(Polygon(pts, fc="white", ec="black", lw=.8, ls="--" if dash else "-", zorder=5 - k * .5))
            txt(x + w / 2, y + h / 2 + .25, s, fs)

        def path(*pts, head=True):
            if len(pts) > 2 or not head:
                ax.plot(*zip(*(pts[:-1] if head else pts)), color="black", lw=.9, zorder=2.5, solid_joinstyle="miter")
            if head:
                ax.add_patch(FancyArrowPatch(pts[-2], pts[-1], arrowstyle="-|>,head_width=.17,head_length=.38", mutation_scale=9,
                                             lw=.9, color="black", shrinkA=0, shrinkB=0, zorder=2.8, joinstyle="miter"))

        def label(x, y, s, **k):
            txt(x, y, s, 7.4, fontweight="bold", bbox=dict(fc="white", ec="none", pad=.8), **k)

        # ---- panels
        ax.add_patch(Rectangle((.4, 23.6), 99.2, 31.5, fc="none", ec="black", lw=1, ls=(0, (4, 2.2))))
        ax.add_patch(Rectangle((.4, .4), 99.2, 21.9, fc="#f3f3f3", ec="black", lw=1, ls=(0, (4, 2.2))))
        mark = plt.imread(Path(__file__).resolve().parents[1] / "assets/logo-black.png")[110:1090, 200:1060]
        ax.imshow(mark, extent=(1.7, 4.5, 51.6, 51.6 + 2.8 * 980 / 860), aspect="auto", zorder=6, interpolation="antialiased")
        ax.set(xlim=(0, 100), ylim=(0, H))
        txt(5.3, 53.2, "MCP-QoS", 9.5, style="italic", fontweight="bold", ha="left")
        txt(1.6, 20.4, "Experiments", 9.5, style="italic", fontweight="bold", ha="left")
        txt(98.6, 20.4, "solid: five runs per condition;  dashed: one to six", 7, ha="right", color=NOTE)

        # ---- forward path
        for y, s, c in ((45.6, "Interactive\n150 ms", DARK), (39.2, "Batch\n500 ms", MID), (32.8, "Background\n2000 ms", "white")):
            box(3.5, y, 11.7, 5, s, fs=7.2)
            ax.add_patch(Rectangle((1.8, y), 1.7, 5, fc=c, ec="black", lw=.9, zorder=3))
            path((15.2, y + 2.5), (17.6, y + 2.5), head=False)
        path((17.6, 35.3), (17.6, 48.1), head=False)
        path((17.6, 41.7), (21, 41.7))
        label(17.6, 45, "Tool\ncalls")
        txt(8.5, 30.6, "agent tiers, latency targets", 6.8, style="italic", color=NOTE)
        box(21, 38.9, 9.6, 5.6, "Classify", bold=True, fs=8)
        txt(25.8, 36.7, "tier from header,\nbackend from tool", 6.8, style="italic", color=NOTE, va="top")
        path((30.6, 41.7), (34, 41.7))
        group(34, 35.6, 28, 18, "Fair Queue and Gate", "one pair per backend, tier weights 8 / 5 / 1")
        fill = {"i": DARK, "b": MID, "g": "white"}
        for y, q, busy in ((44.4, "gbbii", 4), (41, "gbi", 4), (37.6, "", 2)):
            for k, c in enumerate(reversed(q)):
                ax.add_patch(Rectangle((44 - 1.75 * k, y), 1.75, 2.3, fc=fill[c], ec="black", lw=.6, zorder=3))
            path((46.3, y + 1.15), (48.9, y + 1.15))
            ax.add_patch(Rectangle((49, y - .35), .8, 3, fc="black", zorder=3))
            for k in range(4):
                ax.add_patch(Ellipse((51.8 + 2.4 * k, y + 1.15), 1.9, 1.9, fc=LIGHT if k < busy else "white", ec="black", lw=.6, zorder=3))
            if not q:
                txt(41.4, y + 1.15, "empty", 6.8, style="italic", color=NOTE)
        path((62, 43.4), (71.6, 43.4))
        label(66.2, 46.2, "Admit up\nto the cap")
        box(71.6, 38.4, 8.8, 10, "MCP\nservers,\nunmodified", fs=7.4)
        group(84, 25.2, 14.2, 28.4, "Backends", "each with its own limit")
        for y, s, sub in ((42.2, "PostgreSQL", "pool size"), (34.5, "Web service", "call ceiling"), (26.8, "File system", "disk")):
            cyl(85.8, y, 10.6, 5, s, sub)
        path((80.4, 43.4), (82.2, 43.4), head=False)
        path((82.2, 44.7), (82.2, 29.3), head=False)
        for y in (44.7, 37, 29.3):
            path((82.2, y), (85.8, y))

        # ---- return path: the controller
        ax.add_patch(Ellipse((66.2, 43.4), .9, .9, fc="black", ec="none", zorder=4))
        path((66.2, 43.4), (66.2, 32.4))
        label(66.2, 36.6, "Time\neach call")
        sheets(62.6, 25.6, 7.2, 5.2, "Last 2 s\nof calls")
        path((62.6, 28.4), (59.8, 28.4))
        box(51.4, 25.8, 8.4, 5.2, "Estimate\nthroughput", fs=7.2)
        path((51.4, 28.4), (48.6, 28.4))
        ax.add_patch(Rectangle((34, 24.6), 14.6, 8, fc="white", ec="#777777", lw=.9, zorder=1))
        txt(41.3, 31.2, "Capacity Probe", 8.2, fontweight="bold")
        for k, (c, h) in enumerate(((32, 3.7), (8, 2.7), (2, 1.7), (1, 1.1))):
            ax.add_patch(Rectangle((35.2 + 3.1 * k, 25.6), 2.9, h, fc=LIGHT if c != 8 else MID, ec="black", lw=.6, zorder=3))
            txt(36.65 + 3.1 * k, 25.6 + h + .4 if h < 2 else 25.6 + h / 2, str(c), 7, va="bottom" if h < 2 else "center")
        path((47.4, 32.6), (47.4, 34.1), (49.4, 34.1), (49.4, 37.1))
        label(53.3, 34.1, "Set the cap")
        txt(27.2, 29.3, "Controller", 8.2, fontweight="bold")
        txt(27.2, 27.1, "repeats every second", 6.8, style="italic", color=NOTE)

        # ---- experiments
        cols = [("Latency Cliff", "15 points", "E1, E6", "RQ1: where the\ndelay arises", True),
                ("Policy Comparison", "50 + 20\nruns", "E7, E13", "RQ2, RQ3: steady\nstate, start-up,\nmechanism", False),
                ("Probe or Weights", "50 runs", "E17", "RQ2, RQ3: cause\nand errors;\nplanned ahead", False),
                ("Unknown Limits", "20 runs", "E9, E12, E15", "RQ4: changed and\nhidden limits", False),
                ("Qwen3 8B Agents", "141 runs", "E18 to E21", "RQ5: real agent\ntraffic; E19 to\nE21 planned", True)]
        for k, (t, n, e, q, d) in enumerate(cols):
            x = 1.8 + 19.5 * k
            box(x, 13, 18.2, 4.6, t, bold=True, dash=d, fs=8.4)
            path((x + 3.9, 13), (x + 3.9, 10.1))
            sheets(x + .2, 2.6, 7, 6, n, dash=d)
            txt(x + 9, 9.6, e, 7.2, ha="left", fontweight="bold")
            txt(x + 9, 8.3, q, 7, ha="left", va="top", color=NOTE)
        save(fig, "fig1")


# ------------------------------------------------------------------ Fig. 2
def fig2a():
    ns = [1, 4, 8, 16, 32, 64]
    d = {n: np.array([float(r["latency_ms"]) for r in rows(R / f"e01/e1pg_n{n}.csv")]) for n in ns}
    rng = np.random.default_rng(1)
    fig = plt.figure(figsize=(5.0, 2.75))
    gs = fig.add_gridspec(2, 2, height_ratios=[1, 4], width_ratios=[5, 1.1], hspace=.07, wspace=.05)
    ax, top, rt = fig.add_subplot(gs[1, 0]), fig.add_subplot(gs[0, 0]), fig.add_subplot(gs[1, 1])
    x = np.concatenate([np.full(len(d[n]), np.log2(n)) for n in ns]) + rng.uniform(-.28, .28, sum(map(len, d.values())))
    y = np.log10(np.concatenate([d[n] for n in ns]))
    c = density(x, y)
    o = np.argsort(c)
    sc = ax.scatter(x[o], 10 ** y[o], c=c[o], cmap="turbo", s=5, lw=0, rasterized=True)
    lx = np.log2(ns)
    ax.plot(lx, [np.percentile(d[n], 99) for n in ns], "-s", color=RED, ms=3.5, mec="white", mew=.5, label="99th percentile")
    ax.plot(lx, [np.median(d[n]) for n in ns], "-o", color="black", ms=3.5, mfc="white", label="median")
    ax.axvline(3, color=PURPLE, ls="--", lw=1, label="pool size (8)")
    ax.set(yscale="log", xticks=lx, xticklabels=ns, xlabel="concurrent agents", ylabel="latency (ms)", xlim=(-.5, 6.5))
    ax.grid(True)
    ax.legend(loc="upper left")
    ax.text(.98, .05, "\n".join(f"{n} agent{'s' if n > 1 else ''}: p99 {np.percentile(d[n], 99):,.0f} ms" for n in (1, 8, 64)),
            transform=ax.transAxes, ha="right", bbox=BOX, fontsize=5)
    cb = fig.colorbar(sc, cax=ax.inset_axes([.36, .91, .2, .03]), orientation="horizontal", ticks=[c.min(), 1])
    cb.ax.set_xticklabels(["low", "high"], fontsize=5.5)
    cb.ax.set_title("point density", fontsize=5.5, fontweight="normal", pad=2)
    top.bar(lx, [len(d[n]) for n in ns], width=.6, color="#5b9bd0", ec=BLUE, lw=.5)
    for a, n in zip(lx, ns):
        top.text(a, len(d[n]) + 25, len(d[n]), ha="center", fontsize=5.5)
    top.set(xlim=ax.get_xlim(), ylabel="calls", xticklabels=[], xticks=lx, ylim=(0, 830), title="Latency against population")
    g = np.linspace(y.min() - .1, y.max() + .1, 200)
    for sel, col, lab in ((x < 3.4, BLUE, "≤ 8"), (x > 3.4, RED, "> 8")):
        k = stats.gaussian_kde(y[sel])(g)
        rt.fill_betweenx(10 ** g, k, color=col, alpha=.35, lw=0)
        rt.plot(k, 10 ** g, color=col, label=lab)
    rt.set(yscale="log", ylim=ax.get_ylim(), xlabel="density", xlim=(0, None))
    rt.tick_params(labelleft=False)
    rt.grid(True)
    rt.legend(title="agents", title_fontsize=6, loc="upper right")
    letter(fig, .02, "a", .97)
    save(fig, "fig2a")


def fig2b():
    d = rows(R / "e06/e6_model.csv")
    n, m, p = (np.array([float(r[k]) for r in d]) for k in ("n", "measured_ms", "predicted_ms"))
    e = 100 * (p - m) / m
    fig, (a, b) = plt.subplots(2, 1, figsize=(2.9, 2.35), sharex=True, height_ratios=[2.6, 1], gridspec_kw={"hspace": .12})
    a.axvspan(0, 4, color="#e8f1fa")
    a.plot(n, p, "-", color=BLUE, lw=1.4, label="predicted")
    a.plot(n, m, "o", color=RED, ms=4, mec="white", mew=.5, label="measured")
    a.axvline(4, color=PURPLE, ls="--", lw=1, label="$N^{*}=4$")
    a.set(ylabel="mean response (ms)", title="Queueing model against measurement", xlim=(0, 33))
    a.text(.97, .07, f"mean absolute error {np.abs(e).mean():.2f}%", transform=a.transAxes, ha="right", bbox=BOX, fontsize=6)
    a.legend(loc="upper left")
    b.bar(n, e, width=.9, color=[BLUE if v < 0 else RED for v in e])
    b.axhline(0, color=INK, lw=.7)
    b.set(xlabel="concurrent agents", ylabel="error (%)", ylim=(-13, 8))
    for x in (a, b):
        x.grid(True)
    letter(fig, -.02, "b", .97)
    save(fig, "fig2b")


# ------------------------------------------------------------------ Fig. 3
def fig3a():
    keys, M = [], []
    for g in TRUE:
        for p in E17P:
            for r in range(5):
                b = defaultdict(list)
                for x in rows(e17(r, g, p, "csv")):
                    if x["tier"] == "interactive":
                        b[int(float(x["t_rel_s"]))].append(float(x["latency_ms"]))
                M.append([np.percentile(b[s], 95) if b[s] else np.nan for s in range(43)])
                keys.append((g, p, r))
    M = np.array(M)
    L = np.log10(M)
    fill = np.where(np.isnan(L), np.nanmean(L, 1, keepdims=True), L)
    Z = linkage(fill, "average")
    coph = cophenet(Z, pdist(fill))[0]
    fig = plt.figure(figsize=(5.3, 3.7))
    gs = fig.add_gridspec(1, 8, width_ratios=[1.5, .28, .28, .28, .45, 9, .25, .25], wspace=.06)
    ad = fig.add_subplot(gs[0])
    dn = dendrogram(Z, orientation="left", ax=ad, no_labels=True, link_color_func=lambda k: "#555555")
    ad.axis("off")
    o = dn["leaves"]
    ax = fig.add_subplot(gs[5])
    im = ax.imshow(M[o], aspect="auto", origin="lower", cmap="RdYlBu_r", norm=LogNorm(15, 1500), extent=(0, 43, 0, 50),
                   interpolation="nearest")
    ax.axvline(18, color="black", ls="--", lw=1.1)
    ax.text(18.4, 50.5, "steady window", fontsize=6)
    ax.text(17.6, 50.5, "start-up", fontsize=6, ha="right")
    ax.set(yticks=[], xlabel="time since start of load (s)")
    ax.set_title(f"50 runs, interactive latency per second (cophenetic r = {coph:.2f})", pad=12, x=.56, fontsize=7.5)
    reg = {"cliff": "#4c9a9a", "mismatch": "#f2a65a"}
    ident = {"qpc": BLUE, "grad": PURPLE, "oracle": "#333333"}
    wt = {"tiered": "#444444", "equal": "#cfcfcf"}
    for k, (name, f, pal) in enumerate((("regime", lambda q: q[0], reg), ("identifier", lambda q: q[1].split("_")[0], ident),
                                        ("weights", lambda q: q[1].split("_")[1], wt))):
        a = fig.add_subplot(gs[1 + k])
        cols = list(pal)
        a.imshow([[cols.index(f(keys[i]))] for i in o], aspect="auto", origin="lower", cmap=ListedColormap(pal.values()),
                 vmin=-.5, vmax=len(cols) - .5)
        a.set(xticks=[], yticks=[])
        a.set_title(name, rotation=90, fontsize=5.5, fontweight="normal", ha="center", pad=3)
    a = fig.add_subplot(gs[4])
    caps = [settled(i[2], i[0], i[1]) for i in keys]
    a.imshow([[np.log2(caps[i])] for i in o], aspect="auto", origin="lower", cmap="YlGnBu", vmin=0, vmax=3.6)
    for y, i in enumerate(o):
        wrong = keys[i][1].startswith("qpc") and caps[i] != TRUE[keys[i][0]]
        a.text(0, y, f"{caps[i]:g}", ha="center", va="center", fontsize=4, color=RED if wrong else ("white" if caps[i] > 5 else INK),
               fontweight="bold" if wrong else "normal")
    a.set(xticks=[], yticks=[])
    a.set_title("cap", rotation=90, fontsize=5.5, fontweight="normal", ha="center", pad=3)
    cb = fig.colorbar(im, cax=fig.add_subplot(gs[7]))
    cb.set_label("95th percentile latency (ms)")
    cb.ax.axhline(150, color="black", lw=1)
    h = [Patch(color=c, label=l) for l, c in (("cliff (limit 8)", reg["cliff"]), ("mismatch (limit 1)", reg["mismatch"]), ("QPC", BLUE),
         ("Gradient", PURPLE), ("true limit", "#333333"), ("tiered weights", "#444444"), ("equal weights", "#cfcfcf"))]
    fig.legend(handles=h, ncol=7, loc="lower center", bbox_to_anchor=(.5, -.035), handlelength=1, columnspacing=1)
    letter(fig, .05, "a", .97)
    save(fig, "fig3a")


CON = [("qpc_tiered", "grad_tiered"), ("qpc_equal", "grad_equal"), ("qpc_tiered", "qpc_equal"),
       ("grad_tiered", "grad_equal"), ("qpc_tiered", "oracle_tiered"), ("grad_tiered", "oracle_tiered")]


def contrast(g, w, a, b):
    return np.array([META[r, g, a][w]["interactive"]["p99"] - META[r, g, b][w]["interactive"]["p99"] for r in range(5)])


def fig3b():
    groups = [("mismatch", "steady", "Mismatch, steady state", BLUE), ("cliff", "steady", "Cliff, steady state", GREEN),
              ("mismatch", "full", "Mismatch, full run", RED), ("cliff", "full", "Cliff, full run", PURPLE)]
    ref = ci(contrast("mismatch", "steady", *CON[0]))[1]
    fig = plt.figure(figsize=(5.4, 4.0))
    gs = fig.add_gridspec(1, 4, width_ratios=[6, .9, 1.5, .8], wspace=.07)
    ax, a1, a2, a3 = (fig.add_subplot(gs[k]) for k in range(4))
    y, ticks, labs, cols = 0, [], [], []
    for g, w, t, c in groups:
        ax.axhspan(y - 1.35, y + 5.6, color=c, alpha=.05, lw=0)
        ax.text(-385, y - .85, t, color=c, fontweight="bold", fontsize=7, va="center")
        for a, b in CON:
            v = contrast(g, w, a, b)
            m, h = ci(v)
            prim = (g, w, a, b) == ("mismatch", "steady", *CON[0])
            ax.errorbar(m, y, xerr=h, fmt="D" if prim else "o", color=c, ms=5.5 if prim else 4, capsize=2.5, lw=1.8 if prim else 1.1, zorder=3)
            ax.plot(v, np.full(5, y + .27), "|", color=c, ms=4, alpha=.7, mew=.8)
            ticks.append(y)
            labs.append(f"{NAME[a]} − {NAME[b]}" + ("  (primary)" if prim else ""))
            cols.append(c)
            ex = abs(m) > h
            a1.add_patch(Rectangle((0, y - .42), 1, .84, color=plt.cm.RdBu_r(.5 + np.clip(m / 500, -.45, .45))))
            a1.text(.5, y, f"{m:+.0f}" if round(m) else "0", ha="center", va="center", fontsize=6.3, color="white" if abs(m) > 160 else INK)
            a2.barh(y, h / ref, color=c, alpha=.75, height=.6)
            a2.text(h / ref + .2, y, f"{h / ref:.1f}", va="center", fontsize=5.8)
            a3.scatter(.5, y, s=36, color=c if ex else "white", ec=c, zorder=3)
            a3.text(.5, y, "✓" if ex else "", ha="center", va="center", color="white", fontsize=6, zorder=4, family="DejaVu Sans")
            y += 1
        y += 1.5
    for x in (ax, a1, a2, a3):
        x.set_ylim(y - 1.7, -1.5)
    ax.axvline(0, color=INK, lw=1)
    ax.set(yticks=ticks, xlim=(-400, 560), xlabel="difference in interactive 99th percentile (ms), 95% interval")
    ax.set_yticklabels(labs, fontsize=6.2)
    for tl, c in zip(ax.get_yticklabels(), cols):
        tl.set_color(c)
    ax.grid(True, axis="x")
    ax.set_title("← first policy lower          first policy higher →", fontsize=6.8, fontweight="normal")
    a1.set(xticks=[], yticks=[], xlim=(0, 1))
    a1.set_title("ms", fontsize=6.5)
    a2.set(yticks=[], xlim=(0, 14), xlabel="")
    a2.axvline(1, color=GREY, ls="--", lw=.8)
    a2.set_title("interval width\n(× primary)", fontsize=6.5)
    a3.set(xticks=[], yticks=[], xlim=(0, 1))
    a3.set_title("excludes\nzero", fontsize=6.5)
    letter(fig, -.09, "b", .95)
    save(fig, "fig3b")


# ------------------------------------------------------------------ Fig. 4
def half(ax, x, v, side, col, width=.42):
    lv = np.log10(v)
    g = np.linspace(lv.min(), lv.max(), 200)
    k = stats.gaussian_kde(lv)(g)
    k = k / k.max() * width
    ax.fill_betweenx(10 ** g, x, x + side * k, color=col, alpha=.5, lw=0)
    ax.plot(x + side * k, 10 ** g, color=col, lw=.8)
    q = np.percentile(v, [25, 50, 75])
    ax.add_patch(Rectangle((x + side * .09 - .04, q[0]), .08, q[2] - q[0], fc="white", ec=INK, lw=.8, zorder=4))
    ax.plot([x + side * .09 - .04, x + side * .09 + .04], [q[1]] * 2, color=INK, lw=1.3, zorder=5)


def fig4a():
    fig, axs = plt.subplots(1, 2, figsize=(5.6, 2.2), sharey=True, gridspec_kw={"wspace": .04})
    for ax, g in zip(axs, TRUE):
        for k, p in enumerate(E17P):
            t, v = np.array([(float(x["t_rel_s"]), float(x["latency_ms"])) for r in range(5)
                             for x in rows(e17(r, g, p, "csv")) if x["tier"] == "interactive"]).T
            for sel, s, c in ((t < 18, -1, RED), (t >= 18, 1, BLUE)):
                half(ax, k, v[sel], s, c)
                ax.text(k + s * .2, 1.12, f"{sel.sum():,}", ha="center", fontsize=5.4, color=c, rotation=90, va="bottom")
        ax.axhline(150, color=INK, ls="--", lw=.9)
        ax.set(yscale="log", ylim=(1, 4000), xticks=range(5), xlim=(-.6, 4.6), title=f"{g.capitalize()} (true limit {TRUE[g]})")
        ax.set_xticklabels([NAME[p].replace(", ", ",\n") for p in E17P])
        ax.grid(True, axis="y")
    axs[0].set_ylabel("interactive latency (ms)")
    axs[0].legend(handles=[Patch(color=RED, alpha=.5, label="first 18 s (left)"), Patch(color=BLUE, alpha=.5, label="steady window (right)")],
                  loc="upper right")
    letter(fig, .05, "a", .99)
    save(fig, "fig4a")


def fig4b():
    fig, axs = plt.subplots(2, 3, figsize=(5.6, 2.7), sharey=True, width_ratios=[5, 5, 1.6], gridspec_kw={"wspace": .05, "hspace": .16})
    for i, g in enumerate(TRUE):
        fin = []
        for j, p in enumerate(("qpc_tiered", "qpc_equal")):
            ax = axs[i, j]
            ax.axvspan(0, 18, color="#eeeeee")
            for r in range(5):
                t, c = cap_path(r, g, p)
                ok = settled(r, g, p) == TRUE[g]
                fin.append((settled(r, g, p), ok))
                ax.step(t, c * 2 ** ((r - 2) * .05), where="post", color=BLUE if ok else RED, lw=1.1, alpha=.85)
            ax.axhline(TRUE[g], color=GREEN, ls="--", lw=1.1)
            ax.set(yscale="log", ylim=(.75, 45), xlim=(0, 43))
            ax.set_yticks([1, 2, 8, 32], ["1", "2", "8", "32"])
            ax.minorticks_off()
            ax.grid(True)
            if i == 0:
                ax.set_title(("Tiered" if j == 0 else "Equal") + " weights")
                ax.tick_params(labelbottom=False)
            else:
                ax.set_xlabel("time since controller start (s)")
        axs[i, 0].set_ylabel(f"enforced cap\n(limit {TRUE[g]})", fontsize=6.8)
        h = axs[i, 2]
        for v in (1, 2, 8, 32):
            n = sum(f[0] == v for f in fin)
            if n:
                h.barh(v, n, height=v * .45, color=BLUE if v == TRUE[g] else RED, alpha=.75)
                h.text(n + .3, v, n, va="center", fontsize=6.5)
        h.set_xlim(0, 13)
        h.grid(True, axis="x")
        if i == 0:
            h.set_title("Final cap")
            h.tick_params(labelbottom=False)
        else:
            h.set_xlabel("runs")
    axs[0, 0].plot([], [], color=BLUE, label="settled at the true limit")
    axs[0, 0].plot([], [], color=RED, label="settled elsewhere")
    axs[0, 0].plot([], [], color=GREEN, ls="--", label="true limit")
    axs[0, 0].legend(loc="upper right", fontsize=5.8)
    letter(fig, .03, "b", .97)
    save(fig, "fig4b")


def fig4c():
    fig, ax = plt.subplots(figsize=(2.9, 2.15))
    col = {"qpc": BLUE, "grad": PURPLE, "oracle": INK}
    mk = {"tiered": "o", "equal": "s"}
    low, high = [], []
    for p in E17P:
        for r in range(5):
            m = META[r, "cliff", p]
            x = sum(q["tool"] in DB and float(q["t_rel_s"]) >= 18 for q in rows(e17(r, "cliff", p, "csv"))) / m["duration_s"]
            i, w = p.split("_")
            s = settled(r, "cliff", p)
            if i == "qpc":
                (low if s == 2 else high).append(x)
            ax.scatter(x, m["steady"]["interactive"]["p99"], s=30, marker=mk[w], fc="white" if i == "qpc" and s == 2 else col[i],
                       ec=col[i], lw=1.3, alpha=.9, zorder=3)
    for v, t, dy in ((low, "cap 2", 0), (high, "cap 8", 0)):
        ax.axvline(np.mean(v), color=BLUE, ls=":", lw=1)
        ax.text(np.mean(v) - 5, 30, f"QPC {t}\nmean {np.mean(v):.0f}/s", fontsize=6, color=BLUE, va="bottom", ha="right")
    print("fig4c means", np.mean(low), np.mean(high), len(low), len(high))
    ax.axhline(150, color=INK, ls="--", lw=.8)
    ax.text(422, 152, "target", fontsize=6, ha="right", va="bottom")
    ax.set(xlim=(110, 430), ylim=(25, 170), xlabel="completed database calls per second", ylabel="interactive 99th percentile (ms)",
           title="Cliff regime, steady window")
    ax.grid(True)
    h = [plt.Line2D([], [], ls="", marker="o", color=c, label=l) for l, c in (("QPC", BLUE), ("Gradient", PURPLE), ("true limit", INK))]
    h += [plt.Line2D([], [], ls="", marker=m, color=GREY, label=w) for w, m in mk.items()]
    ax.legend(handles=h, ncol=5, loc="upper center", bbox_to_anchor=(.45, -.2), columnspacing=.7, handletextpad=0)
    letter(fig, -.03, "c", .97)
    save(fig, "fig4c")


# ------------------------------------------------------------------ Fig. 5
def fig5a():
    d = {r["code"]: r for r in json.loads((R / "e13/e13_ablation.meta.json").read_text())["rows"]}
    order = [("A0", "no QoS", RED, "///"), ("A1", "fair queue\nonly", ORANGE, "xxx"), ("A2", "fair queue\n+ cap", BLUE, "\\\\\\"), ("OP", "cap only,\nno tiers", GREEN, "...")]
    fig, ax = plt.subplots(figsize=(2.9, 2.0))
    rng = np.random.default_rng(3)
    for k, (c, _, col, h) in enumerate(order):
        r = d[c]
        ax.bar(k, r["p99_mean"], .62, color=col, alpha=.35, ec=col, hatch=h, lw=1.1)
        m, w = ci(r["p99_reps"])
        ax.errorbar(k, m, yerr=[[min(w, m - 5.5)], [w]], color=INK, capsize=3, lw=1)
        ax.scatter(k + rng.uniform(-.2, .2, 5), r["p99_reps"], s=11, color=col, ec="white", lw=.4, zorder=4)
        ax.text(k, 1700, f"{100 * r['compliance_mean']:.0f}%", ha="center", fontweight="bold", color=col, fontsize=7)
    ax.axhline(150, color=INK, ls="--", lw=.8)
    ax.set(yscale="log", ylim=(5, 3000), xticks=range(4), ylabel="interactive 99th percentile (ms)", title="Mechanism ablation")
    ax.set_xticklabels([o[1] for o in order])
    ax.grid(True, axis="y")
    letter(fig, -.03, "a", .98)
    save(fig, "fig5a")


def fig5b():
    fig, axs = plt.subplots(2, 2, figsize=(5.6, 2.6), sharex=True, sharey="row", height_ratios=[2.4, 1], gridspec_kw={"wspace": .04, "hspace": .1})
    for j, (p, t) in enumerate((("static", "Fixed cap of 8"), ("qpc", "QPC"))):
        T, V, sh, B = [], [], [], []
        for r in range(5):
            s = json.loads((R / f"e09/reps/rep{r}/e9_{p}.meta.json").read_text())["shift_at_s"]
            q = [(float(x["t_rel_s"]), float(x["latency_ms"]) if x["ok"] == "True" else np.inf)
                 for x in rows(R / f"e09/reps/rep{r}/e9_{p}.csv") if x["tier"] == "interactive"]
            a = np.array(q)
            sh.append(s)
            T.append(a[:, 0])
            V.append(a[:, 1])
            e = np.arange(0, a[:, 0].max(), 2)
            B.append([np.mean(a[(a[:, 0] >= u) & (a[:, 0] < u + 2), 1] <= 300) * 100 if ((a[:, 0] >= u) & (a[:, 0] < u + 2)).any() else np.nan for u in e])
        assert len(set(sh)) == 1
        t_, v_ = np.concatenate(T), np.concatenate(V)
        f = np.isfinite(v_)
        c = density(t_[f] / 5, np.log10(v_[f]) * 5)
        ax = axs[0, j]
        o = np.argsort(c)
        ax.scatter(t_[f][o], v_[f][o], c=c[o], cmap="turbo", s=3.5, lw=0, rasterized=True)
        e = np.arange(0, t_.max(), 2)
        ax.plot(e + 1, [np.percentile(v_[f][(t_[f] >= u) & (t_[f] < u + 2)], 99) for u in e], "-o", color="black", ms=2.3, mfc="white", mew=.7, lw=1, label="99th percentile (2 s bins)")
        for y, s_ in ((150, ":"), (300, "--")):
            ax.axhline(y, color=INK, ls=s_, lw=.8)
        ax.set(yscale="log", title=t)
        n = min(map(len, B))
        b = np.array([x[:n] for x in B])
        bx = axs[1, j]
        bx.fill_between(e[:n] + 1, np.nanmin(b, 0), np.nanmax(b, 0), color=BLUE, alpha=.25, lw=0)
        bx.plot(e[:n] + 1, np.nanmean(b, 0), color=BLUE)
        bx.set(xlabel="time since start of load (s)", ylim=(-5, 105))
        for x in (ax, bx):
            x.axvline(sh[0], color=RED, ls="--", lw=1.2)
            x.grid(True)
        ax.text(sh[0] + .6, ax.get_ylim()[0] * 1.25, "limit 8 → 2", color=RED, fontsize=6.5)
    axs[0, 0].set_ylabel("interactive latency (ms)")
    axs[1, 0].set_ylabel("within\n300 ms (%)")
    axs[0, 0].legend(loc="upper left")
    letter(fig, .04, "b", .96)
    save(fig, "fig5b")


def fig5c():
    fig, ax = plt.subplots(figsize=(2.9, 2.0))
    for e, f, c, true, lab in (("e12", "e12_knee", BLUE, 10, "PostgreSQL server, limit 10"), ("e15", "e15_knee", ORANGE, 6, "web service, limit 6")):
        S = []
        for r in range(5):
            q = rows(R / f"{e}/reps/rep{r}/{f}.csv")
            x, y = (np.array([float(k[z]) for k in q]) for z in ("cap", "x_rps"))
            S.append(y / y.max())
            ax.plot(x, S[-1], color=c, lw=.6, alpha=.45)
        ax.plot(x, np.mean(S, 0), "-o", color=c, ms=3.5, lw=1.5, mec="white", mew=.5, label=lab)
        ax.axvline(true, color=c, ls="--", lw=1)
    ax.plot(8, .06, "^", color=RED, ms=8, label="settled cap (all 10 runs)")
    ax.axhline(.65, color=GREY, ls=":", lw=.9)
    ax.text(16, .66, "$\\theta$", fontsize=7, va="bottom", ha="right")
    ax.set(xticks=range(0, 17, 2), xlabel="admission cap", ylabel="throughput / maximum", ylim=(0, 1.06), xlim=(0, 16.5), title="Undisclosed limits")
    ax.grid(True)
    ax.legend(loc="lower right", bbox_to_anchor=(1, .1), fontsize=5.8)
    letter(fig, -.02, "c", .98)
    save(fig, "fig5c")


# ------------------------------------------------------------------ Fig. 6
def fig6a():
    S = []
    for suite, run in (("light", "light"), ("heavy", "heavy")):
        for p in sorted((R / f"e18/recordings/{run}").glob("*.jsonl")):
            S.append((suite, jl(p)))
    S.sort(key=lambda s: (s[0] == "light", s[1][0]["task"], s[1][0]["rep"]))
    fig = plt.figure(figsize=(5.6, 3.6))
    gs = fig.add_gridspec(1, 4, width_ratios=[9, .35, 1.5, 1.5], wspace=.06)
    ax, ac, an, ab = (fig.add_subplot(gs[k]) for k in range(4))
    col = {"postgres": RED, "fs": GREEN}
    ticks, labs = [], []
    for y, (suite, ev) in enumerate(S):
        end = ev[-1]
        ax.barh(y, end["duration_s"], height=.75, color="#e3e8ee" if suite == "light" else "#f5e6d3", lw=0)
        for e in ev:
            if e["event"] == "tool_call" and e["sent"]:
                ax.barh(y, max(e["latency_s"], .13), left=e["t_start"], height=.75, color=col[e["backend"]], lw=0, zorder=3)
                if e["is_error"]:
                    ax.plot(e["t_start"], y, "x", color="black", ms=2.8, mew=.8, zorder=4)
        ac.add_patch(Rectangle((0, y - .5), 1, 1, color="#4c9a5f" if end["correct"] else "#c9c9c9", ec="white", lw=.3))
        an.barh(y, end["tool_calls"], height=.75, color="#5b9bd0")
        db = sum(e["latency_s"] for e in ev if e["event"] == "tool_call") / end["duration_s"] * 100
        ab.barh(y, db, height=.75, color=PURPLE, alpha=.7)
        if ev[0]["rep"] == 1:
            ticks.append(y)
            labs.append(ev[0]["task"].replace("_", " "))
    for x in (ax, ac, an, ab):
        x.set_ylim(-.6, len(S) - .4)
        x.axhline(23.5, color=INK, lw=1)
    ax.set_yticks(ticks, labs)
    ax.set(xlabel="time in session (s)", xlim=(0, 24), title="54 recorded sessions")
    ax.grid(True, axis="x")
    ax.text(23.7, 22.6, "heavy suite", ha="right", va="top", fontweight="bold", fontsize=7)
    ax.text(23.7, 24.2, "light suite", ha="right", va="bottom", fontweight="bold", fontsize=7)
    ac.set(xticks=[], yticks=[], xlim=(0, 1))
    ac.set_title("correct", rotation=60, fontsize=6, fontweight="normal", ha="left")
    an.set(yticks=[], xlabel="tool calls")
    ab.set(yticks=[], xlabel="time in\ntools (%)")
    for x in (an, ab):
        x.grid(True, axis="x")
    h = [Patch(color="#e3e8ee", label="model thinking (light)"), Patch(color="#f5e6d3", label="model thinking (heavy)"), Patch(color=RED, label="database call"),
         Patch(color=GREEN, label="file call"), plt.Line2D([], [], ls="", marker="x", color="black", ms=4, label="failed call"),
         Patch(color="#4c9a5f", label="correct answer"), Patch(color="#c9c9c9", label="wrong answer")]
    fig.legend(handles=h, ncol=4, loc="lower center", bbox_to_anchor=(.5, -.14))
    letter(fig, -.03, "a", .95)
    save(fig, "fig6a")


def replay():
    d = defaultdict(list)
    for p in sorted(glob.glob(str(R / "e18/replay/*_n*_r*.jsonl"))):
        pop, n, _ = Path(p).stem.split("_")
        d[pop, int(n[1:])].append([x for x in jl(p) if x["backend"] == "postgres" and 15 <= x["t"] < 60])
    return d


def fig6b():
    d = replay()
    ns = [10, 40, 80, 160, 320]
    rng = np.random.default_rng(5)
    fig = plt.figure(figsize=(5.6, 2.45))
    gs = fig.add_gridspec(1, 3, width_ratios=[4.3, 4.3, 1.1], wspace=.07)
    a0 = None
    for j, (kind, t) in enumerate((("light", "Light agents' database calls"), ("heavy", "Heavy agents' database calls"))):
        ax = fig.add_subplot(gs[j], sharey=a0)
        a0 = a0 or ax
        V = [np.array([x["latency_ms"] for run in d["mixed", n] for x in run if x["kind"] == kind]) for n in ns]
        x = np.concatenate([np.full(len(v), k) + rng.uniform(-.3, .3, len(v)) for k, v in enumerate(V)])
        y = np.concatenate(V)
        c = np.concatenate([density(x[np.round(x) == k], np.log10(v)) for k, v in enumerate(V)])
        o = np.argsort(c)
        sc = ax.scatter(x[o], y[o], c=c[o], cmap="turbo", s=3.5, lw=0, rasterized=True)
        for f, col, lab in ((99, RED, "99th percentile"), (50, "black", "median")):
            m = np.array([[np.percentile([z["latency_ms"] for z in run if z["kind"] == kind], f) for run in d["mixed", n]] for n in ns])
            ax.fill_between(range(5), m.min(1), m.max(1), color=col, alpha=.15, lw=0)
            ax.plot(range(5), m.mean(1), "-o", color=col, mfc="white", ms=3.5, label=lab)
        ax.axhline(150, color=INK, ls="--", lw=.9)
        for k, v in enumerate(V):
            ax.text(k, 45000, f"{100 * np.mean(v <= 150):.0f}%", ha="center", fontsize=6.5, fontweight="bold", color=BLUE)
        ax.set(yscale="log", ylim=(1, 90000), xticks=range(5), xticklabels=ns, xlabel="mixed population (agents)", title=t)
        ax.grid(True)
        if j:
            ax.tick_params(labelleft=False)
            cb = fig.colorbar(sc, cax=ax.inset_axes([.6, .13, .3, .035]), orientation="horizontal", ticks=[c.min(), 1])
            cb.ax.set_xticklabels(["low", "high"], fontsize=5.5)
            cb.ax.set_title("point density", fontsize=5.5, fontweight="normal", pad=2)
        else:
            ax.set_ylabel("latency (ms)")
            ax.legend(loc="upper left", bbox_to_anchor=(0, .9))
    ax = fig.add_subplot(gs[2], sharey=a0)
    v = np.array([x["latency_ms"] for run in d["light", 320] for x in run])
    x = rng.uniform(-.3, .3, len(v))
    c = density(x, np.log10(v))
    ax.scatter(x, v, c=c, cmap="turbo", s=3.5, lw=0, rasterized=True)
    ax.axhline(150, color=INK, ls="--", lw=.9)
    ax.text(0, 45000, f"{100 * np.mean(v <= 150):.0f}%", ha="center", fontsize=6.5, fontweight="bold", color=BLUE)
    ax.set(xticks=[0], xticklabels=["320"], xlim=(-.6, .6), xlabel="light only", title="Control")
    ax.tick_params(labelleft=False)
    ax.grid(True)
    letter(fig, .04, "b", .99)
    save(fig, "fig6b")


def fig6c():
    d = replay()
    ns = [10, 40, 80, 160, 320]
    fig, axs = plt.subplots(2, 1, figsize=(2.9, 2.4), sharex=True, height_ratios=[1.15, 1], gridspec_kw={"hspace": .12})
    M = np.array([[100 * np.mean([x["latency_ms"] <= 150 for x in run if x["kind"] == "light"]) for n in ns for run in [d["mixed", n][r]]] for r in range(3)])
    im = axs[0].imshow(M, aspect="auto", cmap="YlGnBu", vmin=0, vmax=100)
    for r in range(3):
        for k in range(5):
            axs[0].text(k, r, f"{M[r, k]:.0f}", ha="center", va="center", fontsize=7, color="white" if M[r, k] > 55 else INK)
    axs[0].set(yticks=range(3), yticklabels=["run 1", "run 2", "run 3"], title="Light calls within 150 ms (%)")
    for k in range(1, 5):
        axs[0].axvline(k - .5, color="white", lw=1.2)
    for k in (.5, 1.5):
        axs[0].axhline(k, color="white", lw=1.2)
    for kind, c, m in (("heavy", RED, "s"), ("light", BLUE, "o")):
        v = np.array([[sum(x["kind"] == kind for x in run) / 45 for run in d["mixed", n]] for n in ns])
        axs[1].plot(range(5), v.mean(1), "-" + m, color=c, ms=3.5, label=f"{kind} agents")
        axs[1].fill_between(range(5), v.min(1), v.max(1), color=c, alpha=.2, lw=0)
    axs[1].set(xticks=range(5), xticklabels=ns, xlabel="mixed population (agents)", ylabel="database calls / s", ylim=(0, 16))
    axs[1].grid(True)
    axs[1].legend(loc="upper left")
    letter(fig, -.03, "c", .98)
    save(fig, "fig6c")


# ------------------------------------------------------------------ Fig. 7 (E19)
E19 = [("none", "No QoS", GREY), ("cap8_equal", "Cap 8, equal", "#c9a227"), ("cap8_tiered", "Cap 8, tiered", GREEN),
       ("cap4_tiered", "Cap 4, tiered", PURPLE), ("grad_tiered", "Gradient, tiered", ORANGE), ("qpc_tiered", "QPC, tiered", BLUE)]
QOS = R / "e19"


def by_cap(n, r):
    """Seconds spent and database calls completed by each kind of agent at each cap of a QPC run."""
    meta = json.loads((QOS / f"qpc_tiered_n{n}_r{r}.meta.json").read_text())
    path = [(d["ts"] - meta["t_start"], d["applied"]["caps"]["postgres"])
            for d in jl(QOS / f"qpc_tiered_n{n}_r{r}.controller.jsonl") if "postgres" in d.get("applied", {}).get("caps", {})]
    done = [(x["t"] + x["latency_ms"] / 1000, x["kind"]) for x in jl(QOS / f"qpc_tiered_n{n}_r{r}.jsonl") if x["backend"] == "postgres"]
    out = defaultdict(lambda: [0., 0, 0])
    for (a, cap), (b, _) in zip(path, path[1:]):
        b = min(b, 60)
        if b > a:
            out[cap][0] += b - a
            for i, k in enumerate(("light", "heavy")):
                out[cap][1 + i] += sum(a <= t < b and kk == k for t, kk in done)
    return path, out


def fig7a():
    S = json.loads((QOS / "summary.json").read_text())["cells"]
    fig, axs = plt.subplots(1, 4, figsize=(5.6, 1.75), sharey=True, width_ratios=[1, 1.35, 1, 1.1], gridspec_kw={"wspace": .1})
    for ax, (n, key, t, lab, lim) in zip(axs, ((80, "light_slo", "80 agents", "light in 150 ms (%)", (-5, 108)),
                                          (160, "light_slo", "160 agents (primary)", "light in 150 ms (%)", (-5, 108)),
                                          (320, "light_slo", "320 agents", "light in 150 ms (%)", (-5, 108)),
                                          (160, "heavy_done", "160 agents", "heavy calls done / s", (0, 15.5)))):
        for k, (p, name, col) in enumerate(E19):
            cell = S.get(f"{n}/steady/{p}")
            y = len(E19) - 1 - k
            if cell is None:
                ax.text(np.mean(lim), y, "not run", ha="center", va="center", fontsize=5.5, color="#999999", style="italic")
                continue
            v = cell[key]
            m, h = ci(v)
            lo, hi = max(lim[0], m - h), min(lim[1], m + h)
            ax.plot([lo, hi], [y, y], color=col, lw=1.6, alpha=.5, solid_capstyle="butt")
            ax.scatter(v, y + np.linspace(-.22, .22, len(v)), s=9, color=col, alpha=.75, lw=0, zorder=3)
            ax.plot([m, m], [y - .33, y + .33], color=INK, lw=1.5, zorder=4)
        ax.set(xlim=lim, ylim=(-.6, len(E19) - .4), yticks=range(len(E19)), yticklabels=[e[1] for e in E19][::-1], xlabel=lab)
        ax.set_title(t, fontsize=7.5)
        ax.grid(True, axis="x")
    letter(fig, -.07, "a", 1.0)
    save(fig, "fig7a")


def fig7b():
    fig, axs = plt.subplots(2, 1, figsize=(2.9, 2.75), height_ratios=[1, 1.05], gridspec_kw={"hspace": .62})
    for n, reps, col in ((80, 3, ORANGE), (160, 5, BLUE)):
        for r in range(reps):
            path, _ = by_cap(n, r)
            t, c = zip(*[(a, b) for a, b in path if a < 60])
            axs[0].step(t, np.array(c) * (1 + .035 * (r - 2) + (.06 if n == 80 else 0)), where="post", color=col, lw=1, alpha=.8,
                        label=f"{n} agents" if r == 0 else None)
    axs[0].axhline(10, color=INK, ls="--", lw=.9)
    axs[0].text(59, 11, "pool: 10", ha="right", fontsize=6)
    axs[0].axvspan(0, 18, color="#eeeeee", lw=0)
    axs[0].set(yscale="log", yticks=[1, 2, 8, 32], yticklabels=[1, 2, 8, 32], ylim=(.8, 42), xlim=(0, 60), xlabel="time (s)", ylabel="cap")
    axs[0].minorticks_off()
    axs[0].legend(loc="upper right", bbox_to_anchor=(1, 1.02), ncols=2)
    axs[0].grid(True)
    tot = defaultdict(lambda: np.zeros(3))
    for r in range(5):
        for cap, v in by_cap(160, r)[1].items():
            tot[cap] += v
    caps = [32, 8, 2, 1]
    L, H = (np.array([tot[c][i] / tot[c][0] for c in caps]) for i in (1, 2))
    print("   fig7b calls/s by cap", caps, "light", L.round(1), "heavy", H.round(1), "seconds", [round(tot[c][0]) for c in caps])
    axs[1].bar(range(4), H, color=RED, width=.6, label="heavy calls")
    axs[1].bar(range(4), L, bottom=H, color=BLUE, width=.6, label="light calls")
    for k in range(4):
        axs[1].text(k, H[k] / 2, f"{H[k]:.1f}", ha="center", va="center", color="white", fontsize=6.5)
        axs[1].text(k, H[k] + L[k] / 2, f"{L[k]:.1f}", ha="center", va="center", color="white", fontsize=6.5)
        axs[1].text(k, H[k] + L[k] + .5, f"{H[k] + L[k]:.1f}", ha="center", fontsize=6.5, fontweight="bold")
    axs[1].set(xticks=range(4), xticklabels=caps, xlabel="cap in force (160 agents)", ylabel="completed calls / s", ylim=(0, 30))
    axs[1].legend(loc="upper right")
    axs[1].grid(True, axis="y")
    letter(fig, -.04, "b", .97)
    save(fig, "fig7b")


# ------------------------------------------------------------------ Fig. 8 (E21)
E21 = [("none", "No QoS", GREY), ("cap8_tiered", "Cap 8", GREEN), ("grad_tiered", "Gradient", ORANGE),
       ("qpc_tiered", "QPC", BLUE), ("guard_tiered", "Guarded probe", RED)]
Q21 = R / "e21/qwen"


def fig8a():
    S = json.loads((Q21 / "summary.json").read_text())["cells"]
    fig, axs = plt.subplots(1, 3, figsize=(5.2, 1.55), sharey=True, gridspec_kw={"wspace": .1})
    for ax, (n, key, t, lab, lim) in zip(axs, ((80, "light_slo", "80 agents", "light in 150 ms (%)", (-5, 108)),
                                          (160, "light_slo", "160 agents (primary)", "light in 150 ms (%)", (-5, 108)),
                                          (160, "heavy_done", "160 agents", "heavy calls done / s", (0, 16.5)))):
        for k, (p, name, col) in enumerate(E21):
            v, y = S[f"{n}/steady/{p}"][key], len(E21) - 1 - k
            m, h = ci(v)
            ax.plot([max(lim[0], m - h), min(lim[1], m + h)], [y, y], color=col, lw=1.6, alpha=.5, solid_capstyle="butt")
            ax.scatter(v, y + np.linspace(-.22, .22, len(v)), s=9, color=col, alpha=.75, lw=0, zorder=3)
            ax.plot([m, m], [y - .33, y + .33], color=INK, lw=1.5, zorder=4)
        ax.set(xlim=lim, ylim=(-.6, len(E21) - .4), yticks=range(len(E21)), yticklabels=[e[1] for e in E21][::-1], xlabel=lab)
        ax.set_title(t, fontsize=7.5)
        ax.grid(True, axis="x")
    letter(fig, -.07, "a", 1.0)
    save(fig, "fig8a")


def guarded(r):
    """Cap path and probe phases of one guarded run at 160 agents, in seconds since the run began."""
    t0 = json.loads((Q21 / f"guard_tiered_n160_r{r}.meta.json").read_text())["t_start"]
    L = jl(Q21 / f"guard_tiered_n160_r{r}.controller.jsonl")
    return ([(d["ts"] - t0, d["applied"]["caps"]["postgres"]) for d in L if "postgres" in d.get("applied", {}).get("caps", {})],
            [(d["ts"] - t0, d["phase"]) for d in L if d.get("backend") == "postgres"])


def fig8b():
    fig, axs = plt.subplots(2, 1, figsize=(2.9, 2.75), height_ratios=[1.15, 1], gridspec_kw={"hspace": .62})
    hit = {"holding": [], "testing": []}
    for r in range(6):
        path, phases = guarded(r)
        t, c = zip(*path)
        axs[0].step(t, np.array(c) * (1 + .035 * (r - 2.5)), where="post", color=RED, lw=1, alpha=.65)
        got = {"holding": [], "testing": []}
        for x in jl(Q21 / f"guard_tiered_n160_r{r}.jsonl"):
            if x["kind"] == "light" and x["backend"] == "postgres" and 80 <= x["t"] < 180:
                ph = [p for a, p in phases if a <= x["t"]]
                got["holding" if ph[-1] == "settled" else "testing"].append(x["latency_ms"] <= 150)
        for k in hit:
            hit[k].append(100 * np.mean(got[k]))
    axs[0].axhline(10, color=INK, ls="--", lw=.9)
    axs[0].text(178, 11, "pool: 10", ha="right", fontsize=6)
    axs[0].axvspan(0, 80, color="#eeeeee", lw=0)
    axs[0].set(yscale="log", yticks=[1, 2, 4, 8, 16, 32], yticklabels=[1, 2, 4, 8, 16, 32], ylim=(.8, 42), xlim=(0, 180),
               xlabel="time (s)", ylabel="cap")
    axs[0].minorticks_off()
    axs[0].grid(True)
    fixed = json.loads((Q21 / "summary.json").read_text())["cells"]["160/steady/cap8_tiered"]["light_slo"]
    for k, (v, col) in enumerate(((fixed, GREEN), (hit["holding"], RED), (hit["testing"], "#e79a9a"))):
        m, h = ci(v)
        print("   fig8b", k, round(m, 1), round(h, 1))
        axs[1].bar(k, m, color=col, width=.55, alpha=.75)
        axs[1].plot([k, k], [m - h, m + h], color=INK, lw=1)
        axs[1].scatter(k + np.linspace(-.15, .15, len(v)), v, s=8, color=INK, lw=0, zorder=3)
    axs[1].set(xticks=range(3), xticklabels=["fixed cap 8", "guarded,\nholding its cap", "guarded,\ntesting another"],
               ylabel="light in 150 ms (%)", ylim=(0, 105))
    axs[1].grid(True, axis="y")
    letter(fig, -.04, "b", .97)
    save(fig, "fig8b")


# ------------------------------------------------------------------ Fig. 9 (E20)
def fig9():
    d = R / "e20/qwen"
    fig, axs = plt.subplots(2, 1, figsize=(2.9, 2.6), height_ratios=[1.4, 1], gridspec_kw={"hspace": .62})
    pol = (("none", "No QoS", GREY), ("netflix_tiered", "Netflix", PURPLE), ("guard_tiered", "Guarded probe", RED))
    for p, name, col in pol[1:]:
        for r in range(5):
            t0 = json.loads((d / f"{p}_n160_r{r}.meta.json").read_text())["t_start"]
            L = [x for x in jl(d / f"{p}_n160_r{r}.controller.jsonl") if "postgres" in x.get("applied", {}).get("caps", {})]
            t, c = [0.] + [x["ts"] - t0 for x in L] + [300.], [32] + [x["applied"]["caps"]["postgres"] for x in L]
            axs[0].step(t, np.array(c + c[-1:]) * (1 + .03 * (r - 2)), where="post", color=col, lw=.9, alpha=.65,
                        label=name if r == 0 else None)
    axs[0].axhline(10, color=INK, ls="--", lw=.9)
    axs[0].set(yscale="log", yticks=[1, 2, 4, 8, 16, 32], yticklabels=[1, 2, 4, 8, 16, 32], ylim=(.8, 42), xlim=(0, 300),
               xlabel="time (s)", ylabel="cap")
    axs[0].minorticks_off()
    axs[0].grid(True)
    axs[0].legend(loc="lower center", bbox_to_anchor=(.5, 1.0), ncol=2, fontsize=6.5, frameon=False)
    cells = json.loads((d / "summary.json").read_text())["cells"]
    for k, (p, _, col) in enumerate(pol):
        v = cells[f"160/full/{p}"]["light_slo"]
        m, h = ci(v)
        print("   fig9", p, round(m, 1), round(h, 1))
        axs[1].plot([m - h, m + h], [2 - k] * 2, color=col, lw=2, alpha=.5)
        axs[1].scatter(v, 2 - k + np.linspace(-.15, .15, len(v)), s=9, color=col, lw=0, zorder=3)
        axs[1].plot([m, m], [1.7 - k, 2.3 - k], color=INK, lw=1.4, zorder=4)
    axs[1].set(yticks=range(3), yticklabels=[p[1] for p in pol][::-1], ylim=(-.6, 2.6), xlim=(0, 100), xlabel="light in 150 ms (%), whole run")
    axs[1].grid(True, axis="x")
    save(fig, "fig9")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for f in (fig1, fig2a, fig2b, fig3a, fig3b, fig4a, fig4b, fig4c, fig5a, fig5b, fig5c, fig6a, fig6b, fig6c, fig7a, fig7b, fig8a, fig8b, fig9):
        f()
        print(f.__name__, flush=True)
