"""E17 analysis (docs/22): python -m experiments.e17_analyze > results/e17/summary.md"""
import glob
import json

import numpy as np
from scipy import stats

P = ["qpc_tiered", "qpc_equal", "grad_tiered", "grad_equal", "oracle_tiered"]
DB = {"db_query_simple", "db_query_complex", "write_record"}
D = "results/e17/rep{}/e17_{}_{}"


def ci(v):
    v = np.asarray(v, float)
    return v.mean(), stats.t.ppf(.975, len(v) - 1) * v.std(ddof=1) / len(v) ** .5


def fmt(v, d=1):
    m, h = ci(v)
    return f"{m:.{d}f} ± {h:.{d}f}"


def main():
    R = range(len(glob.glob("results/e17/rep*")))
    M = {(g, p): [json.load(open(D.format(r, g, p) + ".meta.json")) for r in R]
         for g in ("cliff", "mismatch") for p in P}

    def get(g, p, w="steady", k="p99", t="interactive"):
        return np.array([m[w][t][k] for m in M[g, p]]) * (100 if k == "compliance" else 1)
    print(f"# E17 summary ({len(R)} reps; mean ± Student-t 95% CI)\n")
    print("| Regime | Policy | steady p99 | steady SLO % | full p99 | full SLO % | batch SLO % |")
    print("|---|---|---|---|---|---|---|")
    for g, p in M:
        print(f"| {g} | {p} | {fmt(get(g,p))} | {fmt(get(g,p,k='compliance'))} | {fmt(get(g,p,'full'))}"
              f" | {fmt(get(g,p,'full','compliance'))} | {fmt(get(g,p,k='compliance',t='batch'))} |")
    print("\n## Paired contrasts (ms, interactive p99)\n")
    for g in ("mismatch", "cliff"):
        for w in ("steady", "full"):
            for a, b in (("qpc_tiered", "grad_tiered"), ("qpc_equal", "grad_equal"),
                         ("qpc_tiered", "qpc_equal"), ("grad_tiered", "grad_equal"),
                         ("qpc_tiered", "oracle_tiered"), ("grad_tiered", "oracle_tiered")):
                tag = " **PRIMARY**" if (g, w, a, b) == ("mismatch", "steady", "qpc_tiered", "grad_tiered") else ""
                print(f"- {g} {w}: {a} − {b} = {fmt(get(g,a,w)-get(g,b,w))}{tag}")
    print("\n## Steady-window throughput (calls/s)\n")
    print("| Regime | Policy | interactive | batch | background | PostgreSQL tools |")
    print("|---|---|---|---|---|---|")
    thr = {}
    for g, p in M:
        c = {k: [] for k in ("interactive", "batch", "background", "db")}
        for r in R:
            rows = [x.split(",") for x in open(D.format(r, g, p) + ".csv").read().split()[1:]]
            rows = [x for x in rows if float(x[3]) >= M[g, p][r]["warmup_s"]]
            for t in ("interactive", "batch", "background"):
                c[t].append(sum(x[1] == t for x in rows) / M[g, p][r]["duration_s"])
            c["db"].append(sum(x[2] in DB for x in rows) / M[g, p][r]["duration_s"])
        thr[g, p] = c
        print(f"| {g} | {p} | " + " | ".join(fmt(v) for v in c.values()) + " |")
    print("\nPer-rep PostgreSQL calls/s, QPC cliff: " + "; ".join(
        f"{p}: " + ", ".join(f"{v:.0f}" for v in thr["cliff", p]["db"]) for p in P[:2]))
    print("\n## PostgreSQL cap over the steady window (per rep: median [min, max])\n")
    for g in ("cliff", "mismatch"):
        for p in P[:4]:
            o = []
            for r in R:
                L = [json.loads(x) for x in open(D.format(r, g, p) + ".controller.jsonl")]
                c = [(d["applied"]["caps"].get("postgres") if "ts" in d else d["cap"])
                     for d in L if "cap" in d or "applied" in d][-24:-1]
                c = [x for x in c if x is not None]
                o.append(f"{np.median(c):g} [{min(c)}, {max(c)}]")
            print(f"- {g} {p}: " + "; ".join(o))


if __name__ == "__main__":
    main()
