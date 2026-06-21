"""
Payload-semantic classifier (CN2 / CN4) — Phase 0 baseline version.

Reads the typed JSON-RPC call + the X-Agent-Tier header and returns a Classification
the scheduler/controller can act on. This is the capability an opaque API-layer proxy
(e.g. HiveMind) structurally lacks. Honest scope: in this slice the cost model is a
static per-tool table; Phase 2 replaces it with argument-feature + EWMA prediction and
adds the call-rate fallback for dynamic tiering (CN4).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

# Static effect map (Phase 2: prefer MCP tool annotations where present, else infer).
EFFECT = {
    "file_read": "READ",
    "db_query_simple": "READ",
    "db_query_complex": "READ",
    "slow_api": "EXTERNAL",
    "write_record": "WRITE",
}

# Static cost class (Phase 2: predict from arguments + per-(tool,arg-sig) EWMA).
COST = {
    "file_read": "S",
    "db_query_simple": "M",
    "db_query_complex": "L",
    "slow_api": "L",
    "write_record": "M",
}

# Which shared backend a tool hits (enables backend-aware admission, CN2/CN3).
BACKEND = {
    "file_read": "fs",
    "db_query_simple": "postgres",
    "db_query_complex": "postgres",
    "slow_api": "external_api",
    "write_record": "postgres",
}

VALID_TIERS = {"interactive", "batch", "background"}


@dataclass(frozen=True)
class Classification:
    tier: str
    cost_class: str
    effect_class: str
    backend_id: str
    dedup_key: str | None  # set for idempotent READs; enables single-flight (Phase 2)
    tool: str


def classify(headers: dict, body: dict) -> Classification:
    tier = (headers.get("x-agent-tier") or headers.get("X-Agent-Tier") or "interactive").lower()
    if tier not in VALID_TIERS:
        tier = "interactive"

    params = (body.get("params") or {}) if isinstance(body, dict) else {}
    tool = params.get("name") or "unknown"
    args = params.get("arguments") or {}

    effect = EFFECT.get(tool, "READ")
    cost = COST.get(tool, "M")
    backend = BACKEND.get(tool, "unknown")

    dedup_key = None
    if effect == "READ":
        norm = json.dumps(args, sort_keys=True, separators=(",", ":"))
        dedup_key = hashlib.sha1(f"{tool}:{norm}".encode()).hexdigest()[:16]

    return Classification(
        tier=tier, cost_class=cost, effect_class=effect,
        backend_id=backend, dedup_key=dedup_key, tool=tool,
    )
