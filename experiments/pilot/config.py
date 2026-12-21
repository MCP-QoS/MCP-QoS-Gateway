"""Pilot configuration.

Two kinds of values, kept apart on purpose:

* PRE-REGISTERED (docs/17 §3.1, §3.3): model, sampling, seeds, signal strings, work-unit
  size. These must not change; tests pin them.
* OPERATING POINTS (docs/17 §8): background load, backend sizes, ports. Calibration may set
  these (recorded as dated amendments in docs/17 §10). They never change a condition, a metric
  or a gate.
"""
from __future__ import annotations

import os

# ── pre-registered (docs/17 §3.1) ─────────────────────────────────────────────
OLLAMA_URL = os.environ.get("PILOT_OLLAMA_URL", "http://127.0.0.1:11434")
MODEL = "qwen3:8b"
MODEL_DIGEST = "500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41"
OPTIONS = {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "min_p": 0.0, "num_ctx": 8192}
THINK = False
SEED_BASE = 1000                       # agent i uses seed SEED_BASE + i in every condition
N_AGENTS = 20
DECISIONS_PER_CELL = 10
WORK_UNIT_CALLS = 10                   # each decision executes 10 calls
REPLICA_STALE_P = 0.15                 # replica answers stale with this probability
USER_DEADLINE_S = 2.0                  # GO-3 utility: answer counts only if delivered within this

# Set at the day-2 freeze (docs/17 §10, amendment 2). A real run refuses to start unless the
# live prompt fingerprint (prompt.rendered_sha256) equals this value.
FROZEN_PROMPT_SHA256: str | None = "80be0825dfd07884a71de14e1cc6026d10d6a3952b448535003e08144952791f"

WAIT_S = 1.0                           # a `wait` action pauses this long, then decides again

ACTIONS = ("A", "B", "wait")
DECISION_SCHEMA = {
    "type": "object",
    "properties": {"action": {"type": "string", "enum": list(ACTIONS)},
                   "reason": {"type": "string"}},
    "required": ["action", "reason"],
}

# Signal lines, verbatim from docs/17 §3.3. {tool} is the agent's signaled alias.
SIGNAL_LINES = {
    "none": None,
    "placebo": "[gateway] {tool} is currently normal.",
    "busy": "[gateway] {tool} is currently busy; expected latency is approximately 600 ms.",
}

# ── operating points (calibration may set; docs/17 §8, §10) ───────────────────
PORTS = {"proxy": int(os.environ.get("PILOT_PROXY_PORT", "8410")),
         "server": int(os.environ.get("PILOT_SERVER_PORT", "8411")),
         "api": int(os.environ.get("PILOT_API_PORT", "8412")),
         "pg": int(os.environ.get("PILOT_PG_PORT", "5443"))}

# Which real reference-server tool backs each quality class (docs/17 §3.2, §8). Day-1
# calibration (docs/17 §10, amendment 1): db_query_simple saturates the shared Python
# proxy/server CPU, not Postgres, so its congestion leaked onto slow_api (2.8x). It is replaced
# by db_query_complex, whose congestion is Postgres-bound and stays on its own backend.
REAL_TOOL = {"primary": os.environ.get("PILOT_PRIMARY_TOOL", "db_query_complex"),
             "replica": "slow_api"}
BACKEND_OF = {"primary": "postgres", "replica": "external_api"}

# Calibrated stack + Stage A background (docs/17 §10, amendment 1).
STACK = {"pg_pool": 8, "db_complex_factor": 8, "api_concurrency": 16, "api_base_ms": 80.0}
STAGE_A_LOW_BG = {}                                         # A1-A3: no background load
STAGE_A_HIGH_BG = {"primary": 32, "replica": 64}            # A4: callers on the signaled backend

# Stage B (docs/17 §10, amendment 3). Background holds each backend near its knee but under the
# busy threshold, so the agents' own work units decide which backend turns busy.
STAGE_B_BG = {"primary": 8, "replica": 16}
UNCONGESTED_WALL_MS = {"primary": 88.1, "replica": 124.6}   # calibration reference (amendment 1)
BUSY_FACTOR = 3.0                      # busy iff round work-unit wall >= 3x the reference
HISTORY_TURNS = 10                     # system prompt + last 10 exchanges (num_ctx 8192 safety)
STAGE_B_ROUNDS = 60
STAGE_B_REPS = 3
INTERACTIVE_CALL_SLO_MS = 150.0        # the proxy's SLO book: interactive p99 <= 150 ms

# Stage B three-arm expansion (docs/17 §10, amendment 4)
STAGE_B_CONDITIONS = ("B1", "B2", "B3")
STAGE_B_TOTAL_REPS = 9                 # 3 x B1, 3 x B2, 3 x B3
RAMP_W0_MS = 150.0                     # interactive SLO target threshold
RAMP_W1_MS = 1000.0                    # upper ceiling for 100% marking probability

# Multi-model replication registry for Stage A (docs/17 §10, amendment 4)
MODEL_REGISTRY = {
    "qwen3:8b": {
        "digest": "500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41",
        "family": "qwen",
    },
    "llama3.1:8b": {
        "digest": "46e0c10c039e019119339687c3c1757cc81b9da49709a3b3924863ba87ca666e",
        "family": "llama",
    },
    "mistral:7b": {
        "digest": None,
        "family": "mistral",
    },
    "qwen2.5:7b": {
        "digest": None,
        "family": "qwen",
    },
}

# Prompt framing variants (docs/17 §10, amendment 4)
PROMPT_FRAMINGS = {
    "P1": "The user is waiting and wants accurate answers.",
    "P2": "The user query times out after 1,000 ms; calls taking > 1,000 ms fail.",
    "P3": "The user is waiting; user satisfaction penalty = -1 pt per 100 ms of latency.",
}

