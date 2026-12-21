"""
Per-component latency decomposer (CN5) + trace sink.

Captures per-stage nanosecond timings for every request so we can produce the
serialization / queue / backend-exec / parse breakdown (plan figure F2) and feed the
online estimator (C-D). The slice writes newline-delimited JSON; Phase 1 swaps to
Parquet for the analysis pipeline.
"""
from __future__ import annotations

import json
import os
import threading
from dataclasses import asdict, dataclass


@dataclass
class Sample:
    ts_ns: int
    tier: str
    tool: str
    cost_class: str
    effect_class: str
    backend_id: str
    serialize_ms: float    # parse incoming JSON-RPC
    queue_ms: float        # time in scheduler before dispatch (0 in pass-through slice)
    exec_ms: float         # forward + backend execution (proxy-measured)
    server_exec_ms: float  # backend-reported execution (for RTT decomposition)
    parse_ms: float        # parse response
    proxy_overhead_ms: float
    total_ms: float
    ok: bool
    # MCP protocol context (additive; legacy rows carry era="legacy" and nulls).
    protocol_era: str = "legacy"
    protocol_version: str | None = None
    trace_id: str | None = None          # W3C traceparent trace-id (observability, not a task)
    parent_span_id: str | None = None    # the caller's span id
    reported_client: str | None = None   # self-reported clientInfo.name — not authenticated
    in_flight: int | None = None         # calls at the backend when this one was admitted, itself included


class TraceWriter:
    """Thread/async-safe append-only JSONL writer."""

    def __init__(self, path: str | None = None) -> None:
        self.path = path or os.environ.get("MCP_TRACE_PATH", "results/scratch/proxy_trace.jsonl")
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        self._lock = threading.Lock()
        self._fh = open(self.path, "a", buffering=1)

    def write(self, sample: Sample) -> None:
        line = json.dumps(asdict(sample), separators=(",", ":"))
        with self._lock:
            self._fh.write(line + "\n")

    def close(self) -> None:
        with self._lock:
            self._fh.close()
