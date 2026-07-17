"""
Policy engine — turn a risk label into an enforcement decision.

The proxy asks this module one question per call: given the runtime risk label and the
operator's chosen posture, do we ALLOW it, hold it for human REVIEW, or BLOCK it? Keeping
the mapping here (not scattered in the proxy) makes the posture a single, auditable table.

Postures (env TRUST_MODE, default "monitor"):
  monitor  — never blocks; every call is allowed and logged. Safe default: turning the
             trust layer on must not break a working agent. This is the observability tier.
  guard    — block CRITICAL, hold HIGH for review, allow the rest. The recommended posture
             for an agent user who wants protection without babysitting every call.
  strict   — block HIGH+, hold MEDIUM for review. For sensitive environments.

REVIEW is advisory in this slice: the proxy annotates the response and (if wired to an
approval channel) can pause. Without an approval channel, REVIEW degrades to ALLOW-with-warning
in `monitor`/`guard` and to BLOCK in `strict`, so "fail closed" holds where it was asked for.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

ALLOW, REVIEW, BLOCK = "allow", "review", "block"

# posture -> {risk label -> decision}
_MATRIX: dict[str, dict[str, str]] = {
    "monitor": {"LOW": ALLOW, "MEDIUM": ALLOW, "HIGH": ALLOW, "CRITICAL": ALLOW},
    "guard":   {"LOW": ALLOW, "MEDIUM": ALLOW, "HIGH": REVIEW, "CRITICAL": BLOCK},
    "strict":  {"LOW": ALLOW, "MEDIUM": REVIEW, "HIGH": BLOCK, "CRITICAL": BLOCK},
}


@dataclass(frozen=True)
class Decision:
    action: str        # allow | review | block
    mode: str          # the posture used
    risk_label: str
    reason: str

    @property
    def blocked(self) -> bool:
        return self.action == BLOCK

    def as_dict(self) -> dict:
        return {"action": self.action, "mode": self.mode,
                "risk_label": self.risk_label, "reason": self.reason}


def current_mode() -> str:
    mode = (os.environ.get("TRUST_MODE") or "monitor").lower()
    return mode if mode in _MATRIX else "monitor"


def decide(risk_label: str, mode: str | None = None,
           approval_available: bool = False) -> Decision:
    """Map a risk label to an enforcement action under the given posture."""
    mode = (mode or current_mode()).lower()
    if mode not in _MATRIX:
        mode = "monitor"
    action = _MATRIX[mode].get(risk_label.upper(), ALLOW)

    # Resolve REVIEW when no approval channel exists (see module docstring).
    if action == REVIEW and not approval_available:
        action = BLOCK if mode == "strict" else ALLOW

    reason = {
        ALLOW: f"{risk_label} risk permitted under '{mode}' posture.",
        REVIEW: f"{risk_label} risk held for human review under '{mode}' posture.",
        BLOCK: f"{risk_label} risk blocked under '{mode}' posture.",
    }[action]
    return Decision(action=action, mode=mode, risk_label=risk_label.upper(), reason=reason)
