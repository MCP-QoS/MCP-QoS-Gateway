"""
E1 analysis: P50/P95/P99 latency vs concurrent agents (plan figure F1).

Reads CSVs produced by load_generator.runner (named e1_n<N>.csv) from a results dir and
prints/plots the degradation curve. Plotting (matplotlib) is optional; the table always
prints so the slice has zero hard plotting deps.

    python -m analysis.plot_degradation --results results --glob "e1_n*.csv"
"""
from __future__ import annotations

import argparse
import csv
import glob
import os
import re

from analysis.result_paths import result_path


def _percentile(values, q):
    if not values:
        return float("nan")
    s = sorted(values)
    idx = min(len(s) - 1, int(round((q / 100.0) * (len(s) - 1))))
    return s[idx]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--results", default="results")
    p.add_argument("--glob", default="e1_n*.csv")
    args = p.parse_args()

    rows = []
    for path in sorted(glob.glob(result_path(args.results, args.glob))):
        m = re.search(r"n(\d+)", os.path.basename(path))
        n = int(m.group(1)) if m else -1
        lat = []
        with open(path) as fh:
            for r in csv.DictReader(fh):
                lat.append(float(r["latency_ms"]))
        rows.append((n, _percentile(lat, 50), _percentile(lat, 95), _percentile(lat, 99), len(lat)))

    rows.sort()
    print(f"{'N':>5} {'p50':>8} {'p95':>8} {'p99':>8} {'count':>8}")
    for n, p50, p95, p99, c in rows:
        print(f"{n:>5} {p50:>8.1f} {p95:>8.1f} {p99:>8.1f} {c:>8}")

    try:
        import matplotlib.pyplot as plt  # noqa
        ns = [r[0] for r in rows]
        for i, label in enumerate(["p50", "p95", "p99"], start=1):
            plt.plot(ns, [r[i] for r in rows], marker="o", label=label)
        plt.xlabel("concurrent agents (N)"); plt.ylabel("latency (ms)")
        plt.legend(); plt.title("MCP degradation under concurrency (E1/F1)")
        os.makedirs("results/figures", exist_ok=True)
        plt.savefig("results/figures/f1_degradation.png", dpi=150, bbox_inches="tight")
        print("wrote results/figures/f1_degradation.png")
    except ImportError:
        print("(matplotlib not installed — table only)")


if __name__ == "__main__":
    main()
