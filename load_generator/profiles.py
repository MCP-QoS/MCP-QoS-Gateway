"""
Workload profiles per agent tier (plan section 6.9).

Sessions are ordered tool-call sequences. tool_mix is sampled per call. These match
the plan's INTERACTIVE / BATCH / BACKGROUND tiers; Phase 4 adds the shift generator
(distribution drift) used in E7.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Profile:
    tier: str
    calls_per_session: int
    inter_call_delay_ms: float
    tool_mix: dict[str, float] = field(default_factory=dict)


INTERACTIVE = Profile(
    tier="interactive", calls_per_session=10, inter_call_delay_ms=500,
    tool_mix={"file_read": 0.4, "db_query_simple": 0.4, "db_query_complex": 0.2},
)
BATCH = Profile(
    tier="batch", calls_per_session=50, inter_call_delay_ms=10,
    tool_mix={"db_query_simple": 0.5, "db_query_complex": 0.3, "write_record": 0.2},
)
BACKGROUND = Profile(
    tier="background", calls_per_session=100, inter_call_delay_ms=5,
    tool_mix={"slow_api": 0.5, "db_query_simple": 0.5},
)

PROFILES = {"interactive": INTERACTIVE, "batch": BATCH, "background": BACKGROUND}
