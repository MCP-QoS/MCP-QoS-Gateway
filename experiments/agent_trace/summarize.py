"""Summarise recorded agent sessions: call rates, think gaps, errors, and backend demand.

    python -m experiments.agent_trace.summarize results/e18/recordings/<run>
"""
from __future__ import annotations

import json
import statistics as st
import sys
from collections import Counter
from pathlib import Path


def load(run: Path) -> list[list[dict]]:
    return [[json.loads(x) for x in p.read_text().splitlines()] for p in sorted(run.glob("*.jsonl"))]


def summarize(sessions: list[list[dict]], pool: int = 10) -> dict:
    calls = [e for s in sessions for e in s if e["event"] == "tool_call" and e["sent"]]
    ends = [s[-1] for s in sessions]
    total = sum(e["duration_s"] for e in ends)
    pg = [c for c in calls if c["backend"] == "postgres"]
    busy = sum(c["latency_s"] for c in pg) / total if total else 0.0
    gaps = [c["gap_s"] for c in calls]
    return {
        "sessions": len(sessions), "answered": sum(e["status"] == "answered" for e in ends),
        "correct": sum(e["correct"] for e in ends), "calls": len(calls),
        "errors": sum(c["is_error"] for c in calls),
        "unsent_calls": sum(e["event"] == "tool_call" and not e["sent"] for s in sessions for e in s),
        "tools": dict(Counter(c["tool"] for c in calls).most_common()),
        "calls_per_session_median": st.median(e["tool_calls"] for e in ends) if ends else None,
        "gap_s_median": st.median(gaps) if gaps else None, "gap_s_max": max(gaps, default=None),
        "pg_latency_ms_median": 1000 * st.median(c["latency_s"] for c in pg) if pg else None,
        "pg_latency_ms_max": 1000 * max((c["latency_s"] for c in pg), default=0),
        "calls_per_s_per_agent": len(calls) / total if total else None,
        # Mean PostgreSQL calls in flight per agent (Little's law), and the number of such
        # always-active agents whose *average* demand equals the pool. Bursts queue earlier.
        "pg_inflight_per_agent": busy,
        "agents_to_fill_pool": pool / busy if busy else None,
    }


if __name__ == "__main__":
    print(json.dumps(summarize(load(Path(sys.argv[1]))), indent=2))
