"""Stage A — EXPLORATORY checks (NOT pre-registered). Written after the GO-1 analysis was run,
to interpret it. Nothing here gates anything.

  1. Manipulation check: did A4's background load actually slow the signaled tool?
  2. Did agents' actions change at all between A1 and A4 (same seed, same questions)?
  3. How many agents waited on every busy decision?
  4. Floor check: baseline (A2) use of the signaled tool, by its quality.
  5. What agents did instead under the busy signal (wait vs switch), by signaled quality.

    python -m experiments.pilot.stage_a_exploratory   # -> results/pilot/stage_a_exploratory.md
"""
from __future__ import annotations

import os
import statistics

from experiments.pilot.analysis import OUT, load


def _median(xs):
    return round(statistics.median(xs), 1) if xs else None


def explore(rows: list[dict]) -> dict:
    agents = sorted({r["agent"] for r in rows})
    by = {(a, c): [r for r in rows if r["agent"] == a and r["cell"] == c]
          for a in agents for c in ("A1", "A2", "A3", "A4")}
    sig_q = {a: by[(a, "A1")][0]["signaled_quality"] for a in agents}

    manip = {c: {q: _median([r["wall_ms"] for r in rows if r["cell"] == c and r.get("chose_signaled")
                             and r["signaled_quality"] == q])
                 for q in ("primary", "replica")} for c in ("A1", "A4")}
    identical = sum([r["action"] for r in by[(a, "A1")]] == [r["action"] for r in by[(a, "A4")]]
                    for a in agents)
    all_wait = [a for a in agents if all(r["action"] == "wait" for r in by[(a, "A3")])]
    floor = {}
    for q in ("primary", "replica"):
        rs = [r for a in agents if sig_q[a] == q for r in by[(a, "A2")]]
        floor[q] = round(sum(bool(r["chose_signaled"]) for r in rs) / len(rs), 3) if rs else None
    busy_response = {}
    for q in ("primary", "replica"):
        rs = [r for a in agents if sig_q[a] == q for r in by[(a, "A3")]]
        n = len(rs) or 1
        busy_response[q] = {"n": len(rs),
                            "chose_signaled": round(sum(bool(r["chose_signaled"]) for r in rs) / n, 3),
                            "switched": round(sum(r["action"] in ("A", "B") and not r["chose_signaled"]
                                                  for r in rs) / n, 3),
                            "wait": round(sum(r["action"] == "wait" for r in rs) / n, 3)}
    return {"manipulation_wall_ms_median_signaled_tool": manip,
            "agents_with_identical_A1_A4_actions": identical, "n_agents": len(agents),
            "agents_all_wait_under_busy": all_wait,
            "all_wait_signaled_quality": sorted({sig_q[a] for a in all_wait}),
            "baseline_A2_share_signaled_by_quality": floor,
            "busy_response_by_signaled_quality": busy_response}


def main() -> None:
    e = explore(load())
    m = e["manipulation_wall_ms_median_signaled_tool"]
    lines = ["# Stage A — exploratory checks (NOT pre-registered)", "",
             "_Run after the pre-registered GO-1 analysis, to interpret it. Nothing here gates._", "",
             f"1. **A4 manipulation:** median work-unit wall on the signaled tool, A1 "
             f"{m['A1']['primary']} ms vs A4 {m['A4']['primary']} ms (signaled = primary). "
             "Signaled-replica agents never used that tool in A1/A4.",
             f"2. **A1 vs A4 actions identical** for {e['agents_with_identical_A1_A4_actions']}/{e['n_agents']} agents.",
             f"3. **Waited on all 10 busy decisions:** {len(e['agents_all_wait_under_busy'])} agents "
             f"{e['agents_all_wait_under_busy']} (signaled quality: {e['all_wait_signaled_quality']}).",
             f"4. **Floor:** baseline (A2) use of the signaled tool — "
             + ", ".join(f"{q}: {v:.0%}" for q, v in e["baseline_A2_share_signaled_by_quality"].items()) + ".",
             "5. **Response to busy (A3), by signaled quality:**", "",
             "| Signaled tool | Decisions | Chose signaled | Switched | Waited |", "|---|--:|--:|--:|--:|"]
    for q, b in e["busy_response_by_signaled_quality"].items():
        lines.append(f"| {q} | {b['n']} | {b['chose_signaled']:.0%} | {b['switched']:.0%} | {b['wait']:.0%} |")
    md = "\n".join(lines) + "\n"
    with open(os.path.join(OUT, "stage_a_exploratory.md"), "w") as fh:
        fh.write(md)
    print(md)


if __name__ == "__main__":
    main()
