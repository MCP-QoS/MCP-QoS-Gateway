"""Where an interactive call waits (RQ1): split the E7 proxy traces into runs, keep the runs that
match a published repetition (results/e07/reps), and decompose mean latency per run.

    python -m experiments.e7_decompose <directory with trace_e7_*.jsonl>  > results/e07/e7_decomposition.json
"""
import csv
import json
import sys
from collections import Counter

import numpy as np


def runs(path, gap_s=5.0):
    rows = sorted((json.loads(x) for x in open(path)), key=lambda r: r["ts_ns"])
    cut = [i for i in range(1, len(rows)) if rows[i]["ts_ns"] - rows[i - 1]["ts_ns"] > gap_s * 1e9]
    return [rows[a:b] for a, b in zip([0, *cut], [*cut, len(rows)])]


def main(d):
    out = {}
    for policy in ("baseline", "qpc"):
        segs = runs(f"{d}/trace_e7_mismatch_{policy}.jsonl")
        T = [[r["total_ms"] for r in s if r["tier"] == "interactive"] for s in segs]
        L = [[float(r["latency_ms"]) for r in csv.DictReader(open(f"results/e07/reps/rep{k}/e7_mismatch_{policy}.csv"))
              if r["tier"] == "interactive"] for k in range(5)]
        q = np.linspace(5, 95, 19)

        def err(t, c):
            if abs(len(t) - len(c)) > 5:
                return np.inf
            return float(np.mean(np.abs(np.percentile(t, q) / np.percentile(c, q) - 1)))
        # the repetitions ran back to back, so they must be one block of five consecutive trace runs
        E = [[err(T[s + k], L[k]) for k in range(5)] for s in range(len(segs) - 4)]
        s0 = int(np.argmin([sum(e) for e in E]))
        assert np.isfinite(sum(E[s0])), f"no consecutive block matches for {policy}"
        out[policy] = []
        for k in range(5):
            I = [r for r in segs[s0 + k] if r["tier"] == "interactive" and r["ok"]]
            m = {f: float(np.mean([r[f] for r in I])) for f in ("total_ms", "queue_ms", "exec_ms", "server_exec_ms")}
            w = m["exec_ms"] - m["server_exec_ms"]
            out[policy].append({"rep": k, "trace_run": s0 + k, "client_calls": len(L[k]), "trace_calls": len(T[s0 + k]),
                                "quantile_error": round(E[s0][k], 4), "total_ms": round(m["total_ms"], 1),
                                "gateway_queue_ms": round(m["queue_ms"], 1), "handler_ms": round(m["server_exec_ms"], 1),
                                "before_handler_ms": round(w, 1), "share": round(w / m["total_ms"], 3)})
        print(policy, "trace runs:", len(segs), dict(Counter(str(r["backend_id"]) for s in segs for r in s)), file=sys.stderr)
    json.dump(out, sys.stdout, indent=1)


if __name__ == "__main__":
    main(sys.argv[1])
