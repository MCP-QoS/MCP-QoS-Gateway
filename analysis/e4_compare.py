"""
E4 baseline-vs-QoS comparison (plan figure F4 / Phase-2 headline).

Reads the two CSVs written by `experiments.e4_qos_compare` (baseline = QOS_ENABLED=0,
qos = QOS_ENABLED=1) and emits a per-tier p50/p95/p99 + SLO-compliance table plus the
headline deltas as Markdown. The point: the README's Phase-2 numbers are *generated from
saved data*, not hand-typed — close the reproducibility hole where the headline lived only
in a terminal.

    python -m analysis.e4_compare                                   # defaults below
    python -m analysis.e4_compare --baseline results/e04/e4_baseline.csv --qos results/e04/e4_qos.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import os

from experiments.e4_qos_compare import SLO, TARGET_COMPLIANCE
from load_generator.runner import _percentile

TIERS = ("interactive", "batch", "background")


def _load(path: str) -> list[tuple[str, float, bool]]:
    rows: list[tuple[str, float, bool]] = []
    with open(path) as fh:
        for r in csv.DictReader(fh):
            rows.append((r["tier"], float(r["latency_ms"]), r["ok"] in ("True", "true", "1")))
    return rows


def _load_trace(path: str) -> list[dict]:
    return [json.loads(l) for l in open(path) if l.strip()]


def _trace_diagnostic(baseline_trace: str, qos_trace: str,
                      client_qos_interactive_p99: float | None = None) -> None:
    """Proxy-side decomposition: shows where WFQ + admission act, and compares the proxy-side
    interactive p99 against the client-side headline to flag (or clear) the load-gen artifact."""
    if not (os.path.exists(baseline_trace) and os.path.exists(qos_trace)):
        print("\n_(proxy-side traces not found — skipping decomposition diagnostic)_")
        return
    bt, qt = _load_trace(baseline_trace), _load_trace(qos_trace)
    print("\n### Diagnostic — proxy-side decomposition (where WFQ + admission act)\n")
    print("| tier | base total p99 | qos total p99 | qos queue p99 |")
    print("|---|--:|--:|--:|")
    proxy_qos_inter_p99: float | None = None
    for tier in TIERS:
        bl = [x["total_ms"] for x in bt if x["tier"] == tier]
        ql = [x["total_ms"] for x in qt if x["tier"] == tier]
        qq = [x["queue_ms"] for x in qt if x["tier"] == tier]
        if not bl or not ql:
            continue
        if tier == "interactive":
            proxy_qos_inter_p99 = _percentile(ql, 99)
        print(f"| {tier} | {_percentile(bl,99):.0f} ms | {_percentile(ql,99):.0f} ms | {_percentile(qq,99):.0f} ms |")

    # Adaptive verdict: does the client-side headline track the proxy-side gain, or is it
    # swamped by single-process load-generator contention?
    if client_qos_interactive_p99 is not None and proxy_qos_inter_p99:
        gap = client_qos_interactive_p99 - proxy_qos_inter_p99
        if client_qos_interactive_p99 > 2 * proxy_qos_inter_p99 + 50:
            print(f"\nWFQ holds interactive's proxy queue near 0, but the client-side headline "
                  f"(interactive qos p99 {client_qos_interactive_p99:.0f} ms) is ~{gap:.0f} ms above the "
                  f"proxy-side total ({proxy_qos_inter_p99:.0f} ms): single-process load-generator "
                  f"contention common to both modes is masking the gain. Re-run with --multiprocess.")
        else:
            print(f"\nClient-side end-to-end (interactive qos p99 {client_qos_interactive_p99:.0f} ms) "
                  f"tracks the proxy-side total ({proxy_qos_inter_p99:.0f} ms, gap {gap:.0f} ms): the load "
                  f"generator is not the bottleneck, so the proxy-side QoS gain shows through end-to-end.")
    else:
        print("\nWFQ holds interactive's proxy queue near 0 and shifts it to batch/background.")


def _stats(rows: list[tuple[str, float, bool]], tier: str) -> dict | None:
    lat = [x for t, x, _ in rows if t == tier]
    if not lat:
        return None
    n = len(lat)
    tau = SLO[tier]
    out = {"n": n, "p50": _percentile(lat, 50), "p95": _percentile(lat, 95),
           "p99": _percentile(lat, 99), "tau": tau}
    if tau is not None:
        within = sum(1 for x in lat if x <= tau) / n
        out["compliance"] = within * 100
        out["pass"] = within >= TARGET_COMPLIANCE[tier]
    return out


def _comp_str(s: dict) -> str:
    if s.get("tau") is None:
        return "best-effort"
    return f"{s['compliance']:.1f}% {'PASS' if s['pass'] else 'FAIL'}"


def main() -> None:
    p = argparse.ArgumentParser(description="E4 baseline-vs-QoS table generator")
    p.add_argument("--baseline", default="results/e04/e4_baseline.csv")
    p.add_argument("--qos", default="results/e04/e4_qos.csv")
    p.add_argument("--baseline-trace", default="results/e04/trace_baseline.jsonl")
    p.add_argument("--qos-trace", default="results/e04/trace_qos.jsonl")
    args = p.parse_args()

    for path in (args.baseline, args.qos):
        if not os.path.exists(path):
            raise SystemExit(f"missing {path} — run experiments.e4_qos_compare with that --label first")

    base, qos = _load(args.baseline), _load(args.qos)

    print("\n### E4 — interactive-SLO protection under the cliff (client-side end-to-end latency)\n")
    print("| tier | base p50 | base p95 | base p99 | base SLO | qos p50 | qos p95 | qos p99 | qos SLO |")
    print("|---|--:|--:|--:|---|--:|--:|--:|---|")
    for tier in TIERS:
        b, q = _stats(base, tier), _stats(qos, tier)
        if not b or not q:
            continue
        print(f"| {tier} | {b['p50']:.0f} | {b['p95']:.0f} | {b['p99']:.0f} | {_comp_str(b)} "
              f"| {q['p50']:.0f} | {q['p95']:.0f} | {q['p99']:.0f} | {_comp_str(q)} |")

    # Headline deltas
    bi, qi = _stats(base, "interactive"), _stats(qos, "interactive")
    bb, qb = _stats(base, "batch"), _stats(qos, "batch")
    print("\n**Headline:**")
    if bi and qi:
        factor = f" ({bi['p99'] / qi['p99']:.1f}×)" if qi["p99"] > 0 else ""
        print(f"- interactive p99 **{bi['p99']:.0f} → {qi['p99']:.0f} ms**{factor}; "
              f"compliance {bi['compliance']:.1f}% → {qi['compliance']:.1f}% "
              f"(target {TARGET_COMPLIANCE['interactive']*100:.0f}%)")
    if bb and qb:
        verdict = lambda s: "PASS" if s["pass"] else "FAIL"  # noqa: E731
        print(f"- batch {bb['compliance']:.1f}% {verdict(bb)} → {qb['compliance']:.1f}% {verdict(qb)} "
              f"(target {TARGET_COMPLIANCE['batch']*100:.0f}% @ <= {SLO['batch']:.0f}ms)")
    bg, qg = _stats(base, "background"), _stats(qos, "background")
    if bg and qg:
        print(f"- background absorbs the delay: p99 {bg['p99']:.0f} → {qg['p99']:.0f} ms (best-effort)")

    _trace_diagnostic(args.baseline_trace, args.qos_trace, qi["p99"] if qi else None)


if __name__ == "__main__":
    main()
